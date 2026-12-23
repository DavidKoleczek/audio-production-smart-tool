"""What a recording, and a track saved from one, is named in a workspace's audio."""

from pathlib import Path, PurePosixPath
import re

from audio_production.schemas import AUDIO_SUFFIXES, AudioProductionError, RecordingSource
from audio_production.shared.audio.names import path_named

FOLDER = "recordings"
# Loses nothing, takes about half the space of a WAV, and has no limit on how long it is.
SUFFIX = ".flac"
SOURCE_NAMES: dict[RecordingSource, str] = {"computer": "PC", "microphone": "Microphone"}
# What Windows has no file names with.
REFUSED = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def new_name(name: str, root: Path) -> str:
    """The path in the audio directory for a file asked for as `name`, which none has yet."""
    path = path_named(name, f"voice/line{SUFFIX}")
    named = path if path.suffix.lower() in AUDIO_SUFFIXES else path.with_name(f"{path.name}{SUFFIX}")
    if (root / named).exists():
        raise AudioProductionError(
            f"There is already a file named {named} in {root}. Pick another name.", "already-exists"
        )
    return named.as_posix()


def numbered_name(source: RecordingSource, root: Path) -> str:
    """A name for a recording by what it is of, with the number after the highest one there."""
    label, folder = SOURCE_NAMES[source], root / FOLDER
    names = [file.name for file in folder.iterdir()] if folder.is_dir() else []
    numbered = [re.fullmatch(rf"{label} (\d+)\.\w+", name, re.IGNORECASE) for name in names]
    last = max((int(match[1]) for match in numbered if match), default=0)
    return f"{FOLDER}/{label} {last + 1}{SUFFIX}"


def track_name(recording: str, program: str, root: Path) -> str:
    """A name beside a recording for one program's track of it, numbered when it is taken."""
    path = PurePosixPath(recording)
    label = f"{path.stem} - {' '.join(REFUSED.sub(' ', program).split())}"
    number = 1
    while (root / (named := path.with_name(f"{label}{f' {number}' if number > 1 else ''}{SUFFIX}"))).exists():
        number += 1
    return named.as_posix()
