"""Make one sound effect in ElevenLabs from a finished prompt, and save it. No model runs: code calls ElevenLabs's MCP
server through the agent provider's sign-in, from the sound's node on the workspace's flow to the files saved."""

import asyncio
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
import os
from pathlib import Path
import time
from typing import Any
import uuid

from pydantic import Field

from audio_production.capabilities.produce_sfx import calls, canvas, flows, saving
from audio_production.capabilities.produce_sfx.canvas import Sound
from audio_production.capabilities.produce_sfx.naming import SUFFIX, sound_name, takes_of
from audio_production.capabilities.produce_sfx.store import Located, located
from audio_production.intelligence.interface import McpCall, mcp_connection, resolve_agent_provider
from audio_production.schemas import (
    AUDIO_SUFFIXES,
    SFX_MODELS,
    AgentProvider,
    AudioProductionError,
    RunRecord,
    SfxCall,
    SfxCreated,
    SfxCredits,
    SfxModel,
    SfxParameters,
    SfxRecord,
    SfxTake,
)
from audio_production.shared.audio.moves import name_now
from audio_production.shared.audio.store import found, make_data_directory
from audio_production.shared.elevenlabs import ELEVENLABS
from audio_production.shared.files import held
from audio_production.shared.runs import store
from audio_production.shared.runs.requests import invalid, validated

# Names the run an agent works for to the commands it runs, so a call is kept as that run's.
RUN_VARIABLE = "AUDIO_PRODUCTION_SFX_RUN"
MAX_PROMPT_CHARACTERS = 450
# Held from reading the flow until the node runs, so sounds made at once share a flow and never a place on it. Each
# holds it a second or so.
CANVAS = "canvas"
CANVAS_SECONDS = 60
# Held from picking a take's name until its file is there, so takes saved at once never get the same number.
SAVING = "saving"
SAVING_SECONDS = 60
# How long the takes are waited for, which is less than an agent's shell waits for a command. They take a few seconds.
WAIT_SECONDS = 90
# How long to leave between asking how the takes are doing when ElevenLabs does not say.
POLL_SECONDS = 4
# Told of a sound as it is asked for: its name, its prompt, how many takes, and the files it was saved as before.
Begun = Callable[[str, str | None, int, list[str]], None]


class CreateSfxRequest(SfxParameters):
    """Everything `create_elevenlabs_sfx` was asked, but for who carries it out."""

    name: str
    prompt: str | None = Field(default=None, max_length=MAX_PROMPT_CHARACTERS)
    sfx_model: SfxModel | None = None
    takes: int | None = Field(default=None, ge=1, le=4)
    replace: bool = False
    new_flow: bool = False
    defaults: bool = False


async def create_elevenlabs_sfx(
    name: str,
    prompt: str | None = None,
    duration_seconds: float | None = None,
    loop: bool | None = None,
    prompt_influence: float | None = None,
    takes: int | None = None,
    sfx_model: SfxModel | None = None,
    replace: bool = False,
    new_flow: bool = False,
    defaults: bool = False,
    workspace: Path | None = None,
    agent_provider: AgentProvider | None = None,
    begun: Begun | None = None,
) -> SfxCreated:
    """Make the sound `name` on its node of the workspace's flow, and save its takes into the workspace's audio."""
    # Read before anything is awaited, as the environment is the whole process's.
    run_id = os.environ.get(RUN_VARIABLE)
    request = validated(
        CreateSfxRequest,
        name=name,
        prompt=(prompt or "").strip() or None,
        duration_seconds=duration_seconds,
        loop=loop,
        prompt_influence=prompt_influence,
        takes=takes,
        sfx_model=sfx_model,
        replace=replace,
        new_flow=new_flow,
        defaults=defaults,
    )
    if request.replace and request.takes is not None and request.takes > 1:
        raise invalid("replace (--replace) saves over one file, so it goes with 1 take.")
    place = located(workspace)
    request.name = _label(request.name, place)
    run = next((each for each in store.load_runs(place.folder) if each.id == run_id), None)
    provider = resolve_agent_provider(agent_provider or (run.agent_provider if run is not None else None))
    # What the person picked for the run's sounds goes for each one the agent does not say otherwise for.
    picked = run.request if run is not None else {}
    count = request.takes or (None if request.replace else picked.get("takes")) or 1
    call = _unfinished(place.folder, request, run) or _new_call(request, run)
    make_data_directory(place.data)
    # Kept before ElevenLabs is reached, which can take a while, so whoever follows the workspace sees it from the start.
    call = calls.begun(place.folder, call, request.model_dump(mode="json"), name)
    try:
        if begun is not None:
            sound, prompt_before, files = _before(place, request.name)
            begun(sound, request.prompt or call.prompt or prompt_before, len(call.takes) or count, files)
        async with mcp_connection(provider, ELEVENLABS) as elevenlabs:
            wait = 0.0
            if not call.takes:
                async with held(place.folder / CANVAS, CANVAS_SECONDS):
                    started, wait = await _started(elevenlabs, place, request, picked, count, call)
                    call = calls.started(place.folder, started, name)
            call = await _made(elevenlabs, place.folder, call, wait)
        return await _saved(place, request, call)
    except AudioProductionError as error:
        if not call.takes:
            calls.refused(place.folder, call.id, str(error))
        raise
    finally:
        calls.left(place.folder, call.id)


