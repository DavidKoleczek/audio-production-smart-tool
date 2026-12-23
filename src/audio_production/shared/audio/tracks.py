"""The tracks of the recordings of what the computer plays: what each program played, in a file of its own beside the
recording. They are kept in the data directory, a folder for each recording."""

from datetime import UTC, datetime
from pathlib import Path
import secrets
from typing import NamedTuple

from pydantic import BaseModel, Field

from audio_production.schemas import AudioProductionError
from audio_production.shared.audio.names import moved_path
from audio_production.shared.audio.store import make_data_directory
from audio_production.shared.files import read_atomically, write_atomically

FOLDER = "tracks"
INDEX = "tracks.json"
# How many parsed tracks.json files are remembered before the cache is cleared.
INDEX_CACHE_SIZE = 512


class Track(BaseModel):
    """What one program played in a recording. Its file is as long as the recording, and silent where it was."""

    program: str
    file: str
    start_seconds: float = Field(description="When the program was first heard in the recording")
    end_seconds: float | None = Field(default=None, description="When it was last heard; None until the recording ends")


class RecordingTracks(BaseModel):
    """tracks.json in the folder of a recording's tracks."""

    recording: str = Field(description="The path the recording was saved at, in the audio directory")
    size_bytes: int | None = Field(
        default=None,
        description="How large the recording's file is, which it is known by once it is renamed or moved; None until "
        "the recording ends",
    )
    tracks: list[Track] = Field(default_factory=list, description="In the order the programs were first heard")


class KeptTracks(NamedTuple):
    folder: Path
    index: RecordingTracks


_parsed: dict[tuple[str, int, int], RecordingTracks] = {}


def new_folder(data: Path) -> Path:
    """A folder for the tracks of a recording that starts now. Those made later come later by name."""
    return data / FOLDER / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"


def make_folder(folder: Path) -> None:
    """Make the folder `new_folder` named, in a data directory that may not be there yet."""
    make_data_directory(folder.parents[1])
    folder.mkdir(parents=True)


def write_index(folder: Path, index: RecordingTracks) -> None:
    write_atomically(folder / INDEX, index.model_dump_json(indent=2))


def follow_move(data: Path, name: str, new_name: str) -> None:
    """Keep the tracks of the recording `name`, or of those in the folder it is, under `new_name`."""
    for folder, index in kept_tracks(data):
        moved = moved_path(index.recording, name, new_name)
        if moved != index.recording:
            write_index(folder, index.model_copy(update={"recording": moved}))


class TrackIndex:
    """The tracks kept in a workspace, indexed for constant-time lookup while listing audio."""

    def __init__(self, kept: list[KeptTracks]) -> None:
        self._by_size: dict[int, list[KeptTracks]] = {}
        self._unfinished: dict[str, KeptTracks] = {}
        for each in kept:
            if each.index.size_bytes is not None:
                self._by_size.setdefault(each.index.size_bytes, []).append(each)
            else:
                self._unfinished.setdefault(each.index.recording, each)

    def of(self, name: str, size_bytes: int) -> KeptTracks | None:
        """The tracks of the audio file `name`; None for one that has none."""
        same = self._by_size.get(size_bytes)
        if same:
            for each in same:
                if each.index.recording == name:
                    return each
            return same[0]
        return self._unfinished.get(name)


def kept_tracks(data: Path) -> list[KeptTracks]:
    """The tracks of every recording, the newest first."""
    root = data / FOLDER
    if not root.is_dir():
        return []
    try:
        entries = sorted(root.iterdir(), key=lambda entry: entry.name, reverse=True)
    except OSError:
        return []
    kept: list[KeptTracks] = []
    for folder in entries:
        path = folder / INDEX
        try:
            status = path.stat()
            key = (str(path), status.st_mtime_ns, status.st_size)
            index = _parsed.get(key)
            if index is None:
                index = RecordingTracks.model_validate_json(read_atomically(path))
                if len(_parsed) >= INDEX_CACHE_SIZE:
                    _parsed.clear()
                _parsed[key] = index
            kept.append(KeptTracks(folder, index))
        except (OSError, ValueError):
            continue
    return kept


def track_index(data: Path) -> TrackIndex:
    """An index over `kept_tracks(data)`, so listing many files looks up each in constant time."""
    return TrackIndex(kept_tracks(data))


def tracks_of(name: str, size_bytes: int, kept: list[KeptTracks]) -> KeptTracks | None:
    """Those among `kept` of the audio file `name`; None for one that has none.

    They are found by the size of the file, which no other recording has, so a file that was renamed keeps them, and a
    file that was changed or replaced, which they no longer line up with, does not.
    """
    return TrackIndex(kept).of(name, size_bytes)


def track_named(program: str, name: str, root: Path, data: Path) -> tuple[Path, Track]:
    """The track of `program` in the recording `name`, and its file. Case is ignored in `program`."""
    kept = track_index(data).of(name, (root / name).stat().st_size)
    tracks = kept.index.tracks if kept else []
    for track in tracks:
        if kept and track.program.casefold() == program.casefold():
            return kept.folder / Path(track.file).name, track
    known = f"Its tracks: {', '.join(track.program for track in tracks)}." if tracks else "It has no tracks."
    raise AudioProductionError(
        f"{name} has no track of {program!r}. {known} Only a recording of what the computer plays on Windows has them.",
        "no-such-track",
    )
