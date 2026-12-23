"""The folders of a workspace's audio: make one, move one with everything in it, and delete one with its audio."""

import contextlib
from pathlib import Path

from audio_production.capabilities.manage_audio.files import delete_tracks, move_path, settled
from audio_production.schemas import AudioMove, AudioProductionError
from audio_production.shared import trash
from audio_production.shared.audio.names import path_named, within
from audio_production.shared.audio.store import directories, found
from audio_production.shared.runs.requests import invalid

EXAMPLE = "doors/heavy"
# What file managers leave in a folder they showed, which is not the person's to lose.
LEFT_BY_FILE_MANAGERS = (".ds_store", "thumbs.db", "desktop.ini")


def create_folder(name: str, workspace: Path | None = None, numbered: bool = False) -> str:
    """Make a folder in the workspace's audio, and any above it, and return its name."""
    root, _ = directories(workspace)
    new = settled(path_named(name, EXAMPLE).as_posix(), root, numbered)
    try:
        (root / new).mkdir(parents=True)
    except OSError as error:
        raise AudioProductionError(f"{root / new} could not be made: {error}. Pick another name.") from None
    return new


def move_folder(name: str, new_name: str, workspace: Path | None = None, numbered: bool = False) -> AudioMove:
    """Give the folder another path in the workspace's audio, which moves everything in it, and return both."""
    root, data = directories(workspace)
    old = _existing(name, root, data)
    new = path_named(new_name, EXAMPLE).as_posix()
    if new == old:
        return AudioMove(name=old, new_name=old)
    if within(new, old) and new.casefold() != old.casefold():
        raise invalid(f"{new} is inside {old}, and a folder cannot be moved into itself. Pick a name outside it.")
    new = settled(new, root, numbered, root / old)
    move_path(root / old, root / new)
    return AudioMove(name=old, new_name=new)


def delete_folder(name: str, workspace: Path | None = None) -> tuple[str, list[str]]:
    """Move the folder with the audio in it to the trash, and return its name and what is left of it: the files in it
    that no listing shows as audio, which are never deleted, by their paths in the workspace's audio."""
    root, data = directories(workspace)
    old = _existing(name, root, data)
    names = found(root, data).names
    inside = {each: (root / each).stat().st_size for each in names if within(each, old)}
    left = [
        file.relative_to(root).as_posix()
        for folder, _, files in (root / old).walk()
        for file in (folder / each for each in files)
        if file.relative_to(root).as_posix() not in inside and file.name.lower() not in LEFT_BY_FILE_MANAGERS
    ]
    if left:
        for each in inside:
            trash.send(root / each)
        for folder, _, _ in (root / old).walk(top_down=False):
            with contextlib.suppress(OSError):
                folder.rmdir()
    else:
        # As a whole, so the person can put it back as a whole.
        trash.send(root / old)
    delete_tracks(data, inside, root, [each for each in names if each not in inside])
    return old, sorted(left, key=str.casefold)


def _existing(name: str, root: Path, data: Path) -> str:
    """The folder asked for as `name`, as the directory has it. Case is ignored, as Windows and macOS do."""
    wanted = path_named(name, EXAMPLE).as_posix().casefold()
    folders = found(root, data).folders
    for each in folders:
        if each.casefold() == wanted:
            return each
    raise AudioProductionError(
        f"There is no folder named {name!r} in {root}. The folders there: {', '.join(folders) or 'none'}. Name one of "
        "them, or pass the --workspace it is in.",
        "no-such-folder",
    )
