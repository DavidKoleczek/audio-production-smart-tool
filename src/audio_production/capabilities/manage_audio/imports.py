"""Bring audio files, and folders of them, from anywhere on the machine into a workspace."""

from pathlib import Path, PurePosixPath
import shutil

from audio_production.capabilities.manage_audio.files import put
from audio_production.capabilities.manage_audio.folders import EXAMPLE, create_folder
from audio_production.schemas import AUDIO_SUFFIXES, AudioImports, AudioProductionError, AudioRefusal
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.names import path_named
from audio_production.shared.audio.store import directories, resolve_workspace

# What a file that is audio under no name a listing shows is kept as, such as a video, for the sound in it.
CONVERTED_SUFFIX = ".flac"


def import_audio(paths: list[Path], folder: str | None = None, workspace: Path | None = None) -> AudioImports:
    """Copy each file and folder at `paths` into `folder` of the workspace's audio, or to its top, under a numbered
    name where its own is taken. What cannot come in is refused with why, and the rest still comes in."""
    workspace = resolve_workspace(workspace)
    into = path_named(folder, EXAMPLE).as_posix() if folder else ""
    imports = AudioImports()
    for path in paths:
        if path.is_dir():
            _import_folder(path.resolve(), into, workspace, imports)
        else:
            _import_file(path, into, path.name, workspace, imports)
    return imports


def _import_folder(source: Path, into: str, workspace: Path, imports: AudioImports) -> None:
    """Bring in the folder `source` under its own name, with the folders in it and the audio in each."""
    # Read before anything is made, so a folder of the workspace's own audio never takes in its copy.
    walked: list[tuple[Path, list[str]]] = []
    for folder, folders, files in source.walk():
        folders[:] = sorted(each for each in folders if not each.startswith("."))
        walked.append((folder, sorted(files)))
    top = ""
    for folder, files in walked:
        inside = folder.relative_to(source).as_posix()
        shown = source.name if inside == "." else f"{source.name}/{inside}"
        try:
            # The first is the folder itself, which the rest go in under the name it takes.
            place = create_folder(
                _joined(into, source.name) if inside == "." else f"{top}/{inside}", workspace, numbered=True
            )
        except AudioProductionError as error:
            imports.refused.append(AudioRefusal(name=shown, reason=error.reason, message=str(error)))
            if inside == ".":
                return
            continue
        top = top or place
        imports.folders.append(place)
        for file in files:
            if not file.startswith(".") and Path(file).suffix.lower() in AUDIO_SUFFIXES:
                _import_file(folder / file, place, f"{shown}/{file}", workspace, imports)


def _import_file(path: Path, into: str, shown: str, workspace: Path, imports: AudioImports) -> None:
    root, _ = directories(workspace)
    kept = path.suffix.lower() in AUDIO_SUFFIXES
    name = path.name if kept else f"{path.name if not path.suffix else path.stem}{CONVERTED_SUFFIX}"
    try:
        if not path.is_file():
            raise AudioProductionError(f"{path} is not a file. Pass the path of an audio file.", "no-such-file")
        named = path_named(_joined(into, name), "doors/slam.mp3").as_posix()
        if kept and (root / named).exists() and (root / named).samefile(path):
            # It is there already.
            imports.audio.append(named)
            return
        ffmpeg.require_audio(path)
        imports.audio.append(put(lambda partial: _bring(path, partial, kept), named, workspace, numbered=True))
    except AudioProductionError as error:
        imports.refused.append(AudioRefusal(name=shown, reason=error.reason, message=str(error)))


def _bring(path: Path, partial: Path, kept: bool) -> None:
    if not kept:
        ffmpeg.write_flac(path, partial)
        return
    try:
        shutil.copyfile(path, partial)
    except OSError as error:
        raise AudioProductionError(
            f"{path} could not be copied to {partial.parent}: {error}. Check that the disk has room."
        ) from None


def _joined(folder: str, name: str) -> str:
    return (PurePosixPath(folder) / name).as_posix()
