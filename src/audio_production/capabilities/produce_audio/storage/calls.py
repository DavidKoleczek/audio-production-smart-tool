"""The provider calls that made a workspace's sounds, kept in calls.json: each run of a node, its takes, what
they cost, where the nodes are on their flows, and the account's credits."""

from collections.abc import Callable
from datetime import UTC, datetime
import hashlib
import os
from pathlib import Path
import re
from typing import Any, NamedTuple

from pydantic import BaseModel, Field

from audio_production.schemas import AudioCall, AudioCredits, AudioProvider, AudioStatus, AudioTake
from audio_production.shared.audio.names import moved_path, within
from audio_production.shared.files import locked, read_atomically, write_atomically
from audio_production.shared.runs import store

CALLS = "calls.json"
# The tool's own commands that make the calls, which an agent runs in its shell: one for the sound effects of each audio
# provider, and one for speech.
COMMANDS: dict[AudioProvider, str] = {"elevenlabs": "create-elevenlabs-sfx", "chatgpt": "create-chatgpt-sfx"}
SPEECH_COMMAND = "create-elevenlabs-speech"
# Names the run an agent works for to the commands it runs, so a call is kept as that run's.
RUN_VARIABLE = "AUDIO_PRODUCTION_SFX_RUN"
# What ElevenLabs calls a take that ended without a sound.
FAILED_STATUSES = ("failed", "error", "errored", "cancelled", "canceled")
NOT_ASKED = "The agent's run ended before the provider was asked for the sound."


class Position(BaseModel):
    """Where a node was put on its flow, which ElevenLabs says only as the node is added."""

    flow_id: str
    x: float
    y: float


class Unsaved(BaseModel):
    """A call whose takes are not all saved: what it was asked with, and the process at work on it, None for one that
    let go of it."""

    pid: int | None
    began: datetime | None = Field(default=None, description="When that process began on it")
    request: dict[str, Any]
    tasks: dict[str, str] = Field(default_factory=dict, description="Private Sound task IDs by local take ID")


class Content(BaseModel):
    """What a file holds, which it is known by wherever it goes."""

    size_bytes: int
    sha256: str


class Ledger(BaseModel):
    """calls.json. It changes as sounds are made."""

    calls: list[AudioCall] = Field(default_factory=list)
    unsaved: dict[str, Unsaved] = Field(default_factory=dict, description="By the call's id")
    positions: dict[str, Position] = Field(default_factory=dict, description="By the node's id")
    links: dict[str, str] = Field(
        default_factory=dict,
        description="Where ElevenLabs last said each take downloads from, by its generation id. A link is signed, "
        "and stops working after a day or two",
    )
    contents: dict[str, Content] = Field(
        default_factory=dict,
        description="What each take's file held as it was saved, by the take's generation id, which finds one that was "
        "renamed or put back outside the tool",
    )
    credits: AudioCredits | None = None


class Made(NamedTuple):
    """The call and the take a sound came from."""

    call: AudioCall
    take: AudioTake


def content_of(path: Path) -> Content:
    with path.open("rb") as file:
        return Content(size_bytes=path.stat().st_size, sha256=hashlib.file_digest(file, "sha256").hexdigest())


def load(folder: Path) -> Ledger:
    try:
        return Ledger.model_validate_json(read_atomically(folder / CALLS))
    except (OSError, ValueError):
        return Ledger()


def load_call(folder: Path, call_id: str) -> AudioCall:
    return _call(load(folder), call_id)


def placed(folder: Path, node_id: str, position: Position) -> None:
    def change(ledger: Ledger) -> None:
        ledger.positions[node_id] = position

    _change(folder, change)


def begun(folder: Path, call: AudioCall, request: dict[str, Any], name: str) -> AudioCall:
    """Keep a call as this process begins on it, for the sound the command names `name`, and return it. The same
    request finds it again, whatever stops this process: one with takes goes on, and one without is asked for anew."""
    commands = _commands(folder, call.run_id)

    def change(ledger: Ledger) -> AudioCall:
        kept = next((each for each in ledger.calls if each.id == call.id), None)
        if kept is None:
            ledger.calls.append(kept := call)
        if not kept.takes:
            kept.time, kept.status, kept.error = datetime.now(UTC), "running", None
        unsaved = ledger.unsaved.setdefault(kept.id, Unsaved(pid=None, request=request))
        unsaved.pid, unsaved.began = os.getpid(), datetime.now(UTC)
        _link(ledger, kept, commands, name)
        return kept

    return _change(folder, change)


def started(folder: Path, call: AudioCall, name: str) -> AudioCall:
    """Keep what a call asked ElevenLabs for and the takes that started, and return it."""
    commands = _commands(folder, call.run_id)

    def change(ledger: Ledger) -> AudioCall:
        at = next(index for index, each in enumerate(ledger.calls) if each.id == call.id)
        ledger.calls[at] = call
        # The agent's events may not have had the command yet as the call began.
        if call.tool_call_id is None:
            _link(ledger, call, commands, name)
        return call

    return _change(folder, change)


