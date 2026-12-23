"""The process a recording is made in. It reads the audio, hands it to ffmpeg, which writes the file, and reports how
far it has come.

It is a process of its own because audio that is not read in time is lost, which a busy app would be too late for. Its
request is the first line on its stdin, and each line after is a command. It reports a line on stdout as it starts, as
it goes on, and as it ends. It ends the recording when its stdin closes, so one never goes on without whoever started
it, and is saved however they ended.
"""

from collections import deque
from collections.abc import Buffer, Callable, Generator, Mapping
import contextlib
from contextlib import AbstractContextManager
from pathlib import Path
import queue
import sys
import threading
import time

import numpy as np
from pydantic import BaseModel, Field

from audio_production.capabilities.record_audio.capturing import SAMPLE_RATE, Block, Source, computer, microphone
from audio_production.schemas import PEAK_SECONDS, AudioProductionError
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.tracks import RecordingTracks, Track, make_folder, write_index

# The commands on its stdin.
PAUSE = "pause"
RESUME = "resume"
STOP = "stop"
# How often the recording says how far it has come.
REPORT_SECONDS = 0.05
# How long the thread that reads the audio gets to let go of its device at the end.
CLOSE_SECONDS = 2
# How long after a command audio from before it can still come.
LATE_SECONDS = 1
PEAK_FRAMES = round(SAMPLE_RATE * PEAK_SECONDS)
INT16_MAX = np.float32(np.iinfo(np.int16).max)
INT16_BYTES = np.dtype(np.int16).itemsize
SILENCE_CACHE_MAX_BYTES = 64 * 1024

_silence_cache: dict[int, bytes] = {}


class RecorderRequest(BaseModel):
    """What to record, and where to."""

    path: Path
    name: str = Field(description="The path in the audio directory that `path` is")
    tracks: Path | None = Field(description="The folder to make for each program's track; None for no tracks")
    device: str | None = Field(default=None, description="The microphone's id; None for the computer's audio")
    duration_seconds: float | None = None


class RecorderReport(BaseModel):
    """One line of what the recorder says. The first says that it is recording, or why it cannot."""

    seconds: float = 0
    elapsed_seconds: float | None = Field(
        default=None, description="As in `RecordingProgress`, as of this report; None as well until audio comes"
    )
    obeyed: int = Field(default=0, description="How many times it was paused or resumed so far")
    peaks: list[float] = Field(default_factory=list, description="Those since the last report")
    tracks: list[str] = Field(default_factory=list, description="The programs that have a track, once it ended")
    ended: bool = False
    error: str | None = None
    reason: str | None = None


def main() -> int:
    return record(lambda device: computer() if device is None else microphone(device))


def record(open_source: Callable[[str | None], AbstractContextManager[Source]]) -> int:
    """Make the recording asked for on stdin, from what `open_source` gives for its device."""
    request = RecorderRequest.model_validate_json(sys.stdin.buffer.readline())
    recorder = _Recorder()
    threading.Thread(target=recorder.follow_commands, daemon=True).start()
    error: AudioProductionError | None = None
    try:
        with _reading(open_source, request.device) as source:
            recorder.record(source, request)
    except AudioProductionError as failure:
        error = failure
    except Exception as failure:  # whatever ended it, whoever started it is waiting to hear
        error = AudioProductionError(f"{type(failure).__name__}: {failure}", "recording-failed")
    if not recorder.seconds:
        if recorder.made_file:
            request.path.unlink(missing_ok=True)
        error = error or AudioProductionError("Nothing was recorded, so no file was saved.", "recording-failed")
    _report(
        RecorderReport(
            seconds=recorder.seconds,
            peaks=recorder.peaks,
            tracks=recorder.tracks,
            ended=True,
            error=str(error) if error else None,
            reason=error.reason if error else None,
        )
    )
    return 1 if error else 0


