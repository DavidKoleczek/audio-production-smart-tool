"""Save a take ElevenLabs made into the workspace's audio, with a record of what made it."""

from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request

from audio_production.capabilities.produce_sfx import calls
from audio_production.capabilities.produce_sfx.store import located
from audio_production.core.skill import DISTRIBUTION
from audio_production.schemas import AudioProductionError, SfxParameters, SfxRecord
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.names import path_named
from audio_production.shared.audio.store import found, make_data_directory
from audio_production.shared.files import read_atomically, write_atomically
from audio_production.shared.files import replace as replace_file
from audio_production.shared.runs.requests import invalid

RECORDS = "records"
# Where ElevenLabs serves what it made: its own content host, and the storage bucket its fallback links are on.
CONTENT_HOST = "elevenlabsusercontent.com"
FALLBACK_HOST = "storage.googleapis.com"
FALLBACK_PATH = "/xi-backend/"
# A link names the take it is to, which the record and the call it came from are found by.
TAKE = re.compile(r"/content_generation/(?P<session>[^/]+)/(?P<generation>[^/]+)/")
DOWNLOAD_SECONDS = 60
# Far more than the longest sound effect, and little enough that a link to something else cannot fill the disk.
MAX_BYTES = 64 * 1024 * 1024
BLOCK_BYTES = 256 * 1024


def save_sfx(
    name: str,
    take: str | None = None,
    url: str | None = None,
    replace: bool = False,
    workspace: Path | None = None,
) -> SfxRecord:
    """Download one take ElevenLabs made into the workspace's audio as `name`, once it is known to be audio, and keep
    a record of what made it. The take is named by its generation id, for one `create_elevenlabs_sfx` made in the
    workspace, or by the link ElevenLabs gave to it."""
    place = located(workspace)
    if take is not None and url is None:
        url = _known_link(place.folder, take)
    elif take is not None or url is None:
        raise invalid("Pass the take's generation id as take (--take), or its link as url (--url), and not both.")
    link = _link(url)
    named = audio_name(name, PurePosixPath(link.path).suffix.lower(), place.root, place.data, replace)
    target = place.root / named
    target.parent.mkdir(parents=True, exist_ok=True)
    # Hidden, so a listing of the audio never has a file still being written.
    partial = target.with_name(f".{target.name}.{secrets.token_hex(3)}.tmp")
    try:
        download(link.geturl(), partial)
        try:
            duration = ffmpeg.duration_seconds(partial)
        except AudioProductionError:
            raise AudioProductionError(
                "What the link gave could not be read as audio, so it was not saved. Pass a take's download_url from "
                "ElevenLabs.",
                "not-audio",
            ) from None
        replace_file(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    named_take = TAKE.search(link.path)
    session_id, generation_id = (named_take["session"], named_take["generation"]) if named_take else (None, take)
    make_data_directory(place.data)
    made = calls.saved(place.folder, generation_id, named, calls.content_of(target))
    record = record_of(named, duration, made, session_id, generation_id)
    keep_record(place.folder, record)
    return record


def record_of(
    name: str, duration: float, made: calls.Made | None, session_id: str | None, generation_id: str | None
) -> SfxRecord:
    """The record of the audio file `name`, saved now from the take `generation_id`, which `made` made."""
    return SfxRecord(
        name=name,
        model=made.call.model if made else None,
        prompt=made.call.prompt if made else None,
        parameters=made.call.parameters if made else SfxParameters(),
        duration_seconds=round(duration, 3),
        credits=made.take.credits if made else None,
        flow_id=made.call.flow_id if made else None,
        node_id=made.call.node_id if made else None,
        session_id=session_id,
        generation_id=generation_id,
        saved=datetime.now(UTC),
    )


def keep_record(folder: Path, record: SfxRecord) -> None:
    path = record_path(folder, record.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomically(path, record.model_dump_json(indent=2))


def record_path(folder: Path, name: str) -> Path:
    return folder / RECORDS / f"{name}.json"


def recorded(folder: Path) -> list[str]:
    """The names of the audio files there is a record of, whether or not they are still there."""
    records = folder / RECORDS
    return [path.relative_to(records).as_posix().removesuffix(".json") for path in records.rglob("*.json")]


def record(folder: Path, name: str) -> SfxRecord | None:
    """The record of what made the audio file `name`, or None when there is none."""
    try:
        return SfxRecord.model_validate_json(read_atomically(record_path(folder, name)))
    except (OSError, ValueError):
        return None


def download(url: str, path: Path) -> None:
    """Write what the link gives to `path`."""
    request = urllib.request.Request(url, headers={"User-Agent": DISTRIBUTION})
    try:
        with urllib.request.urlopen(request, timeout=DOWNLOAD_SECONDS) as response, path.open("wb") as file:
            written = 0
            while block := response.read(BLOCK_BYTES):
                written += len(block)
                if written > MAX_BYTES:
                    raise AudioProductionError(
                        f"The link gives more than {MAX_BYTES // (1024 * 1024)} MB, which is no sound effect, so "
                        "it was not saved.",
                        "not-audio",
                    )
                file.write(block)
    except urllib.error.HTTPError as error:
        raise AudioProductionError(
            f"ElevenLabs refused the link with HTTP {error.code}; its links stop working after a day or two. The take "
            "is still on its node in ElevenLabs, which read_sfx_activity links to.",
            "download-failed",
        ) from None
    except (urllib.error.URLError, TimeoutError) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        raise AudioProductionError(
            f"The sound could not be downloaded: {reason}. Check the connection and try again.", "download-failed"
        ) from None


def _known_link(folder: Path, take: str) -> str:
    """Where the take downloads from, as ElevenLabs last said."""
    link = calls.load(folder).links.get(take)
    if link is None:
        raise AudioProductionError(
            f"No take {take!r} is known in this workspace. Pass the generation id of a take create_elevenlabs_sfx made "
            "here, as read_sfx_activity lists them. For a take made another way, pass its download_url as url (--url).",
            "no-such-take",
        )
    return link


def _link(url: str) -> urllib.parse.SplitResult:
    """The link, once it is known to be one ElevenLabs serves what it made at."""
    link = urllib.parse.urlsplit(url.strip())
    host = (link.hostname or "").lower()
    ours = host == CONTENT_HOST or (host == FALLBACK_HOST and link.path.startswith(FALLBACK_PATH))
    if link.scheme != "https" or not ours:
        raise invalid(
            f"The link is not to a sound ElevenLabs made: it is on {host or 'no host'}. Pass a take's download_url "
            "from ElevenLabs, whole, with everything after its question mark."
        )
    return link


def audio_name(name: str, suffix: str, root: Path, data: Path, replace: bool) -> str:
    """The path in the audio directory the sound is saved at, with forward slashes."""
    path = path_named(name, f"doors/slam{suffix}")
    if path.suffix.lower() != suffix:
        raise invalid(
            f"ElevenLabs made an {suffix} file, so the name has to end in {suffix}: {path.with_suffix(suffix)}."
        )
    named = path.as_posix()
    taken = next((each for each in found(root, data).names if each.casefold() == named.casefold()), None)
    if taken is None and (root / named).exists():
        raise invalid(f"{root / named} is not an audio file, so a sound cannot be saved over it. Pick another name.")
    if taken is not None and not replace:
        raise AudioProductionError(
            f"There is already audio named {taken} in {root}. Pick another name, or pass replace (--replace) to save "
            "over it.",
            "already-exists",
        )
    return taken or named
