"""The audio files of a workspace: rename or move one, copy one, and delete one."""

from collections.abc import Callable, Generator
import contextlib
from pathlib import Path, PurePosixPath
import secrets
import shutil

from audio_production.schemas import AUDIO_SUFFIXES, AudioMove, AudioProductionError
from audio_production.shared import trash
from audio_production.shared.audio.names import free_name, path_named
from audio_production.shared.audio.store import audio_named, directories, found, make_data_directory
from audio_production.shared.audio.tracks import track_index
from audio_production.shared.files import locked, rename
from audio_production.shared.runs.requests import invalid

EXAMPLE = "doors/slam.mp3"
# Held while files change their names and what is kept by those names follows, so neither is read half done.
CHANGING = "audio"


@contextlib.contextmanager
def changing(workspace: Path | None) -> Generator[None]:
    """Holds the workspace's audio while the block runs, so one process at a time moves and deletes files in it."""
    _, data = directories(workspace)
    make_data_directory(data)
    with locked(data / CHANGING):
        yield


def move_audio(name: str, new_name: str, workspace: Path | None = None, numbered: bool = False) -> AudioMove:
    """Give the audio file another path in the workspace's audio, which moves it, and return both."""
    root, data = directories(workspace)
    old = audio_named(name, found(root, data).names, root)
    new = _named_as(old, new_name)
    if new == old:
        return AudioMove(name=old, new_name=old)
    source = root / old
    new = settled(new, root, numbered, source)
    move_path(source, root / new)
    return AudioMove(name=old, new_name=new)


def copy_audio(name: str, new_name: str, workspace: Path | None = None, numbered: bool = False) -> AudioMove:
    """Copy the audio file to another path in the workspace's audio, and return both."""
    root, data = directories(workspace)
    original = audio_named(name, found(root, data).names, root)
    new = _named_as(original, new_name)

    def copy(partial: Path) -> None:
        try:
            shutil.copy2(root / original, partial)
        except OSError as error:
            raise AudioProductionError(
                f"{original} could not be copied to {root / new}: {error}. Check that the disk has room."
            ) from None

    return AudioMove(name=original, new_name=put(copy, new, workspace, numbered))


def delete_audio(name: str, workspace: Path | None = None) -> str:
    """Move the audio file to the trash, with the tracks a recording has, and return the name it had."""
    root, data = directories(workspace)
    names = found(root, data).names
    named = audio_named(name, names, root)
    size = (root / named).stat().st_size
    trash.send(root / named)
    delete_tracks(data, {named: size}, root, [each for each in names if each != named])
    return named


def delete_tracks(data: Path, deleted: dict[str, int], root: Path, left: list[str]) -> None:
    """Move the tracks of the recordings `deleted`, each with the size its file had, to the trash, but for those that a
    copy among `left` still has."""
    tracks = track_index(data)
    theirs = {kept.folder for name, size in deleted.items() if (kept := tracks.of(name, size)) is not None}
    if not theirs:
        return
    for name in left:
        with contextlib.suppress(OSError):
            kept = tracks.of(name, (root / name).stat().st_size)
            if kept is not None:
                theirs.discard(kept.folder)
    for folder in theirs:
        # The recording is deleted already. Tracks that stay behind are in no listing.
        with contextlib.suppress(AudioProductionError):
            trash.send(folder)


def put(make: Callable[[Path], None], name: str, workspace: Path | None, numbered: bool) -> str:
    """Have `make` write a new audio file aside, give it `name` once it is whole, and return the name it took."""
    root, _ = directories(workspace)
    target = root / settled(name, root, numbered)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Hidden, so a listing of the audio never has a file still being written, and with the extension ffmpeg goes by.
    partial = target.with_name(f".{target.stem}.{secrets.token_hex(3)}{target.suffix}")
    try:
        make(partial)
        with changing(workspace):
            named = settled(name, root, numbered)
            rename(partial, root / named)
    finally:
        partial.unlink(missing_ok=True)
    return named


def settled(name: str, root: Path, numbered: bool, own: Path | None = None) -> str:
    """`name` when nothing but `own`, what is taking it, has it. When something does, the first numbered name that is
    free with `numbered`, and a failure without."""

    def taken(each: str) -> bool:
        target = root / each
        # The same file under another case is the file itself, on a file system that ignores case.
        return target.exists() and not (own is not None and target.samefile(own))

    if not taken(name):
        return name
    if numbered:
        return free_name(name, taken)
    raise AudioProductionError(
        f"There is already something named {name} in {root}. Pick another name, or pass numbered (--numbered) to take "
        "the next free name like it.",
        "already-exists",
    )


def move_path(source: Path, target: Path) -> None:
    """Move the file or the folder at `source` to `target`, making the folders `target` is in."""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        rename(source, target)
    except PermissionError:
        raise AudioProductionError(
            f"{source} could not be moved to {target}, since something has it open. Stop it when it is being "
            "recorded, or close the program that has it, then move it again.",
            "in-use",
        ) from None
    except OSError as error:
        raise AudioProductionError(f"{source} could not be moved to {target}: {error}.") from None


def _named_as(old: str, new_name: str) -> str:
    """The path asked for as `new_name` for the file `old`, or for a copy of it, which ends as `old` does."""
    suffix = PurePosixPath(old).suffix
    into = new_name.strip().replace("\\", "/")
    if into.endswith("/"):
        return path_named(f"{into}{PurePosixPath(old).name}", EXAMPLE).as_posix()
    path = path_named(new_name, EXAMPLE)
    if path.suffix.lower() not in AUDIO_SUFFIXES:
        path = path.with_name(f"{path.name}{suffix}")
    if path.suffix.lower() != suffix.lower():
        raise invalid(
            f"{new_name!r} ends in {path.suffix} and {old} in {suffix}. Moving or copying a file does not convert it, "
            f"so end the new name in {suffix}."
        )
    return path.as_posix()
