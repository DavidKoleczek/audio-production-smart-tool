"""Where a workspace keeps what its agents do and the sounds they make, and what the files of a sound are called."""

from pathlib import Path
import re
from typing import NamedTuple

from audio_production.schemas import AudioCall, AudioProductionError
from audio_production.shared.audio.names import path_named
from audio_production.shared.audio.store import directories, found, resolve_workspace
from audio_production.shared.runs.requests import invalid

FOLDER = "sfx"
SUFFIX = ".mp3"


class Located(NamedTuple):
    """A workspace, as the agent that makes its sounds works in it."""

    workspace: Path
    root: Path  # its audio directory
    data: Path  # its data directory
    folder: Path  # where the agent's runs, calls, flows, and records are kept


def located(workspace: Path | None) -> Located:
    resolved = resolve_workspace(workspace)
    root, data = directories(resolved)
    return Located(resolved, root, data, data / FOLDER)


def suffix_of(call: AudioCall) -> str:
    """The extension of the files the call's takes are saved as."""
    if call.speech is not None:
        return speech_suffix(call.speech.output_format)
    return ".wav" if call.audio_provider == "chatgpt" else SUFFIX


def speech_suffix(output_format: str) -> str:
    """The extension of speech in this format, which ElevenLabs's name for the format starts with."""
    return f".{output_format.partition('_')[0]}"


def takes_of(label: str, suffix: str = SUFFIX) -> re.Pattern[str]:
    """Matches the files the takes of the sound `label` are saved as: under its name, and that and a number."""
    return re.compile(rf"{re.escape(label)}(?:-(\d+))?{re.escape(suffix)}", re.IGNORECASE)


def sound_name(label: str, files: list[str], suffix: str = SUFFIX) -> str:
    """What the sound `label` goes by, given the files saved from it: its label, until every one of them was renamed,
    and then the last one's name."""
    if not files or any(takes_of(label, suffix).fullmatch(file) for file in files):
        return label
    return files[-1].removesuffix(suffix)


def audio_name(name: str, suffix: str, root: Path, data: Path, replace: bool) -> str:
    """The path in the audio directory the sound is saved at, with forward slashes."""
    path = path_named(name, f"doors/slam{suffix}")
    if path.suffix.lower() != suffix:
        raise invalid(
            f"The provider makes a {suffix} file, so the name has to end in {suffix}: {path.with_suffix(suffix)}."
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