def _label(name: str, place: Located) -> str:
    """The sound's name on the flow: the path it is saved at, without its extension. Checked before anything is
    charged."""
    path = name.strip().replace("\\", "/")
    # A name that ends as another kind of audio does is refused, not made a stranger one.
    if not path.lower().endswith(AUDIO_SUFFIXES):
        path += SUFFIX
    return saving.audio_name(path, SUFFIX, place.root, place.data, replace=True)[: -len(SUFFIX)]


def _before(place: Located, name: str) -> tuple[str, str | None, list[str]]:
    """What the takes of the sound `name` go by, the prompt it was last made from, and the files it was saved as, as
    far as is known before its flow is read."""
    made = calls.load(place.folder).calls
    names = _names({call.node_id: call.label or "" for call in made if call.node_id is not None}, place.folder)
    node_id = _node(names, name, place.folder)
    if node_id is None:
        return name, None, []
    its = [call for call in made if call.node_id == node_id]
    files = [file for call in its for take in call.takes for file in take.files]
    return _goes_by(names[node_id], name), its[-1].prompt, files


def _new_call(request: CreateSfxRequest, run: RunRecord | None) -> SfxCall:
    """The call for the request as far as it is known before ElevenLabs is reached."""
    return SfxCall(
        id=uuid.uuid4().hex,
        run_id=run.id if run is not None else None,
        time=datetime.now(UTC),
        label=request.name,
        prompt=request.prompt,
        parameters=SfxParameters.model_validate(request.model_dump(include=set(SfxParameters.model_fields))),
        status="running",
    )


def _unfinished(folder: Path, request: CreateSfxRequest, run: RunRecord | None) -> SfxCall | None:
    """The call an earlier try at this same request began and did not see through: one whose takes are paid for, or
    one of the same run that has none yet. One this process is at work on is left to it, and the request makes another
    sound."""
    ledger = calls.load(folder)
    asked = request.model_dump(mode="json")
    run_id = run.id if run is not None else None
    call = next(
        (
            call
            for call in ledger.calls
            if call.id in ledger.unsaved
            and ledger.unsaved[call.id].request == asked
            and ledger.unsaved[call.id].pid != os.getpid()
            and (call.takes or call.run_id == run_id)
        ),
        None,
    )
    if call is None:
        return None
    pid = ledger.unsaved[call.id].pid
    age = (datetime.now(UTC) - call.time).total_seconds()
    # A process waits only so long, so an older call's process id is another process's by now.
    if pid is not None and age < WAIT_SECONDS and store.alive(pid):
        raise AudioProductionError(
            f"Another process is making {request.name} with this same request. Wait for it: its takes are saved into "
            "the workspace's audio.",
            "already-running",
        )
    return call


