"""Files dropped or pasted into the app's view, which arrive a piece at a time and wait here to be imported or sent to an
agent."""

import base64
import binascii
from collections.abc import Generator
import contextlib
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile

from audio_production.schemas import AudioProductionError

# Shared by every app on this machine. Each upload has a folder of its own there, under the view's id for it.
UPLOADS = Path(tempfile.gettempdir()) / "audio-production-uploads"
UPLOAD_ID = re.compile(r"[0-9a-f]{16,64}")
# An upload never taken, such as one whose app was killed, is cleared by the next app to start after this long.
LIFETIME_SECONDS = 24 * 60 * 60
# Six hours of a WAV at 48 kHz, 16 bits, and two channels.
MAX_BYTES = 4 * 1024 * 1024 * 1024


def receive(upload: str, name: str, offset: int, data: str) -> None:
    """Write a piece of an upload's file, as base64, at `offset`. A piece sent again lands where it did before."""
    folder = _folder(upload)
    if PurePosixPath(name.replace("\\", "/")).name != name or name in ("", ".", ".."):
        raise _bad(f"The upload's name {name!r} is not a file's name")
    try:
        piece = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise _bad(f"The upload {name} did not arrive as base64") from None
    if offset + len(piece) > MAX_BYTES:
        raise AudioProductionError(
            f"{name} is larger than {MAX_BYTES // (1024 * 1024 * 1024)} GB, which is more than an upload takes. Bring it "
            "in with `audio-production import-audio` instead.",
            "too-large",
        )
    target = folder / name
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with target.open("r+b" if target.exists() else "wb") as file:
            file.seek(offset)
            file.write(piece)
    except OSError as error:
        raise _bad(f"The upload {name} could not be kept: {error}") from None


@contextlib.contextmanager
def taken(upload: str) -> Generator[Path]:
    """The file the upload holds, which is cleared once the block is done with it."""
    file = _file(upload)
    try:
        yield file
    finally:
        shutil.rmtree(file.parent, ignore_errors=True)


@contextlib.contextmanager
def sent(held: list[str]) -> Generator[list[Path]]:
    """The files the uploads hold, which are cleared once the block has sent them. When it raises they are kept, since a
    message that is refused is usually sent again with the same files."""
    files = [_file(upload) for upload in held]
    yield files
    for file in files:
        shutil.rmtree(file.parent, ignore_errors=True)


def clear_old(now: float) -> None:
    """Clear the uploads that are past their lifetime at `now`."""
    try:
        folders = list(UPLOADS.iterdir())
    except OSError:
        return
    for folder in folders:
        with contextlib.suppress(OSError):
            if now - folder.stat().st_mtime > LIFETIME_SECONDS:
                shutil.rmtree(folder, ignore_errors=True)


def _file(upload: str) -> Path:
    folder = _folder(upload)
    held = list(folder.iterdir()) if folder.is_dir() else []
    if len(held) != 1:
        raise _bad(f"The upload {upload} holds no file")
    return held[0]


def _folder(upload: str) -> Path:
    if not UPLOAD_ID.fullmatch(upload):
        raise _bad(f"{upload!r} is not an upload's id, which is 16 to 64 lowercase hex digits")
    return UPLOADS / upload


def _bad(problem: str) -> AudioProductionError:
    return AudioProductionError(f"{problem}. Add the file again.", "bad-upload")
