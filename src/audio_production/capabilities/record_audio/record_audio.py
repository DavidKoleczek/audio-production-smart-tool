"""Record what the computer plays, or a microphone, into a workspace's audio."""

from collections import deque
import contextlib
from pathlib import Path
import subprocess
import sys
import threading
import time

from pydantic import BaseModel, Field, ValidationError

from audio_production.capabilities.record_audio import recorder
from audio_production.capabilities.record_audio.capturing import recording_device
from audio_production.capabilities.record_audio.naming import new_name, numbered_name
from audio_production.capabilities.record_audio.recorder import PAUSE, RESUME, STOP, RecorderReport, RecorderRequest
from audio_production.schemas import (
    PEAK_SECONDS,
    AudioProductionError,
    RecordedAudio,
    RecordingDevice,
    RecordingProgress,
    RecordingSource,
)
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.recording import Recording
from audio_production.shared.audio.store import directories
from audio_production.shared.audio.tracks import new_folder
from audio_production.shared.runs.requests import invalid, validated

RECORDER = [sys.executable, "-m", recorder.__name__]
# How many peaks are kept to draw: 30 seconds of them.
PEAKS_KEPT = round(30 / PEAK_SECONDS)
# How long ffmpeg gets to finish the file, far more than it takes.
STOP_SECONDS = 60


class RecordAudioRequest(BaseModel):
    """What `record_audio` was asked that a recording can be refused for."""

    source: RecordingSource
    duration_seconds: float | None = Field(default=None, gt=0)


def record_audio(
    source: RecordingSource,
    name: str | None = None,
    device: str | None = None,
    duration_seconds: float | None = None,
    workspace: Path | None = None,
) -> Recording:
    """Start recording `source` into the workspace's audio, and return the recording once it is going."""
    request = validated(RecordAudioRequest, source=source, duration_seconds=duration_seconds)
    if source == "computer" and device is not None:
        raise invalid("device (--device) is the microphone to record, so it goes with the source microphone.")
    root, data = directories(workspace)
    input_device = recording_device(device) if source == "microphone" else None
    named = new_name(name, root) if name is not None else numbered_name(source, root)
    tracks = new_folder(data) if source == "computer" else None
    return ProcessRecording(named, source, input_device, root, tracks, request.duration_seconds)


class ProcessRecording:
    """A recording made in a process of its own, which `RECORDER` runs."""

    def __init__(
        self,
        name: str,
        source: RecordingSource,
        device: RecordingDevice | None,
        root: Path,
        tracks: Path | None,
        duration_seconds: float | None,
    ) -> None:
        self.name = name
        self.source: RecordingSource = source
        self.device = device.name if device else None
        self.workspace = root.parent
        self._paused = False
        # How many times it was asked to pause or to resume.
        self._asked = 0
        self._peaks: deque[float] = deque(maxlen=PEAKS_KEPT)
        self._last = RecorderReport()
        self._last_came = time.perf_counter()
        self._lock = threading.Lock()
        self._heard = threading.Event()
        self._ended = threading.Event()
        # A console of its own without a window on Windows, and a session of its own elsewhere, so Ctrl+C reaches only
        # whoever started the recording, which then stops it.
        self._process = subprocess.Popen(
            RECORDER,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=ffmpeg.NO_WINDOW,
            start_new_session=True,
        )
        request = RecorderRequest(
            path=root / name,
            name=name,
            tracks=tracks,
            device=device.id if device else None,
            duration_seconds=duration_seconds,
        )
        self._send(request.model_dump_json())
        threading.Thread(target=self._follow, daemon=True).start()
        self._heard.wait()
        if self._last.ended and self._last.error and not self._last.seconds:
            raise AudioProductionError(self._last.error, self._last.reason)

    def progress(self) -> RecordingProgress:
        with self._lock:
            elapsed = self._last.elapsed_seconds
            # Until it has obeyed, the recorder counts on from before the pause.
            if elapsed is not None and not self._paused and self._last.obeyed == self._asked:
                elapsed += time.perf_counter() - self._last_came
            else:
                elapsed = None
            return RecordingProgress(
                seconds=self._last.seconds, elapsed_seconds=elapsed, paused=self._paused, peaks=list(self._peaks)
            )

    def pause(self) -> None:
        self._ask(PAUSE)

    def resume(self) -> None:
        self._ask(RESUME)

    def wait(self, seconds: float | None = None) -> bool:
        return self._ended.wait(seconds)

    def stop(self) -> RecordedAudio:
        self._send(STOP)
        if not self._ended.wait(STOP_SECONDS):
            raise AudioProductionError(
                f"The recording {self.name} did not end within {STOP_SECONDS} seconds of being stopped.",
                "recording-failed",
            )
        return RecordedAudio(
            name=self.name,
            duration_seconds=self._last.seconds,
            tracks=self._last.tracks,
            error=self._last.error,
        )

    def _ask(self, command: str) -> None:
        with self._lock:
            self._asked += 1
            self._paused = command == PAUSE
            self._send(command)

    def _send(self, line: str) -> None:
        assert self._process.stdin is not None
        # It may have ended by itself, which its last report says, and its stdin is closed once it has.
        with contextlib.suppress(OSError, ValueError):
            self._process.stdin.write(f"{line}\n".encode())
            self._process.stdin.flush()

    def _follow(self) -> None:
        """Take in what the recorder reports, until it ends."""
        assert self._process.stdin is not None
        assert self._process.stdout is not None
        with self._process.stdout as reports:
            for line in reports:
                try:
                    report = RecorderReport.model_validate_json(line)
                except ValidationError:
                    self._heard.set()
                    continue
                now = time.perf_counter()
                with self._lock:
                    self._last = report
                    self._last_came = now
                    self._peaks.extend(report.peaks)
                self._heard.set()
                if report.ended:
                    break
        if not self._last.ended:
            died = RecorderReport(
                seconds=self._last.seconds,
                ended=True,
                error="The process that recorded it ended.",
                reason="recording-failed",
            )
            with self._lock:
                self._last = died
        # The file is saved by its last report, and the process can take a second more to end.
        self._ended.set()
        self._heard.set()
        with contextlib.suppress(OSError):
            self._process.stdin.close()
        self._process.wait()
