"""What the computer plays on Windows, split by the program that plays it, as it comes."""

from collections.abc import Callable, Generator
import contextlib
from ctypes import wintypes
import os
import queue
import sys
import threading
import time
from typing import NamedTuple

from audio_production.capabilities.record_audio import windows_audio
from audio_production.capabilities.record_audio.splitting import PACKET_SECONDS, Packet, Split, Splitter
from audio_production.capabilities.record_audio.windows_audio import (
    PACKET_MILLISECONDS,
    Capture,
    kernel,
    pro_audio_thread,
)
from audio_production.capabilities.record_audio.windows_com import start_com
from audio_production.capabilities.record_audio.windows_programs import Processes, Sessions, process_alive

assert sys.platform == "win32"

# How often outputs that were connected, and processes that ended, are looked for. A session that starts is told of.
LOOK_SECONDS = 1
# How many handles Windows waits for at once.
MOST_WAITED = 64
# How many 10 ms packets to batch per Split: 40 ms, matching peak cadence and SoundCard's block size.
BATCH_PACKETS = 4
BATCH_SECONDS = BATCH_PACKETS * PACKET_SECONDS


class _Started(NamedTuple):
    program: str
    started_by: list[int]


class _Heard(NamedTuple):
    """What happened to a process's stream, or to that of everything when `process` is None."""

    process: int | None
    what: _Started | list[Packet] | Exception | None
    """None once no more comes of it."""


@contextlib.contextmanager
def computer_audio(rate: int) -> Generator[Callable[[], Split | None]]:
    """Takes what the computer plays, at `rate`, while the block runs. Each call of what it gives returns what was
    played since the last, silence included, and None when nothing came for a while.

    Windows drops what is not read within 10 ms, so its streams are read on a thread that does nothing else.
    """
    start_com()
    heard: queue.SimpleQueue[list[_Heard]] = queue.SimpleQueue()
    splitter = Splitter()
    reading = _Reading(windows_audio.everything(rate), heard)
    following = _Following(reading, heard, rate)

    def read() -> Split | None:
        deadline = time.monotonic() + PACKET_MILLISECONDS / 1000
        batch_deadline = deadline
        got_everything = 0
        while True:
            timeout = max(0.0, (batch_deadline if got_everything else deadline) - time.monotonic())
            try:
                batch = heard.get(timeout=timeout)
            except queue.Empty:
                break
            while True:
                for each in batch:
                    if each.process is None and isinstance(each.what, list):
                        if not got_everything:
                            batch_deadline = time.monotonic() + BATCH_SECONDS
                        got_everything += len(each.what)
                    _take_in(each, splitter)
                try:
                    batch = heard.get_nowait()
                except queue.Empty:
                    break
            if got_everything >= BATCH_PACKETS or (got_everything and time.monotonic() >= batch_deadline):
                break
        return splitter.take()

    try:
        yield read
    finally:
        following.close()
        reading.close()


def _take_in(heard: _Heard, splitter: Splitter) -> None:
    process, what = heard
    if isinstance(what, list):
        splitter.hear(process, what)
    elif process is None:
        assert isinstance(what, Exception)
        raise what
    elif isinstance(what, _Started):
        splitter.start(process, what.program, what.started_by)
    else:
        splitter.end(process)


