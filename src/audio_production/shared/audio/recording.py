"""A recording being made into a workspace, as whoever started it holds it."""

from pathlib import Path
from typing import Protocol

from audio_production.schemas import RecordedAudio, RecordingProgress, RecordingSource


class Recording(Protocol):
    """Audio being recorded: how far it has come, a way to pause and to stop it, and what it was saved as.

    It ends when it is stopped, when it is as long as was asked for, when its device goes away, and when the process
    that started it ends. What was recorded until then is saved each time.
    """

    name: str
    """The audio file's path in the workspace's audio."""
    source: RecordingSource
    device: str | None
    """The name of the microphone; None for the computer's audio."""
    workspace: Path

    def progress(self) -> RecordingProgress:
        """How much is recorded, whether it is paused, and the peaks of its last seconds."""
        ...

    def pause(self) -> None:
        """Leave out what comes until it is resumed."""
        ...

    def resume(self) -> None:
        """Go on after a pause, from where the recording was."""
        ...

    def wait(self, seconds: float | None = None) -> bool:
        """Wait until it has ended, or for `seconds`, and return whether it has ended."""
        ...

    def stop(self) -> RecordedAudio:
        """End it, unless it has ended, and return what was saved."""
        ...
