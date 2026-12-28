"""The audio the app's view reads to play, a part at a time: a file itself, or a FLAC made from one a browser does
not play."""

import base64
from collections.abc import Callable
import contextlib
import hashlib
from pathlib import Path
import shutil
import tempfile
import urllib.error
from urllib.parse import parse_qs, unquote, urlsplit
import urllib.request

from mcp.types import BlobResourceContents

from audio_production.capabilities.app.tools import AUDIO_FILE_PREFIX, REFERENCE_PREFIX, VOICE_PREVIEW_PREFIX
from audio_production.core.skill import DISTRIBUTION
from audio_production.schemas import AUDIO_SUFFIXES, AudioListing, AudioProductionError
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.tracks import track_named

# The formats a browser plays, and the type each is sent with. A file in any other is sent as a FLAC made from it.
AUDIO_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
}
FLAC_TYPE = "audio/flac"
# How much of a file one read returns. Chrome ends a view sent a message of more than 128 MiB, which a whole file of
# 96 MB is as base64, so a file is read in parts well under it.
PART_BYTES = 4 * 1024 * 1024
# Where the FLACs made for playing are kept, shared by every app on this machine.
PLAYBACK = Path(tempfile.gettempdir()) / "audio-production-playback"
# A FLAC older than this is cleared by the next app to start, and made again when its file is next played.
LIFETIME_SECONDS = 24 * 60 * 60
PREVIEW_WAIT_SECONDS = 20
PREVIEW_TYPES = {mime: suffix for suffix, mime in AUDIO_TYPES.items()}


def is_audio_resource(uri: str) -> bool:
    return uri.startswith(AUDIO_FILE_PREFIX)


def is_reference_resource(uri: str) -> bool:
    return uri.startswith(REFERENCE_PREFIX)


def is_voice_preview_resource(uri: str) -> bool:
    return uri.startswith(VOICE_PREVIEW_PREFIX)


def read_audio_resource(uri: str, listing: AudioListing) -> BlobResourceContents:
    """A part of what the view asked for at `uri`, as base64: up to `PART_BYTES` from the `offset` the URI names, 0
    when it names none, with the size of the whole in `_meta`. It is of the track the URI names, or of the file.

    Only a file `listing` names is read, and its tracks, so no other path can be reached through this.
    """
    name, offset, track = _asked(uri, AUDIO_FILE_PREFIX)
    if not any(file.name == name for file in listing.audio):
        known = ", ".join(file.name for file in listing.audio) or "none"
        raise AudioProductionError(
            f"There is no audio named {name!r} in {listing.directory}. The audio there: {known}.", "no-such-audio"
        )
    path = listing.directory / name
    if track is not None:
        path, _ = track_named(track, name, listing.directory, listing.data_directory)
    return _part(uri, path, offset)


def read_reference_resource(uri: str, offered: Callable[[Path], Path]) -> BlobResourceContents:
    """As `read_audio_resource`, for the file whose path `uri` names, once `offered` returns it, which raises for one the
    app does not offer."""
    name, offset, _ = _asked(uri, REFERENCE_PREFIX)
    path = offered(Path(name))
    if path.suffix.lower() not in AUDIO_SUFFIXES:
        raise AudioProductionError(f"{path} is not an audio file, so it cannot be played.", "not-audio")
    return _part(uri, path, offset)


def read_voice_preview_resource(uri: str, preview_url: Callable[[str], str | None]) -> BlobResourceContents:
    """As `read_audio_resource`, for the preview clip of the voice whose ID `uri` names."""
    voice_id, offset, _ = _asked(uri, VOICE_PREVIEW_PREFIX)
    url = preview_url(voice_id)
    if not url:
        raise AudioProductionError(f"There is no preview for voice {voice_id!r}.", "no-such-voice")
    return _part(uri, _preview(url), offset)


def _part(uri: str, path: Path, offset: int) -> BlobResourceContents:
    mime_type = AUDIO_TYPES.get(path.suffix.lower())
    try:
        if mime_type is None:
            path, mime_type = _flac(path), FLAC_TYPE
        size = path.stat().st_size
        with path.open("rb") as file:
            file.seek(offset)
            part = file.read(PART_BYTES)
    except OSError as error:
        raise AudioProductionError(
            f"{path} could not be read: {error}. It may have been moved or deleted since it was listed.",
            "no-such-file",
        ) from None
    blob = base64.b64encode(part).decode("ascii")
    return BlobResourceContents(uri=uri, mime_type=mime_type, blob=blob, _meta={"size": size})


def _asked(uri: str, prefix: str) -> tuple[str, int, str | None]:
    """The audio file a URI names after `prefix`, the offset its read starts at, and the track of it, None for the file itself."""
    name, _, query = uri.removeprefix(prefix).partition("?")
    asked = parse_qs(query)
    offset = asked.get("offset", ["0"])[0]
    if not offset.isdecimal():
        raise AudioProductionError(f"{uri} names the offset {offset!r}. Give a whole number of bytes, 0 or more.")
    return unquote(name), int(offset), asked.get("track", [None])[0]


def clear_old_flacs(now: float) -> None:
    """Clear the FLACs that are past their lifetime at `now`."""
    try:
        kept = list(PLAYBACK.iterdir())
    except OSError:
        return
    for file in kept:
        with contextlib.suppress(OSError):
            if now - file.stat().st_mtime > LIFETIME_SECONDS:
                file.unlink()


def _flac(path: Path) -> Path:
    """A FLAC of the audio at `path`, kept by the file's path, its size, and when it was written, so it is made
    once."""
    status = path.stat()
    key = hashlib.sha256(f"{path}:{status.st_mtime_ns}:{status.st_size}".encode()).hexdigest()[:32]
    kept = PLAYBACK / f"{key}.flac"
    if not kept.is_file():
        PLAYBACK.mkdir(parents=True, exist_ok=True)
        # Made aside and renamed, so a read at the same moment never gets half a file.
        with tempfile.NamedTemporaryFile(dir=PLAYBACK, suffix=".partial", delete=False) as file:
            partial = Path(file.name)
        try:
            ffmpeg.write_flac(path, partial)
            partial.replace(kept)
        finally:
            partial.unlink(missing_ok=True)
    return kept


def _preview(url: str) -> Path:
    """A cached copy of the voice preview at `url`, fetched once and cleaned up with the temporary playback files."""
    key = hashlib.sha256(url.encode()).hexdigest()[:32]
    suffix = Path(urlsplit(url).path).suffix.lower()
    if suffix not in AUDIO_TYPES:
        suffix = ".mp3"
    kept = PLAYBACK / f"voice-{key}{suffix}"
    if kept.is_file():
        return kept
    PLAYBACK.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": DISTRIBUTION})
    with tempfile.NamedTemporaryFile(dir=PLAYBACK, suffix=".partial", delete=False) as file:
        partial = Path(file.name)
    try:
        with urllib.request.urlopen(request, timeout=PREVIEW_WAIT_SECONDS) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out)
            content_type = (response.headers.get("Content-Type") or "").partition(";")[0].strip().lower()
        picked = PREVIEW_TYPES.get(content_type)
        if picked and picked != suffix:
            kept = PLAYBACK / f"voice-{key}{picked}"
        partial.replace(kept)
    except (urllib.error.HTTPError, OSError) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        raise AudioProductionError(f"Could not read the voice preview: {reason}.", "transfer-failed") from None
    finally:
        partial.unlink(missing_ok=True)
    return kept