class _Reading:
    """Reads any number of captures on a thread of its own."""

    def __init__(self, everything: Capture, heard: queue.SimpleQueue[list[_Heard]]) -> None:
        self._captures: dict[int | None, Capture] = {None: everything}
        self._heard = heard
        self._lock = threading.Lock()
        self._kernel = kernel()
        # Has the thread look at what it reads again.
        self._changed: int = self._kernel.CreateEventW(None, False, False, None)
        self._closed = False
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def add_many(self, captures: dict[int, Capture]) -> None:
        with self._lock:
            for process, capture in captures.items():
                self._captures[process] = capture
        self._kernel.SetEvent(self._changed)

    def remove(self, process: int) -> None:
        with self._lock:
            capture = self._captures.pop(process, None)
        self._kernel.SetEvent(self._changed)
        if capture is not None:
            self._heard.put([_Heard(process, None)])

    def available_slots(self) -> int:
        with self._lock:
            return max(0, MOST_WAITED - 1 - len(self._captures))

    def close(self) -> None:
        self._closed = True
        self._kernel.SetEvent(self._changed)
        self._thread.join()
        self._kernel.CloseHandle(self._changed)

    def _read(self) -> None:
        open_captures: dict[int | None, Capture] = {}
        with pro_audio_thread():
            while not self._closed:
                with self._lock:
                    wanted = dict(self._captures)
                for process, capture in open_captures.items():
                    if process not in wanted:
                        capture.close()
                open_captures = wanted
                self._read_until_changed(open_captures)
        for capture in open_captures.values():
            capture.close()

    def _read_until_changed(self, captures: dict[int | None, Capture]) -> None:
        keys = tuple(captures)
        capture_list = tuple(captures.values())
        arrived = tuple(each.arrived for each in capture_list)
        count = len(keys)
        handles = (wintypes.HANDLE * (count + 1))(self._changed, *arrived)
        wait_multiple = self._kernel.WaitForMultipleObjects
        wait_single = self._kernel.WaitForSingleObject
        while True:
            index = wait_multiple(count + 1, handles, False, PACKET_MILLISECONDS)
            if index == 0 or self._closed:
                return
            if index > count:
                # Nothing came in time.
                continue
            first = index - 1
            batch: list[_Heard] = []
            # Drain every other capture already signaled in this 10 ms pass so higher-indexed streams never starve
            # and the splitter wakes once per pass rather than once per process.
            ready = [first]
            for other in range(count):
                if other != first and wait_single(arrived[other], 0) == 0:
                    ready.append(other)
            for slot in ready:
                process = keys[slot]
                try:
                    packets = capture_list[slot].packets()
                except OSError as error:
                    if batch:
                        self._heard.put(batch)
                    if process is None:
                        self._heard.put([_Heard(None, error)])
                        self._closed = True
                    else:
                        self.remove(process)
                    return
                if packets:
                    batch.append(_Heard(process, packets))
            if batch:
                self._heard.put(batch)


class _Following:
    """Has each process that gets an audio session read, until it ends."""

    def __init__(self, reading: _Reading, heard: queue.SimpleQueue[list[_Heard]], rate: int) -> None:
        self._reading = reading
        self._heard = heard
        self._rate = rate
        self._sessions = Sessions()
        self._read: set[int] = set()
        self._closed = False
        # Once before the recording starts, so what is ready to play by then is not missed.
        with contextlib.suppress(OSError):
            self._look()
        self._thread = threading.Thread(target=self._follow, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._closed = True
        self._sessions.started.set()
        self._thread.join()
        self._sessions.close()

    def _follow(self) -> None:
        while not self._closed:
            self._sessions.started.wait(LOOK_SECONDS)
            if not self._closed:
                # What fails, as an output being disconnected does, is looked at again the next time.
                with contextlib.suppress(OSError):
                    self._look()

    def _look(self) -> None:
        # Capturing gives this process a session as well.
        playing = self._sessions.processes() - {os.getpid()}
        slots = self._reading.available_slots()
        new_pids = list(playing - self._read)[:slots]
        captures = windows_audio.processes(new_pids, self._rate) if new_pids else {}
        if captures:
            running = Processes()
            started = [
                _Heard(process, _Started(running.program(process), running.started_by(process))) for process in captures
            ]
            self._heard.put(started)
            self._read.update(captures)
            self._reading.add_many(captures)
            ended = [each for each in self._read if each not in running]
        else:
            ended = [each for each in self._read if not process_alive(each)]
        for process in ended:
            self._read.discard(process)
            self._reading.remove(process)