class _Recorder:
    def __init__(self) -> None:
        self.peaks: list[float] = []
        self.tracks: list[str] = []
        self.made_file = False
        self._frames = 0
        # When it would have started to be as long as it is, had it never been paused; None while nothing is added.
        self._began: float | None = None
        self._obeyed = 0
        self._peak_frames = 0
        self._peak_max = 0.0
        # When each came, and what it was, for the audio heard after it.
        self._commands: deque[tuple[float, str]] = deque()
        self._paused = False
        self._stopped = False

    @property
    def seconds(self) -> float:
        return self._frames / SAMPLE_RATE

    def follow_commands(self) -> None:
        for line in sys.stdin.buffer:
            self._commands.append((time.perf_counter(), line.decode().strip()))
        self._commands.append((time.perf_counter(), STOP))

    def record(self, source: "_Reading", request: RecorderRequest) -> None:
        """Write what `source` gives until it is told to stop, or has as much as was asked for."""
        left = None if request.duration_seconds is None else round(request.duration_seconds * SAMPLE_RATE)
        request.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            request.path.touch(exist_ok=False)
        except FileExistsError:
            raise AudioProductionError(
                f"There is already a file at {request.path}. Pick another name.", "already-exists"
            ) from None
        self.made_file = True
        with (
            _tracks(request, source.channels) as tracks,
            ffmpeg.writing(request.path, SAMPLE_RATE, source.channels) as write,
        ):
            self.tracks = tracks.programs
            _report(RecorderReport())
            reported = time.monotonic()
            while left != 0:
                block = source.read(REPORT_SECONDS)
                self._obey(block.time if block else time.perf_counter() - LATE_SECONDS)
                if self._stopped:
                    break
                if block and not self._paused:
                    audio = block.audio[:left]
                    self._began = block.time - self.seconds
                    write(memoryview(_pcm(audio)).cast("B"))
                    tracks.write(self._frames, len(audio), block.programs)
                    self._add(audio)
                    left = None if left is None else left - len(audio)
                if time.monotonic() - reported >= REPORT_SECONDS:
                    elapsed = None if self._began is None else time.perf_counter() - self._began
                    _report(
                        RecorderReport(
                            seconds=self.seconds, elapsed_seconds=elapsed, obeyed=self._obeyed, peaks=self.peaks
                        )
                    )
                    self.peaks = []
                    reported = time.monotonic()

    def _obey(self, until: float) -> None:
        while self._commands and self._commands[0][0] <= until and not self._stopped:
            _, command = self._commands.popleft()
            self._stopped = command == STOP
            self._paused = command == PAUSE
            self._obeyed += 1
            self._began = None

    def _add(self, block: np.ndarray) -> None:
        frames = len(block)
        self._frames += frames
        offset = 0
        if self._peak_frames:
            need = PEAK_FRAMES - self._peak_frames
            if frames < need:
                self._peak_max = max(self._peak_max, float(np.abs(block).max()))
                self._peak_frames += frames
                return
            peak = max(self._peak_max, float(np.abs(block[:need]).max()))
            # Four places is finer than a waveform is drawn.
            self.peaks.append(round(min(peak, 1.0), 4))
            self._peak_frames = 0
            self._peak_max = 0.0
            offset = need
        remaining = frames - offset
        whole = remaining - remaining % PEAK_FRAMES
        if whole:
            chunk = block[offset : offset + whole]
            if whole == PEAK_FRAMES:
                self.peaks.append(round(min(float(np.abs(chunk).max()), 1.0), 4))
            else:
                peaks = np.abs(chunk.reshape(-1, PEAK_FRAMES * chunk.shape[1])).max(axis=1)
                self.peaks += np.minimum(peaks, 1).astype(float).round(4).tolist()
            offset += whole
        if offset < frames:
            self._peak_frames = frames - offset
            self._peak_max = float(np.abs(block[offset:]).max())


class _TrackFile:
    """The file of one program's track, written on a thread of its own, since ffmpeg takes a while to write the silence
    before a program that starts late in a long recording."""

    def __init__(self, path: Path, channels: int, silent_frames: int) -> None:
        self._blocks: queue.SimpleQueue[Buffer | None] = queue.SimpleQueue()
        self._error: AudioProductionError | None = None

        def follow() -> None:
            try:
                with ffmpeg.writing(path, SAMPLE_RATE, channels, silent_frames) as write:
                    while (block := self._blocks.get()) is not None:
                        write(block)
            except AudioProductionError as error:
                self._error = error

        self._thread = threading.Thread(target=follow)
        self._thread.start()

    def write(self, samples: Buffer) -> None:
        self._blocks.put(samples)

    def close(self) -> AudioProductionError | None:
        """End the file, and return what kept it from being written, if something did."""
        self._blocks.put(None)
        self._thread.join()
        return self._error