async def _started(
    elevenlabs: McpCall, place: Located, request: CreateSfxRequest, picked: dict[str, Any], takes: int, call: SfxCall
) -> tuple[SfxCall, float]:
    """Run the sound's node, new or changed to what the request asks, and return the call with what it asked for and
    its takes, and how long to wait before asking about it."""
    credits = calls.counted(place.folder, await elevenlabs("account_get_usage", {}))
    on = await canvas.opened(elevenlabs, place, request.new_flow)
    names = _names(on.labels, place.folder)
    node_id = _node(names, request.name, place.folder)
    if node_id is None:
        label = request.name
        sound = _sound(request, picked, None, place)
        node_id, parameters = await canvas.add(elevenlabs, place.folder, on, label, sound)
        sound = sound._replace(parameters=parameters)
    else:
        label = _goes_by(names[node_id], request.name)
        now = await canvas.sound_of(elevenlabs, on, node_id)
        sound = _sound(request, picked, now, place)
        if sound != now or label != on.labels[node_id]:
            await canvas.change(elevenlabs, on, node_id, label, sound)
            if request.defaults:
                # With ElevenLabs's own for each parameter left out, as the sound is made with.
                sound = await canvas.sound_of(elevenlabs, on, node_id)
    running: dict[str, Any] = {"flow_id": on.flow.id, "node_ids": [node_id], "generations_count": takes}
    estimated = await elevenlabs("creative_run_flow_nodes", {**running, "estimate_only": True})
    _require_credits(credits, estimated, sound)
    asked = datetime.now(UTC)
    result = await elevenlabs("creative_run_flow_nodes", running)
    made, problem = _takes(result)
    if not made:
        raise AudioProductionError(f"ElevenLabs did not start the sound: {problem}", "generation-failed")
    changes = {
        "time": asked,
        "flow_id": on.flow.id,
        "node_id": node_id,
        "node_url": flows.node_url(on.flow.id, node_id),
        "label": label,
        "prompt": sound.prompt,
        "model": sound.model,
        "parameters": sound.parameters,
        "takes": made,
        "error": problem,
    }
    return call.model_copy(update=changes), _poll_seconds(result)


def _names(labels: dict[str, str], folder: Path) -> dict[str, str]:
    """What each sound of the nodes labeled `labels` goes by, by its node's id: its label, or the name its file was
    given since, which leaves the label free for another sound. A node the person labeled anew in ElevenLabs goes by
    that."""
    names = dict(labels)
    made: dict[str, list[SfxCall]] = defaultdict(list)
    for call in calls.load(folder).calls:
        if call.node_id in names:
            made[call.node_id].append(call)
    for node_id, its in made.items():
        if names[node_id] == its[-1].label:
            files = [file for call in its for take in call.takes for file in take.files]
            names[node_id] = sound_name(names[node_id], files)
    return names


def _node(names: dict[str, str], name: str, folder: Path) -> str | None:
    """The node of the sound `name` on the flow: the one that goes by it, or the one a file of that name came from."""
    named = [node_id for node_id, each in names.items() if each.casefold() == name.casefold()]
    if named:
        return named[-1]
    record = saving.record(folder, f"{name}{SUFFIX}")
    return record.node_id if record is not None and record.node_id in names else None


def _goes_by(sound: str, name: str) -> str:
    """What the takes of the sound `sound` go by from now on, when it is asked for as `name`: that, when it is a file of
    the sound's that was renamed on its own."""
    return sound if takes_of(sound).fullmatch(f"{name}{SUFFIX}") else name


def _sound(request: CreateSfxRequest, picked: dict[str, Any], now: Sound | None, place: Located) -> Sound:
    """What the sound is made from: what the request says, then what the person picked, then what its node has now."""
    prompt = request.prompt or (now.prompt if now is not None else None)
    if not prompt:
        renamed = name_now(place.data, f"{request.name}{SUFFIX}", found(place.root, place.data).names)
        raise invalid(
            f"There is no sound named {request.name} on the workspace's flow yet, so it needs a prompt. Pass prompt "
            "(--prompt), or the name of a sound that was made."
            + (f" The one that had this name is now {renamed}." if renamed else "")
        )
    has = now.parameters if now is not None and not request.defaults else SfxParameters()
    parameters = {
        field: next(
            (value for value in (getattr(request, field), picked.get(field), getattr(has, field)) if value is not None),
            None,
        )
        for field in SfxParameters.model_fields
    }
    model = request.sfx_model or picked.get("sfx_model") or (now.model if now is not None else SFX_MODELS[0])
    return Sound(prompt=prompt, model=model, parameters=SfxParameters.model_validate(parameters))


