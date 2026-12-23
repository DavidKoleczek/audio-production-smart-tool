"""The system's trash: the Recycle Bin on Windows, and the trash on macOS and Linux."""

from pathlib import Path

from audio_production.schemas import AudioProductionError


def send(path: Path) -> None:
    """Move the file or the folder at `path` to the trash, which the person can put it back from."""
    # Deferred, since on Windows it loads the shell's COM interfaces, which a command that deletes nothing never needs.
    from send2trash import send2trash

    try:
        send2trash(str(path))
    except OSError as error:
        raise AudioProductionError(
            f"{path} could not be moved to the trash: {error}. Close whatever has it open, then delete it again.",
            "in-use",
        ) from None