class _Tracks:
    """The tracks of a recording, each made once its program is heard."""

    def __init__(self, request: RecorderRequest, channels: int) -> None:
        self._request = request
        self._channels = channels
        self._index = RecordingTracks(recording=request.name)
        self._files: dict[str, _TrackFile] = {}
        self.programs: list[str] = []

    def write(self, at: int, frames: int, programs: Mapping[str, np.ndarray]) -> None:
        """Write what each program played of the next `frames`, which are `at` in the recording."""
        if self._request.tracks is None:
            return
        for program in programs:
            if program not in self._files:
                self._start(self._request.tracks, program, at)
        for track in self._index.tracks:
            audio = programs.get(track.program)
            if audio is None:
                self._files[track.program].write(_silence(frames * self._channels * INT16_BYTES))
                continue
            pcm = _pcm(audio[:frames])
            self._files[track.program].write(memoryview(pcm).cast("B"))
            if not len(pcm):
                continue
            if track.end_seconds is not None and pcm[-1].any():
                track.end_seconds = (at + len(pcm)) / SAMPLE_RATE
                continue
            nonzero = np.any(pcm, axis=1)
            if nonzero.any():
                if track.end_seconds is None:
                    track.start_seconds = (at + int(np.argmax(nonzero))) / SAMPLE_RATE
                last = len(nonzero) - 1 - int(np.argmax(nonzero[::-1]))
                track.end_seconds = (at + last + 1) / SAMPLE_RATE

    def close(self) -> None:
        if self._request.tracks is None or not self._files:
            return
        errors = [file.close() for file in self._files.values()]
        with contextlib.suppress(OSError):
            self._index.size_bytes = self._request.path.stat().st_size
        write_index(self._request.tracks, self._index)
        for error in errors:
            if error is not None:
                raise error

    def _start(self, folder: Path, program: str, at: int) -> None:
        if not self._files:
            make_folder(folder)
        track = Track(program=program, file=f"{len(self._files) + 1}.flac", start_seconds=at / SAMPLE_RATE)
        self._files[program] = _TrackFile(folder / track.file, self._channels, at)
        self._index.tracks.append(track)
        self.programs.append(program)
        # Should this process be killed, when each was last heard is not known.
        going = [each.model_copy(update={"end_seconds": None}) for each in self._index.tracks]
        write_index(folder, self._index.model_copy(update={"tracks": going}))


@contextlib.contextmanager
def _tracks(request: RecorderRequest, channels: int) -> Generator[_Tracks]:
    tracks = _Tracks(request, channels)
    try:
        yield tracks
    finally:
        tracks.close()


def _pcm(audio: np.ndarray) -> np.ndarray:
    scaled = np.clip(audio, -1.0, 1.0)
    scaled *= INT16_MAX
    return scaled.astype("<i2")


def _silence(byte_count: int) -> bytes:
    if byte_count > SILENCE_CACHE_MAX_BYTES:
        return bytes(byte_count)
    silent = _silence_cache.get(byte_count)
    if silent is None:
        silent = bytes(byte_count)
        _silence_cache[byte_count] = silent
    return silent


class _Reading:
    """A source read on a thread that does nothing else, so what comes is never left waiting."""

    def __init__(self) -> None:
        self.channels = 0
        self.closed = False
        self.blocks: queue.Queue[Block | Exception] = queue.Queue()

    def read(self, seconds: float) -> Block | None:
        """The next block, or None when none came within `seconds`."""
        try:
            block = self.blocks.get(timeout=seconds)
        except queue.Empty:
            return None
        if isinstance(block, Exception):
            raise block
        return block


@contextlib.contextmanager
def _reading(
    open_source: Callable[[str | None], AbstractContextManager[Source]], device: str | None
) -> Generator[_Reading]:
    reading = _Reading()
    opened = threading.Event()

    def read() -> None:
        try:
            with open_source(device) as source:
                reading.channels = source.channels
                opened.set()
                while not reading.closed:
                    block = source.read()
                    if block is not None and len(block.audio):
                        reading.blocks.put(block)
        except AudioProductionError as error:
            reading.blocks.put(error)
        except Exception as error:  # each platform's audio fails in its own ways, as when a device is unplugged
            what = "The computer's audio" if device is None else "The microphone"
            did = "stopped" if opened.is_set() else "could not be opened"
            reading.blocks.put(
                AudioProductionError(
                    f"{what} {did}: {str(error) or type(error).__name__}. Check that the device is connected, and that the "
                    "system's privacy settings let programs use it.",
                    "recording-failed",
                )
            )
        finally:
            opened.set()

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    opened.wait()
    if not reading.channels:
        # It failed before it was open, and says why.
        reading.read(0)
    try:
        yield reading
    finally:
        reading.closed = True
        thread.join(CLOSE_SECONDS)


def _report(report: RecorderReport) -> None:
    # Whoever started it may be gone, and what is recorded is saved all the same.
    with contextlib.suppress(OSError):
        sys.stdout.buffer.write(f"{report.model_dump_json()}\n".encode())
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    raise SystemExit(main())
