"""Read what the agents that make a workspace's sound effects did: their runs, the events, the calls they made, and the
files they were given to work from."""

from pathlib import Path
from typing import NamedTuple

from audio_production.capabilities.produce_sfx import chats
from audio_production.capabilities.produce_sfx.providers import elevenlabs_flows
from audio_production.capabilities.produce_sfx.storage import calls
from audio_production.capabilities.produce_sfx.storage.files import Located, located, sound_name
from audio_production.schemas import RunEvent, RunRecord, SfxActivity, SfxCall
from audio_production.shared.audio import moves
from audio_production.shared.audio.store import found
from audio_production.shared.runs import references, steering, store
from audio_production.shared.runs.requests import invalid

CURSOR_SEPARATOR = ","
# How many are returned, the latest.
USED = 50


def read_sfx_activity(workspace: Path | None = None, after: str | None = None) -> SfxActivity:
    """Every run of the workspace's agents, every call they made, and every event, or only the events after `after`, a
    cursor an earlier call gave. Reads only."""
    place = located(workspace)
    # Read before their events, so a run read as ended has its last event there.
    runs = [store.as_it_is(run) for run in store.load_runs(place.folder)]
    events, cursor = _events(place.folder, runs, after)
    there = {name.casefold() for name in found(place.root, place.data).names}
    ledger = calls.load(place.folder)
    return SfxActivity(
        runs=runs,
        events=events,
        calls=[_with_files_there(call, there) for call in ledger.calls],
        chat_names=chats.names(place.folder),
        flow=elevenlabs_flows.current(place.folder),
        credits=ledger.credits,
        cursor=cursor,
    )


def used_references(workspace: Path) -> list[Path]:
    """What the requests and messages in the workspace gave an agent, the latest first, each once, of what is still
    there."""
    place = located(workspace)
    names = found(place.root, place.data).names
    used: list[Path] = []
    copies: set[tuple[str, int]] = set()
    for run in reversed(store.load_runs(place.folder)):
        run_folder = store.run_folder(place.folder, run.id)
        told = [kept for message in steering.sent(run_folder) for kept in message.references]
        kept = [*run.request.get("references", []), *told]
        for path in reversed(references.files(run_folder, kept, place.workspace)):
            audio = references.audio_name(path, place.workspace)
            if audio is not None:
                now = audio if audio in names else moves.name_now(place.data, audio, names)
                if now is not None and place.root / now not in used:
                    used.append(place.root / now)
            elif path.is_file():
                # A file given to several runs is copied into each, so it counts once, by its name and size.
                copy = (path.name.lower(), path.stat().st_size)
                if copy not in copies:
                    copies.add(copy)
                    used.append(path)
        if len(used) >= USED:
            break
    return used[:USED]


class RunActivity(NamedTuple):
    """A run, with everything that came of it."""

    run: RunRecord
    events: list[RunEvent]
    calls: list[SfxCall]


def of_runs(place: Located, runs: list[RunRecord]) -> list[RunActivity]:
    """What came of each of `runs`."""
    there = {name.casefold() for name in found(place.root, place.data).names}
    made = calls.load(place.folder).calls if runs else []
    return [
        RunActivity(
            run=run,
            events=store.read_events(store.run_folder(place.folder, run.id) / store.EVENTS)[0],
            calls=[_with_files_there(call, there) for call in made if call.run_id == run.id],
        )
        for run in runs
    ]


def _events(folder: Path, runs: list[RunRecord], after: str | None) -> tuple[list[RunEvent], str | None]:
    """The events of `runs` past the cursor `after`, each run's together, and the cursor to read on from.

    Runs go on at the same time, so the cursor is how far into its events the reader got for each run still going, and
    for the newest run, which the runs begun since come after. It stays good as more runs are added.
    """
    at = {run.id: index for index, run in enumerate(runs)}
    offsets: dict[str, int] = {}
    for part in after.split(CURSOR_SEPARATOR) if after is not None else []:
        run_id, _, offset = part.rpartition(":")
        if run_id not in at or not offset.isdigit():
            raise invalid(
                f"{after!r} is not a cursor read_sfx_activity gave for this workspace. Read again without `after`."
            )
        offsets[run_id] = int(offset)
    unread = max((at[run_id] for run_id in offsets), default=-1) + 1
    events: list[RunEvent] = []
    cursor: list[str] = []
    for index, run in enumerate(runs):
        if index < unread and run.id not in offsets:
            continue
        read, offset = store.read_events(store.run_folder(folder, run.id) / store.EVENTS, offsets.get(run.id, 0))
        events.extend(read)
        if run.status == "running" or run is runs[-1]:
            cursor.append(f"{run.id}:{offset}")
    return events, CURSOR_SEPARATOR.join(cursor) or None


def _with_files_there(call: SfxCall, there: set[str]) -> SfxCall:
    """The call, with each take's files that are still in the workspace's audio, under the name its sound has now."""
    takes = []
    for take in call.takes:
        files = [file for file in take.files if file.casefold() in there]
        # One whose files were deleted outside the tool still names them.
        deleted = take.deleted or (not files and bool(take.files))
        takes.append(take.model_copy(update={"files": files, "deleted": deleted}))
    files = [file for take in takes for file in take.files]
    label = (
        call.label
        if call.label is None
        else sound_name(call.label, files, ".wav" if call.audio_provider == "chatgpt" else ".mp3")
    )
    return call.model_copy(update={"takes": takes, "label": label})