def submitted(folder: Path, call_id: str, generation: str, task: str) -> None:
    def change(ledger: Ledger) -> None:
        ledger.unsaved[call_id].tasks[generation] = task

    _change(folder, change)


def forgotten(folder: Path, call_id: str, generation: str) -> None:
    """Drop the task of a take that Sound does not know, so the same request makes the take anew."""

    def change(ledger: Ledger) -> None:
        ledger.unsaved[call_id].tasks.pop(generation, None)

    _change(folder, change)


def update_take(folder: Path, call_id: str, take: AudioTake, error: str | None = None) -> AudioCall:
    """Update one take without replacing files that were moved while another take was being made."""

    def change(ledger: Ledger) -> AudioCall:
        call = _call(ledger, call_id)
        current = next((each for each in call.takes if each.generation_id == take.generation_id), None)
        if current is None:
            call.takes.append(take)
        else:
            current.status, current.duration_seconds = take.status, take.duration_seconds
            current.credits = take.credits
        call.error = error
        call.status = status(call)
        call.finished = datetime.now(UTC) if call.status in ("completed", "failed") else None
        return call

    return _change(folder, change)


def left(folder: Path, call_id: str) -> None:
    """Note that this process no longer works on the call, so the same request goes on with what it has not saved."""

    def change(ledger: Ledger) -> None:
        if call_id in ledger.unsaved:
            ledger.unsaved[call_id].pid = None

    _change(folder, change)


def refused(folder: Path, call_id: str, why: str) -> AudioCall:
    """Note why a call ended before its first take, or its next one, was started, and return it."""

    def change(ledger: Ledger) -> AudioCall:
        call = _call(ledger, call_id)
        call.error = why
        call.status = status(call)
        return call

    return _change(folder, change)


def checked(folder: Path, call_id: str, result: dict[str, Any]) -> AudioCall:
    """Keep how the call's takes are doing, as `creative_get_flow_run_status` answered, and return the call."""
    generations = {str(each.get("id")): each for each in dicts(result.get("generations"))}

    def change(ledger: Ledger) -> AudioCall:
        for link in dicts(result.get("generation_links")):
            if isinstance(link.get("download_url"), str):
                ledger.links[str(link.get("generation_id"))] = link["download_url"]
        call = _call(ledger, call_id)
        for take in call.takes:
            generation = generations.get(take.generation_id)
            if generation is None:
                continue
            take.status = _take_status(str(generation.get("status") or ""))
            take.duration_seconds = number(generation.get("duration_secs")) or take.duration_seconds
            if take.credits is None:
                price = generation.get("price")
                take.credits = number(price.get("credits")) if isinstance(price, dict) else None
        call.status = status(call)
        if call.finished is None and all(take.status in ("completed", "failed") for take in call.takes):
            call.finished = datetime.now(UTC)
        return call

    return _change(folder, change)


def saved(folder: Path, generation_id: str | None, name: str, content: Content) -> Made | None:
    """Note that the audio file `name` now holds the take `generation_id`, and return what made that take, or None
    when no call kept is known to have."""
    made: list[Made] = []

    def change(ledger: Ledger) -> None:
        for call in ledger.calls:
            for take in call.takes:
                take.files = [file for file in take.files if file.casefold() != name.casefold()]
                if take.generation_id == generation_id:
                    take.files.append(name)
                    take.deleted = False
                    made.append(Made(call, take))
        if generation_id is not None:
            ledger.contents[generation_id] = content

    _change(folder, change)
    return made[0] if made else None


def moved(folder: Path, name: str, new_name: str) -> None:
    """Note that what was at `name`, a file or a folder of them, is at `new_name`. A take that had a file there before,
    which is no longer there, has it no more."""
    renamed_in_place = name.casefold() == new_name.casefold()

    def change(ledger: Ledger) -> None:
        for take in _takes(ledger):
            kept = [each for each in take.files if within(each, name) or not within(each, new_name) or renamed_in_place]
            take.deleted = take.deleted or (bool(take.files) and not kept)
            take.files = [moved_path(each, name, new_name) for each in kept]

    _change(folder, change)


def copied(folder: Path, name: str, new_name: str) -> None:
    """Note that the audio file `new_name` is a copy of `name`."""

    def change(ledger: Ledger) -> None:
        for take in _takes(ledger):
            if any(each.casefold() == name.casefold() for each in take.files):
                take.files.append(new_name)

    _change(folder, change)


def unlinked(folder: Path, name: str) -> None:
    """Note that the takes saved as `name`, or in the folder it is, have those files no more, so one that has no other
    is deleted."""

    def change(ledger: Ledger) -> None:
        for take in _takes(ledger):
            left = [each for each in take.files if not within(each, name)]
            if len(left) < len(take.files):
                take.files, take.deleted = left, not left

    _change(folder, change)