def _require_credits(credits: SfxCredits | None, estimated: dict[str, Any], sound: Sound) -> None:
    estimate = estimated.get("estimate")
    cost = calls.number(estimate.get("credits")) if isinstance(estimate, dict) else None
    if credits is None or cost is None or cost <= credits.limit - credits.used:
        return
    resets = f" They reset on {credits.resets:%Y-%m-%d}." if credits.resets is not None else ""
    # ElevenLabs reckons with the longest sound there is when none is asked for.
    shorter = (
        " Without a duration it can cost as much as the longest sound, so pass duration_seconds (--duration-seconds)."
        if sound.parameters.duration_seconds is None
        else ""
    )
    raise AudioProductionError(
        f"The sound can cost {cost:g} credits, and the ElevenLabs account has {credits.limit - credits.used} left, so "
        f"nothing was made.{resets}{shorter}",
        "not-enough-credits",
    )


def _takes(result: dict[str, Any]) -> tuple[list[SfxTake], str | None]:
    """A take for each sound `creative_run_flow_nodes` started, and why any others did not start."""
    takes: list[SfxTake] = []
    problem: str | None = None
    for entry in calls.dicts(result.get("results")):
        session_id, costs = entry.get("session_id"), entry.get("credit_costs")
        if entry.get("success") is False or not isinstance(session_id, str) or not isinstance(costs, dict):
            problem = str(entry.get("error") or entry.get("message") or "it gave no reason.")
            continue
        takes += [
            SfxTake(
                generation_id=str(generation_id), session_id=session_id, status="running", credits=calls.number(cost)
            )
            for generation_id, cost in costs.items()
        ]
    return takes, problem if takes or problem else "it gave no reason."


async def _made(elevenlabs: McpCall, folder: Path, call: SfxCall, wait: float) -> SfxCall:
    """Wait for the call's takes to end, and return the call with how each did."""
    sessions = list(dict.fromkeys(take.session_id for take in call.takes))
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        await asyncio.sleep(wait)
        result = await elevenlabs("creative_get_flow_run_status", {"flow_id": call.flow_id, "session_ids": sessions})
        call = calls.checked(folder, call.id, result)
        if all(take.status in ("completed", "failed") for take in call.takes):
            return call
        if time.monotonic() > deadline:
            raise AudioProductionError(
                f"ElevenLabs has not finished {call.label} within {WAIT_SECONDS} seconds. Make the same request again: "
                "it goes on waiting for these takes, and is not charged again.",
                "generation-unfinished",
            )
        wait = _poll_seconds(result)


def _poll_seconds(result: dict[str, Any]) -> float:
    seconds = calls.number(result.get("poll_after_seconds"))
    return POLL_SECONDS if seconds is None else seconds


async def _saved(place: Located, request: CreateSfxRequest, call: SfxCall) -> SfxCreated:
    """Save the call's takes that are not saved yet."""
    if all(take.status == "failed" for take in call.takes):
        calls.settled(place.folder, call.id)
        raise AudioProductionError(
            f"ElevenLabs could not make {call.label}. Its node says why: {call.node_url}", "generation-failed"
        )
    records: list[SfxRecord] = []
    for take in call.takes:
        if take.status != "completed" or take.files:
            continue
        async with held(place.folder / SAVING, SAVING_SECONDS):
            records.append(
                await asyncio.to_thread(
                    saving.save_sfx,
                    name=_file_name(place, request, call),
                    take=take.generation_id,
                    replace=request.replace,
                    workspace=place.workspace,
                )
            )
    return SfxCreated(
        call=calls.settled(place.folder, call.id), saved=records, credits=calls.load(place.folder).credits
    )


def _file_name(place: Located, request: CreateSfxRequest, call: SfxCall) -> str:
    """The name the sound's next take is saved under: the sound's own for its only take, else that and the number
    after the last one there is."""
    label = request.name if request.replace else call.label or request.name
    matches = [takes_of(label).fullmatch(name) for name in found(place.root, place.data).names]
    numbers = [int(match[1] or 1) for match in matches if match is not None]
    if request.replace or (not numbers and len(call.takes) == 1):
        return f"{label}{SUFFIX}"
    return f"{label}-{max(numbers, default=0) + 1}{SUFFIX}"
