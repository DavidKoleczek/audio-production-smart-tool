"""Request ownership, recovery, file naming and saving shared by the audio providers."""

from collections.abc import Callable
from datetime import UTC, datetime
import os
from pathlib import Path
from typing import Any

from audio_production.capabilities.produce_audio.storage import calls, records
from audio_production.capabilities.produce_audio.storage.files import (
    Located,
    audio_name,
    sound_name,
    suffix_of,
    takes_of,
)
from audio_production.schemas import (
    AUDIO_SUFFIXES,
    AppTab,
    AudioCall,
    AudioCreated,
    AudioProductionError,
    AudioProvider,
    AudioRecord,
    RunRecord,
)
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.store import found
from audio_production.shared.files import replace as replace_file
from audio_production.shared.runs import store
from audio_production.shared.runs.requests import invalid

# Held from picking a take's name until its file is there, so takes saved at once never get the same number.
SAVING = "saving"
SAVING_SECONDS = 60

# Told of a sound as it is asked for: its name, its prompt, how many takes, and the files it was saved as before.
Begun = Callable[[str, str | None, int, list[str]], None]
# Keeps a sound that is filled in and not made as a form in a tab of the app: what it is to be made with, how many takes,
# and the files it was saved as before.
Drafted = Callable[[AudioCall, int, list[str]], AppTab]


def parent_run(folder: Path) -> RunRecord | None:
    run_id = os.environ.get(calls.RUN_VARIABLE)
    if run_id is None:
        return None
    run = next((each for each in store.load_runs(folder) if each.id == run_id), None)
    if run is None:
        raise invalid("The sound must be made in the workspace of the agent's run.")
    return run


def fills_in(run: RunRecord | None, draft: bool) -> bool:
    """Whether a sound is only filled in: when asked, and always in a run that was, whatever its agent passes."""
    return draft or (run is not None and run.request.get("draft") is True)


def filled_in(call: AudioCall, takes: int, files: list[str], drafted: Drafted) -> AudioCreated:
    return AudioCreated(call=call, saved=[], credits=None, tab=drafted(call, takes, files))


def label_of(name: str, place: Located, suffix: str) -> str:
    """The sound's name: the path it is saved at, without its extension. Checked before anything is
    charged."""
    path = name.strip().replace("\\", "/")
    # A name that ends as another kind of audio does is refused, not made a stranger one.
    if not path.lower().endswith(AUDIO_SUFFIXES):
        path += suffix
    return audio_name(path, suffix, place.root, place.data, replace=True)[: -len(suffix)]


def previous(
    place: Located, name: str, belongs: Callable[[AudioCall], bool]
) -> tuple[str, AudioCall | None, list[str]]:
    """The sound `name` names, by its label or one of its saved takes, including after a rename, among the calls that
    `belongs` takes: what it goes by, its last call, and its files, the last call's first."""
    there = {file.casefold() for file in found(place.root, place.data).names}
    matching: list[AudioCall] = []
    files: list[str] = []
    for call in reversed(calls.load(place.folder).calls):
        if not call.label or not belongs(call):
            continue
        saved = [file for take in call.takes for file in take.files if file.casefold() in there]
        if not saved:
            continue
        suffix = suffix_of(call)
        label = sound_name(call.label, saved, suffix)
        if not matching and any(file.casefold() == (name + suffix).casefold() for file in saved):
            if takes_of(label, suffix).fullmatch(name + suffix):
                name = label
            else:
                return name, call, [name + suffix]
        if label.casefold() == name.casefold():
            matching.append(call)
            files.extend(saved)
    return name, matching[0] if matching else None, files


def unfinished(
    folder: Path, asked: dict[str, Any], run: RunRecord | None, provider: AudioProvider, seconds: int
) -> AudioCall | None:
    """The call an earlier try at this same request began and did not see through: one with takes, or
    one of the same run that has none yet. One this process is at work on is left to it, and the request makes another
    sound."""
    ledger = calls.load(folder)
    run_id = run.id if run is not None else None
    call = next(
        (
            call
            for call in ledger.calls
            if call.audio_provider == provider
            and call.id in ledger.unsaved
            and ledger.unsaved[call.id].request == asked
            and ledger.unsaved[call.id].pid != os.getpid()
            and (call.takes or call.run_id == run_id)
        ),
        None,
    )
    if call is None:
        return None
    unsaved = ledger.unsaved[call.id]
    pid = unsaved.pid
    age = (datetime.now(UTC) - (unsaved.began or call.time)).total_seconds()
    # A process waits only so long, so the id of one that began before that is another process's by now.
    if pid is not None and age < seconds and store.alive(pid):
        raise AudioProductionError(
            f"Another process is making {asked['name']} with this same request. Wait for it: its takes are saved into "
            "the workspace's audio.",
            "already-running",
        )
    return call


def file_name(place: Located, name: str, replace: bool, call: AudioCall, suffix: str) -> str:
    """The name the sound's next take is saved under: the sound's own for its only take, else that and the number
    after the last one there is."""
    label = name if replace else call.label or name
    matches = [takes_of(label, suffix).fullmatch(name) for name in found(place.root, place.data).names]
    numbers = [int(match[1] or 1) for match in matches if match is not None]
    if replace or (not numbers and len(call.takes) == 1):
        return f"{label}{suffix}"
    return f"{label}-{max(numbers, default=0) + 1}{suffix}"


def save(place: Located, audio: Path, file: str, suffix: str, replace: bool, generation: str) -> AudioRecord:
    """Move the take `generation` that was downloaded to `audio` into the workspace's audio as `file`, once it is known
    to be audio, and keep a record of what made it."""
    named = audio_name(file, suffix, place.root, place.data, replace)
    try:
        duration = ffmpeg.duration_seconds(audio)
    except AudioProductionError:
        raise AudioProductionError("What the audio provider made could not be decoded.", "not-audio") from None
    if duration <= 0:
        raise AudioProductionError("What the audio provider made has no sound in it.", "not-audio")
    target = place.root / named
    target.parent.mkdir(parents=True, exist_ok=True)
    replace_file(audio, target)
    made = calls.saved(place.folder, generation, named, calls.content_of(target))
    record = records.record_of(named, duration, made, None, generation)
    records.keep_record(place.folder, record)
    return record
