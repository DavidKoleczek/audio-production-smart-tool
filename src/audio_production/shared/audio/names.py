"""What the audio files and folders of an audio directory can be named: by their paths in it, with forward slashes."""

from collections.abc import Callable
from pathlib import PurePosixPath, PureWindowsPath
import re

from audio_production.schemas import AUDIO_SUFFIXES
from audio_production.shared.runs.requests import invalid

# What Windows has no file names with. They are refused on every system, so a project's audio opens on any of them.
REFUSED = re.compile(r'[<>:"|?*\x00-\x1f]')


def path_named(name: str, example: str) -> PurePosixPath:
    """`name` as a path, once it is known to be one inside the directory that a listing shows under that name."""
    path = PurePosixPath(name.strip().replace("\\", "/"))
    outside = path.is_absolute() or PureWindowsPath(name).drive or ".." in path.parts
    hidden = any(part.startswith(".") for part in path.parts)
    # Windows drops a dot or a space from the end of a name.
    dropped = any(part.endswith((".", " ")) for part in path.parts)
    if outside or not path.name or hidden or dropped or REFUSED.search(path.as_posix()):
        raise invalid(
            f"{name!r} is not a path in the workspace's audio. Name it by a path there with no hidden parts, no part "
            f'that ends in a dot or a space, and none of < > : " | ? *, such as {example}.'
        )
    return path


def within(path: str, folder: str) -> bool:
    """Whether `path` is `folder` or anything inside it, whatever the case, as Windows and macOS take names."""
    start = path[: len(folder)].casefold()
    return start == folder.casefold() and path[len(folder) : len(folder) + 1] in ("", "/")


def moved_path(path: str, name: str, new_name: str) -> str:
    """Where `path` is once `name` has become `new_name`: with it when it is `name` or inside it, and as it was
    otherwise."""
    return f"{new_name}{path[len(name) :]}" if within(path, name) else path


def free_name(name: str, taken: Callable[[str], bool]) -> str:
    """`name`, or when it is taken the first of `name (2)`, `name (3)`, and so on that is not.

    The number goes before an audio file's extension, as in `slam (2).mp3`.
    """
    path = PurePosixPath(name)
    stem, suffix = (path.stem, path.suffix) if path.suffix.lower() in AUDIO_SUFFIXES else (path.name, "")
    number, free = 2, name
    while taken(free):
        free = path.with_name(f"{stem} ({number}){suffix}").as_posix()
        number += 1
    return free
