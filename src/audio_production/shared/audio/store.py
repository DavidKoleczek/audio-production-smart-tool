"""An audio directory on disk: the audio files in it, and the data directory where the tool keeps its own files."""

from pathlib import Path
import shutil
from typing import NamedTuple

from audio_production.schemas import AUDIO_FOLDER, AUDIO_SUFFIXES, AudioProductionError
from audio_production.shared.audio.moves import name_now

DATA_FOLDER = ".agents"
GITIGNORE = Path(__file__).with_name("data.gitignore")


def resolve_workspace(workspace: Path | None) -> Path:
    """The workspace as an absolute path, the working directory when None, refusing one that is not a folder.

    An audio directory given in its place stands for its workspace, the folder that holds it.
    """
    resolved = (workspace or Path.cwd()).resolve()
    if resolved.name == AUDIO_FOLDER:
        resolved = resolved.parent
    if not resolved.is_dir():
        raise AudioProductionError(
            f"{resolved} is not a folder, so it cannot be the workspace. Pass the project's top-level directory as "
            "--workspace.",
            "no-such-workspace",
        )
    return resolved


def directories(workspace: Path | None) -> tuple[Path, Path]:
    """The audio directory and the data directory of `workspace`, the working directory when None: its
    `.audio-production`, and the `.agents` in that."""
    root = resolve_workspace(workspace) / AUDIO_FOLDER
    return root, root / DATA_FOLDER


class Found(NamedTuple):
    """What is in a directory, whoever put it there, by paths with forward slashes."""

    names: list[str]  # every audio file
    folders: list[str]  # every folder, whether or not it holds audio


def found(root: Path, data: Path) -> Found:
    """The audio files and the folders in the directory, each in name order.

    Hidden files and folders are left out, and so is the data directory.
    """
    names: list[str] = []
    kept: list[str] = []
    if not root.is_dir():
        return Found(names, kept)
    for folder, folders, files in root.walk():
        folders[:] = [each for each in folders if not each.startswith(".") and (folder / each).resolve() != data]
        kept.extend((folder / each).relative_to(root).as_posix() for each in folders)
        names.extend(
            (folder / file).relative_to(root).as_posix()
            for file in files
            if not file.startswith(".") and Path(file).suffix.lower() in AUDIO_SUFFIXES
        )
    return Found(sorted(names, key=str.casefold), sorted(kept, key=str.casefold))


def audio_named(name: str, names: list[str], root: Path) -> str:
    """The name the audio file asked for as `name` has among `names`, the audio in `root`.

    Case is ignored, as Windows and macOS do.
    """
    wanted = name.replace("\\", "/").casefold()
    for each in names:
        if each.casefold() == wanted:
            return each
    now = name_now(root / DATA_FOLDER, name.replace("\\", "/"), names)
    renamed = f" It was renamed to {now}." if now is not None else ""
    raise AudioProductionError(
        f"There is no audio named {name!r} in {root}.{renamed} The audio there: {', '.join(names) or 'none'}. Name one "
        "of them, or pass the --workspace it is in.",
        "no-such-audio",
    )


def make_data_directory(data: Path) -> None:
    """Make the data directory, with a .gitignore that commits only what a project needs from it."""
    data.mkdir(parents=True, exist_ok=True)
    if not (data / ".gitignore").exists():
        shutil.copyfile(GITIGNORE, data / ".gitignore")
