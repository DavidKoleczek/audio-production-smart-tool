"""The files the app offers to attach to a message besides the audio it lists: those the person pinned, those given to
an agent before, and those in the folders they pinned."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime
import os
from pathlib import Path
import re
import stat

from pydantic import TypeAdapter

from audio_production.capabilities.app.settings import STATE_FOLDER
from audio_production.schemas import (
    AUDIO_SUFFIXES,
    AppReferences,
    AudioProductionError,
    FileSort,
    FolderReference,
    ReferenceEntry,
    ReferenceFolderPage,
    ReferenceLibrary,
)
from audio_production.shared.audio.store import directories, make_data_directory
from audio_production.shared.files import locked, read_atomically, write_atomically
from audio_production.shared.runs.references import audio_name, is_copy

# What the person pinned, and the folder they last chose from, in the app's folder of a data directory.
REFERENCES = "references.json"
# The files a pinned folder lists at a time, so a folder of thousands still shows at once and the rest on asking.
FOLDER_ENTRIES = 500
# The folders a pinned folder's listing goes into at a time, so one as large as a whole drive still answers soon.
FOLDER_VISITS = 1000
# The folders a pinned folder's listing leaves out beside hidden ones, which hold what a tool made for itself.
SKIPPED_FOLDERS = ("node_modules", "__pycache__")


def entry(path: Path, workspace: Path) -> ReferenceEntry:
    """The file at `path` as the app offers it."""
    return ReferenceEntry(name=audio_name(path, workspace) or path.name, path=path, audio=_is_audio(path))


def library(used: list[Path], workspace: Path) -> ReferenceLibrary:
    """What is pinned and what was `used` before in the workspace, of what is still there."""
    kept = _read(workspace)
    return ReferenceLibrary(
        pinned=[entry(path, workspace) for path in kept.pins if path.is_file()],
        used=[entry(path, workspace) for path in used],
        folders=kept.folders,
    )


def offered(path: Path, chosen: set[Path], workspace: Path) -> Path:
    """`path`, once it is known to be a file the app offers in the workspace, or one `chosen` in the file dialog, so no
    other file on this machine can be played or sent through the app."""
    kept = _read(workspace)
    # A path that climbs out with `..` would still start with the folder's.
    if ".." not in path.parts and (
        path in chosen
        or path in kept.pins
        or audio_name(path, workspace) is not None
        or is_copy(path, directories(workspace)[1])
        or any(path.is_relative_to(folder) for folder in kept.folders)
    ):
        return path
    raise AudioProductionError(
        f"{path} is not a file the app offers to attach. Choose it in the file dialog, or pin the folder it is in.",
        "not-offered",
    )


def dialog_folder(workspace: Path, first: Path | None = None) -> Path:
    """Where the dialogs open: where the person last chose from in the workspace, while that is there. Until then it is
    `first`, or without it the workspace's audio."""
    folder = _read(workspace).last_folder
    places = (folder, first or directories(workspace)[0])
    return next((each for each in places if each is not None and each.is_dir()), workspace)


def remember_folder(folder: Path, workspace: Path) -> None:
    """Keep `folder` as where the person last chose from."""
    _change(lambda kept: kept.model_copy(update={"last_folder": folder}), workspace)


def pin(path: Path, workspace: Path) -> None:
    """Keep a file among those pinned, or a folder among those to attach files from."""

    def added(kept: AppReferences) -> AppReferences:
        if path.is_dir():
            return kept.model_copy(update={"folders": list(dict.fromkeys([*kept.folders, path]))})
        return kept.model_copy(update={"pins": list(dict.fromkeys([*kept.pins, path]))})

    _change(added, workspace)


def unpin(path: Path, workspace: Path) -> None:
    """Take a file or a folder out of what is pinned, leaving it where it is."""

    def without(paths: list[Path]) -> list[Path]:
        return [each for each in paths if each != path]

    _change(
        lambda kept: kept.model_copy(update={"pins": without(kept.pins), "folders": without(kept.folders)}), workspace
    )


def follow_move(name: str, new_name: str, workspace: Path | None = None) -> None:
    """Keep what is pinned of the audio file or the folder `name` under `new_name`."""
    root, _ = directories(workspace)
    old, new = root / name, root / new_name

    def after(path: Path) -> Path:
        return new / path.relative_to(old) if path.is_relative_to(old) else path

    def follow(kept: AppReferences) -> AppReferences:
        return AppReferences(
            pins=[after(path) for path in kept.pins],
            folders=[after(path) for path in kept.folders],
            last_folder=None if kept.last_folder is None else after(kept.last_folder),
        )

    kept = _read(workspace)
    if follow(kept) != kept:
        _change(follow, workspace)


