"""The files a request or a message gives an agent to work from.

The workspace's own audio is given as it is, by the name the agent knows it by. Any other file is copied into its run's
folder, so the agent can still read it in a later turn of the session, whatever became of the one it was copied from.
"""

from pathlib import Path
import shutil

from audio_production.schemas import AUDIO_FOLDER, AUDIO_SUFFIXES, AudioProductionError

REFERENCES = "references"


def resolved(paths: list[Path]) -> list[Path]:
    """The paths made absolute, once each is known to be a file."""
    for path in paths:
        if not path.is_file():
            raise AudioProductionError(
                f"The reference {path} is not a file. Name each file to give the agent by its path.", "no-such-file"
            )
    return [path.resolve() for path in paths]


def audio_name(path: Path, workspace: Path) -> str | None:
    """The name of the audio at `path` in the workspace, its path in .audio-production; None when it is not the
    workspace's audio."""
    root = workspace / AUDIO_FOLDER
    if not path.is_relative_to(root):
        return None
    name = path.relative_to(root)
    hidden = any(part.startswith(".") for part in name.parts)
    return None if hidden or name.suffix.lower() not in AUDIO_SUFFIXES else name.as_posix()


def given(paths: list[Path], run_folder: Path, workspace: Path) -> list[str]:
    """Copy each file into the run's references, but for the workspace's own audio, and return what the run keeps each
    by: the name of the copy, numbered when another has the file's own, or the audio's path from the workspace."""
    kept: list[str] = []
    for source in resolved(paths):
        audio = audio_name(source, workspace)
        kept.append(_copied(source, run_folder / REFERENCES) if audio is None else f"{AUDIO_FOLDER}/{audio}")
    return kept


def files(run_folder: Path, kept: list[str], workspace: Path) -> list[Path]:
    """Where each file is that the run keeps by these."""
    # The name of a copy has no slash in it.
    return [workspace / each if "/" in each else run_folder / REFERENCES / each for each in kept]


def is_copy(path: Path, folder: Path) -> bool:
    """Whether `path` is of a copy that a run in `folder` keeps."""
    return path.parent.name == REFERENCES and path.is_relative_to(folder) and ".." not in path.parts


def _copied(source: Path, folder: Path) -> str:
    name, number = source.name, 2
    while True:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            # Made only where there is none, so messages sent at once never write to one file.
            with source.open("rb") as content, (folder / name).open("xb") as copy:
                shutil.copyfileobj(content, copy)
            return name
        except FileExistsError:
            name = f"{source.stem}-{number}{source.suffix}"
            number += 1
        except OSError as error:
            raise AudioProductionError(
                f"The reference {source} could not be copied to {folder}: {error}. Check that it can be read and that "
                "the disk has room."
            ) from None