def read_contents(folder: Path, contents: dict[str, Content]) -> None:
    """Keep what the files of takes hold, by the takes' generation ids."""

    def change(ledger: Ledger) -> None:
        ledger.contents.update(contents)

    _change(folder, change)


def settled(folder: Path, call_id: str) -> AudioCall:
    """Note that nothing of the call is left to save, and return it."""

    def change(ledger: Ledger) -> AudioCall:
        ledger.unsaved.pop(call_id, None)
        return _call(ledger, call_id)

    return _change(folder, change)


def counted(folder: Path, result: dict[str, Any]) -> AudioCredits | None:
    """Keep the account's credits, which ElevenLabs counts as characters, as `account_get_usage` answered."""
    used, limit, resets = (
        result.get(key) for key in ("character_count", "character_limit", "next_character_count_reset_unix")
    )
    if not isinstance(used, int) or not isinstance(limit, int):
        return None
    credits = AudioCredits(
        used=used,
        limit=limit,
        resets=datetime.fromtimestamp(resets, UTC) if isinstance(resets, int) else None,
        read=datetime.now(UTC),
    )

    def change(ledger: Ledger) -> None:
        ledger.credits = credits

    _change(folder, change)
    return credits


def ended(folder: Path, run_id: str) -> None:
    """Mark what nothing waits for any more, once the run has ended."""

    def change(ledger: Ledger) -> None:
        for call in ledger.calls:
            if call.run_id != run_id:
                continue
            for take in call.takes:
                if take.status == "running":
                    take.status = "unknown"
            if not call.takes and call.error is None:
                call.error = NOT_ASKED
            call.status = status(call)

    _change(folder, change)


def status(call: AudioCall) -> AudioStatus:
    """How the call stands, from its takes."""
    if not call.takes:
        return "running" if call.error is None else "failed"
    statuses = {take.status for take in call.takes}
    for each in ("failed", "running", "unknown"):
        if each in statuses:
            return each
    return "completed"


def dicts(value: object) -> list[dict[str, Any]]:
    return [each for each in value if isinstance(each, dict)] if isinstance(value, list) else []


def number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _change[Answer](folder: Path, change: Callable[[Ledger], Answer]) -> Answer:
    """Keep what `change` makes of the ledger, and return what it returns. Several processes change it at once."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / CALLS
    with locked(path):
        ledger = load(folder)
        answer = change(ledger)
        write_atomically(path, ledger.model_dump_json(indent=2))
    return answer


def _commands(folder: Path, run_id: str | None) -> dict[str, str]:
    """The commands of the run's agent that make sounds and have not ended, by the ids of its tool calls, in the order
    it called them."""
    if run_id is None:
        return {}
    events, _ = store.read_events(store.run_folder(folder, run_id) / store.EVENTS)
    commands: dict[str, str] = {}
    for event in events:
        if event.kind != "agent":
            continue
        data = event.data["data"]
        if event.data["kind"] == "tool_call":
            arguments = data.get("arguments")
            command = arguments.get("command") if isinstance(arguments, dict) else None
            if isinstance(command, str) and any(name in command for name in (*COMMANDS.values(), SPEECH_COMMAND)):
                commands[str(data.get("tool_call_id"))] = command
        elif event.data["kind"] == "tool_result":
            commands.pop(str(data.get("tool_call_id")), None)
    return commands


def _link(ledger: Ledger, call: AudioCall, commands: dict[str, str], name: str) -> None:
    """Note which of the agent's `commands` this process runs for, the one that names the sound `name`.

    Several can be going at once. One can make several sounds, or name them some other way, as with a variable of the
    shell's, so it is the first that has no call yet among those that fit best.
    """
    naming = re.compile(rf"--name[=\s]+[\"']?{re.escape(name)}(?![\w./\\-])")
    fitting = [each for each, command in commands.items() if naming.search(command)] or list(commands)
    if not fitting:
        return
    linked = {each for other in ledger.calls for each in (other.tool_call_id, *other.resumed_by)}
    tool_call_id = next((each for each in fitting if each not in linked), fitting[-1])
    if call.tool_call_id is None:
        call.tool_call_id = tool_call_id
    elif tool_call_id not in (call.tool_call_id, *call.resumed_by):
        call.resumed_by.append(tool_call_id)


def _takes(ledger: Ledger) -> list[AudioTake]:
    return [take for call in ledger.calls for take in call.takes]


def _call(ledger: Ledger, call_id: str) -> AudioCall:
    return next(call for call in ledger.calls if call.id == call_id)


def _take_status(status: str) -> AudioStatus:
    if status == "completed":
        return "completed"
    return "failed" if status.lower() in FAILED_STATUSES else "running"