def list_folder(folder: Path, after: str | None, sort: FileSort, workspace: Path) -> ReferenceFolderPage:
    """A page of the files in a pinned folder and in the folders in it: those in a folder as `sort` says, then each
    folder in it, by name, the same way. What is hidden and tool caches are left out, and so are links to folders, which
    could lead back up.

    A page ends at `FOLDER_ENTRIES` files or once it has gone into `FOLDER_VISITS` folders. Pass the `after` it returns
    for the next, with the same `sort`.
    """
    pinned = _read(workspace).folders
    if folder not in pinned:
        raise AudioProductionError(
            f"{folder} is not a pinned folder. Those pinned are: {', '.join(map(str, pinned)) or 'none'}.",
            "missing-folder",
        )
    entries: list[FolderReference] = []
    visits = 0
    reached = _place(after)
    try:
        for place, modified in _walk(folder, (), reached, sort):
            if len(entries) >= FOLDER_ENTRIES or visits >= FOLDER_VISITS:
                return ReferenceFolderPage(entries=entries, after=_after(reached))
            reached = place
            if modified is None:
                visits += 1
                continue
            *inside, name = (each[-1] for each in place)
            path = folder.joinpath(*inside, name)
            entries.append(
                FolderReference(name=name, path=path, audio=_is_audio(path), folder="/".join(inside), modified=modified)
            )
    except OSError as error:
        raise AudioProductionError(
            f"Could not read the pinned folder {folder}: {error}. If it moved, unpin it and pin it from where it is "
            "now.",
            "missing-folder",
        ) from None
    return ReferenceFolderPage(entries=entries, after=None)


def _is_audio(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_SUFFIXES


def _path(workspace: Path | None) -> Path:
    return directories(workspace)[1] / STATE_FOLDER / REFERENCES


def _read(workspace: Path | None) -> AppReferences:
    try:
        return AppReferences.model_validate_json(read_atomically(_path(workspace)))
    except (OSError, ValueError):
        return AppReferences()


def _change(change: Callable[[AppReferences], AppReferences], workspace: Path | None) -> None:
    """Keep what `change` makes of what is kept. One process at a time changes it."""
    path = _path(workspace)
    try:
        make_data_directory(directories(workspace)[1])
        path.parent.mkdir(exist_ok=True)
        with locked(path):
            write_atomically(path, change(_read(workspace)).model_dump_json(indent=2))
    except OSError as error:
        raise AudioProductionError(
            f"Could not save what is pinned to {path}: {error}. Check that the folder can be written."
        ) from None


# A name in the order a file manager lists it, whatever its case and with `2` before `10`: its runs of digits as numbers
# between the text around them, so the same place in two names holds the same kind of piece.
type _Order = tuple[tuple[int, str], ...]
# Where a file or a folder comes among those beside it: whether it is a folder, which comes after the files, for a file
# listed by when it last changed that time in nanoseconds counted down, so the latest is first, and 0 otherwise, its
# name's order, and its name, to tell apart names that order the same.
type _Rank = tuple[bool, int, _Order, str]
# Where something is in a pinned folder's listing: the rank of each folder down to it and then its own.
type _Place = tuple[_Rank, ...]

# A place as a page gives it to start the next from: its ranks without their orders, which the names give.
_AFTER = TypeAdapter(list[tuple[bool, int, str]])


def _rank(folder: bool, time: int, name: str) -> _Rank:
    pieces = re.split(r"(\d+)", name.casefold())
    order = tuple((int(piece), "") if index % 2 else (0, piece) for index, piece in enumerate(pieces))
    return folder, time, order, name


def _after(place: _Place) -> str:
    return _AFTER.dump_json([(folder, time, name) for folder, time, _, name in place]).decode()


def _place(after: str | None) -> _Place:
    """The place `_after` gave; before everything for None."""
    if after is None:
        return ()
    try:
        return tuple(_rank(*each) for each in _AFTER.validate_json(after))
    except ValueError:
        raise AudioProductionError(
            f"{after!r} is not where a page of a pinned folder ended. Pass the `after` of the page before.",
            "bad-arguments",
        ) from None


def _walk(directory: Path, place: _Place, start: _Place, sort: FileSort) -> Iterator[tuple[_Place, datetime | None]]:
    """What is in `directory` past `start`, in listing order, each with its place: each file with when it was last
    written, and each folder, with none, before what is in it."""
    try:
        found = _scan(directory, sort)
    except OSError:
        # A folder inside the pinned one that cannot be read is left out, as a file manager does.
        if not place:
            raise
        return
    for rank, modified in found:
        here = (*place, rank)
        if here > start:
            yield here, modified
        # A page that ended inside this folder goes on from there.
        if modified is None and (here > start or start[: len(here)] == here):
            yield from _walk(directory / rank[-1], here, start, sort)


def _scan(directory: Path, sort: FileSort) -> list[tuple[_Rank, datetime | None]]:
    """The files in `directory`, each with when it was last written, and the folders, with none, in listing order."""
    listed: list[tuple[_Rank, datetime | None]] = []
    # scandir rather than iterdir, since on Windows what it finds comes with the attribute that hides it.
    with os.scandir(directory) as found:
        for each in found:
            try:
                if _hidden(each):
                    continue
                if each.is_dir(follow_symlinks=False):
                    if not each.is_junction() and each.name not in SKIPPED_FOLDERS:
                        listed.append((_rank(True, 0, each.name), None))
                elif each.is_file():
                    written = each.stat()
                    time = -written.st_mtime_ns if sort == "latest" else 0
                    modified = datetime.fromtimestamp(written.st_mtime, UTC)
                    listed.append((_rank(False, time, each.name), modified))
            except (OSError, OverflowError, ValueError):
                # One that went away since, or whose time is past what a date can say.
                continue
    return sorted(listed, key=lambda each: each[0])


def _hidden(found: os.DirEntry[str]) -> bool:
    """Whether the platform's file manager hides `found`: by the dot its name starts with, or by the attribute Windows
    or the flag macOS marks it with."""
    if found.name.startswith("."):
        return True
    status = found.stat(follow_symlinks=False)
    return bool(
        getattr(status, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN
        or getattr(status, "st_flags", 0) & stat.UF_HIDDEN
    )
