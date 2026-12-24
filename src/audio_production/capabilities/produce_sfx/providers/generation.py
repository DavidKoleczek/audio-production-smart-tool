"""Request ownership, recovery and file naming shared by sound effect providers."""

from collections.abc import Callable
from datetime import UTC, datetime
import os
from pathlib import Path
from typing import Any

from audio_production.capabilities.produce_sfx.storage import calls
from audio_production.capabilities.produce_sfx.storage.files import Located, audio_name, takes_of
from audio_production.schemas import AUDIO_SUFFIXES, AudioProductionError, AudioProvider, RunRecord, SfxCall
from audio_production.shared.audio.store import found
from audio_production.shared.runs import store
from audio_production.shared.runs.requests import invalid

# Held from picking a take's name until its file is there, so takes saved at once never get the same number.
SAVING = "saving"
SAVING_SECONDS = 60

# Told of a sound as it is asked for: its name, its prompt, how many takes, and the files it was saved as before.
Begun = Callable[[str, str | None, int, list[str]], None]


def parent_run(folder: Path) -> RunRecord | None:
    run_id = os.environ.get(calls.RUN_VARIABLE)
    if run_id is None:
        return None
    run = next((each for each in store.load_runs(folder) if each.id == run_id), None)
    if run is None:
        raise invalid("The sound must be made in the workspace of the agent's run.")
    return run


def label_of(name: str, place: Located, suffix: str) -> str:
    """The sound's name: the path it is saved at, without its extension. Checked before anything is
    charged."""
    path = name.strip().replace("\\", "/")
    # A name that ends as another kind of audio does is refused, not made a stranger one.
    if not path.lower().endswith(AUDIO_SUFFIXES):
        path += suffix
    return audio_name(path, suffix, place.root, place.data, replace=True)[: -len(suffix)]


def unfinished(
    folder: Path, asked: dict[str, Any], run: RunRecord | None, provider: AudioProvider, seconds: int
) -> SfxCall | None:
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


def file_name(place: Located, name: str, replace: bool, call: SfxCall, suffix: str) -> str:
    """The name the sound's next take is saved under: the sound's own for its only take, else that and the number
    after the last one there is."""
    label = name if replace else call.label or name
    matches = [takes_of(label, suffix).fullmatch(name) for name in found(place.root, place.data).names]
    numbers = [int(match[1] or 1) for match in matches if match is not None]
    if replace or (not numbers and len(call.takes) == 1):
        return f"{label}{suffix}"
    return f"{label}-{max(numbers, default=0) + 1}{suffix}"
