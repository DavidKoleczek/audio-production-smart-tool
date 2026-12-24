"""The recordings started in an app, which go on whatever its views show, until one of them stops each or the app
closes."""

from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
import itertools
from pathlib import Path
import threading

from audio_production.schemas import (
    AppRecording,
    AppRecordings,
    AudioProductionError,
    HotkeyFailure,
    RecordingDevices,
    RecordingSource,
    SavedTrack,
)
from audio_production.shared.audio.names import within
from audio_production.shared.audio.recording import Recording


@dataclass
class Recordings:
    """The recordings going in an app. The capabilities are passed in, so this only holds what they started."""

    record_audio: Callable[..., Recording]
    list_recording_devices: Callable[[], RecordingDevices]
    save_track: Callable[[str, str, None, Path], SavedTrack]
    _going: dict[str, Recording] = field(default_factory=dict)
    _stopping: set[str] = field(default_factory=set)
    _failure: HotkeyFailure | None = None
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1))
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def start(self, source: RecordingSource, device: str | None, workspace: Path) -> AppRecording:
        recording = self.record_audio(source=source, device=device, workspace=workspace)
        with self._lock:
            id = str(next(self._ids))
            self._going[id] = recording
        return self._shown(id, recording)

    def read(self) -> AppRecordings:
        with self._lock:
            going = list(self._going.items())
        shown = [(self._shown(id, recording), recording) for id, recording in going]
        # One that has ended with no error is saved, and is a file like any other.
        return AppRecordings(
            recordings=[each for each, recording in shown if each.error or not recording.wait(0)],
            hotkey_failure=self._failure,
        )

    def going(self, source: RecordingSource) -> bool:
        """Whether `source` is being recorded."""
        return any(each.source == source and each.error is None for each in self.read().recordings)

    def any_going(self) -> bool:
        """Whether anything is being recorded."""
        return any(each.error is None for each in self.read().recordings)

    def refuse(self, name: str, workspace: Path) -> None:
        """Raise when the audio file `name` in `workspace`, or one in the folder it is, is being recorded."""
        for each in self.read().recordings:
            if each.error is None and each.workspace == workspace and within(each.name, name):
                raise AudioProductionError(
                    f"{each.name} is being recorded. Stop the recording first.", "being-recorded"
                )

    def hotkey_failed(self, error: Exception) -> None:
        """Have the app say why what a hotkey was pressed for was not done."""
        number = self._failure.number + 1 if self._failure else 1
        self._failure = HotkeyFailure(number=number, message=str(error), reason=getattr(error, "reason", None))

    def pause(self, id: str) -> AppRecordings:
        self._named(id).pause()
        return self.read()

    def resume(self, id: str) -> AppRecordings:
        self._named(id).resume()
        return self.read()

    def stop(self, id: str) -> AppRecordings:
        """End a recording and save it. One that ended early is let go of, since its error was read already."""
        recording = self._named(id)
        ended_early = recording.wait(0)
        self._stopping.add(id)
        try:
            recorded = recording.stop()
        finally:
            self._stopping.discard(id)
        with self._lock:
            self._going.pop(id, None)
        if recorded.error and not ended_early:
            raise AudioProductionError(recorded.error, "recording-failed")
        return self.read()

    def stop_going(self) -> None:
        """End and save every recording that is going. One that ended early stays, for the person to see why."""
        failures: list[AudioProductionError] = []
        for each in self.read().recordings:
            if each.error is None:
                try:
                    self.stop(each.id)
                except AudioProductionError as error:
                    failures.append(error)
        if failures:
            raise failures[0]

    def stop_all(self) -> None:
        """End every recording and save it, as the app closes."""
        with self._lock:
            going = list(self._going.values())
            self._going.clear()
        for recording in going:
            with contextlib.suppress(AudioProductionError):
                recording.stop()

    def _shown(self, id: str, recording: Recording) -> AppRecording:
        # Asked for its error only once it has ended, since asking ends it.
        error = recording.stop().error if recording.wait(0) else None
        return AppRecording(
            id=id,
            workspace=recording.workspace,
            name=recording.name,
            source=recording.source,
            device=recording.device,
            stopping=id in self._stopping,
            error=error,
            **recording.progress().model_dump(),
        )

    def _named(self, id: str) -> Recording:
        with self._lock:
            recording = self._going.get(id)
        if recording is None:
            raise AudioProductionError(
                f"No recording with the id {id!r} is going in the app. Read `read_recordings` for those that are.",
                "not-recording",
            )
        return recording
