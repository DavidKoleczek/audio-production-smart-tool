"""Make sound effects and speech with an agent that calls the audio providers through the tool: a run from its request
to its end.

Any number of agents work in a workspace at once, each in a chat of its own, which takes one request at a time. Their
runs are kept in the workspace's data directory.
`agent_setup/` holds what the agent is given and told. This module is also the process a detached run runs in; see
shared/runs/detach.py.
"""

import asyncio
from datetime import UTC, datetime
import os
from pathlib import Path
import shutil
import sys
from typing import NamedTuple

from pydantic import Field

from audio_production.capabilities.produce_audio import activity, chats
from audio_production.capabilities.produce_audio.agent_setup import listening, prompting
from audio_production.capabilities.produce_audio.agent_setup.agent_request import agent_request
from audio_production.capabilities.produce_audio.providers import elevenlabs_flows, elevenlabs_voices
from audio_production.capabilities.produce_audio.storage import calls, transcripts
from audio_production.capabilities.produce_audio.storage.files import Located, located
from audio_production.intelligence.interface import AgentRun, Intelligence, resolve_agent_provider, select_intelligence
from audio_production.intelligence.schemas import Steering
from audio_production.schemas import (
    SFX_MODELS,
    AgentProvider,
    AppTabs,
    AudioProductionError,
    AudioProvider,
    ReasoningEffort,
    RequestKind,
    RunRecord,
    SfxModel,
    SfxParameters,
    SpeechBackground,
    SpeechFilter,
    SpeechFormat,
    SpeechParameters,
    SpeechRoom,
    Voice,
)
from audio_production.shared.audio import moves
from audio_production.shared.audio.store import found, make_data_directory
from audio_production.shared.runs import agent_events, sessions, steering, store
from audio_production.shared.runs import detach as detaching
from audio_production.shared.runs import references as run_references
from audio_production.shared.runs import runs as agent_runs
from audio_production.shared.runs.requests import invalid, validated
from audio_production.shared.runs.runs import InProcessRun, Run, RunOutput

# What starts a detached run, given its request on stdin.
BACKGROUND_COMMAND = [sys.executable, "-m", "audio_production.capabilities.produce_audio.produce"]
# What is asked of the agent when the person gives a transcript and says no more.
SPEAK = "Speak the transcript."
# The run's own timeout stops the agent. The agent's is a backstop, so it never ends the run first.
AGENT_GRACE_SECONDS = 60
BUSY = (
    "The agent of this chat is at work on run {run}, and a chat takes one request at a time. Send it a message with "
    "steer_audio, stop it with cancel_audio, or start another agent in a chat of its own with resume_session=False and no "
    "chat (--resume-session false)."
)


class ProduceAudioRequest(SfxParameters, SpeechParameters):
    """Everything `produce_audio` was asked, which a detached run's process starts from."""

    prompt: str
    kind: RequestKind | None = None
    transcript: str | None = None
    workspace: Path | None = None
    references: list[Path] = Field(default_factory=list)
    voice: str | None = None
    draft: bool = False
    audio_provider: AudioProvider | None = None
    sfx_model: SfxModel | None = None
    takes: int | None = Field(default=None, ge=1, le=4)
    new_flow: bool = False
    chat: str | None = None
    resume_session: bool | str = True
    agent_provider: AgentProvider | None = None
    model: str | None = None
    reasoning_effort: ReasoningEffort | None = None
    timeout_seconds: float | None = None
    origin: str | None = None
    tabs: AppTabs | None = None


async def produce_audio(
    prompt: str = "",
    workspace: Path | None = None,
    references: list[Path] | None = None,
    sfx_model: SfxModel | None = None,
    duration_seconds: float | None = None,
    loop: bool | None = None,
    prompt_influence: float | None = None,
    takes: int | None = None,
    new_flow: bool = False,
    chat: str | None = None,
    resume_session: bool | str = True,
    agent_provider: AgentProvider | None = None,
    model: str | None = None,
    reasoning_effort: ReasoningEffort | None = None,
    timeout_seconds: float | None = None,
    origin: str | None = None,
    detach: bool = False,
    intelligence: Intelligence | None = None,
    tabs: AppTabs | None = None,
    audio_provider: AudioProvider | None = None,
    kind: RequestKind | None = None,
    transcript: str | None = None,
    voice: str | None = None,
    stability: float | None = None,
    similarity: float | None = None,
    clone_strength: float | None = None,
    language: str | None = None,
    output_format: SpeechFormat | None = None,
    filter: SpeechFilter | None = None,
    room: SpeechRoom | None = None,
    echo: float | None = None,
    background: SpeechBackground | None = None,
    distance: float | None = None,
    position: float | None = None,
    draft: bool = False,
) -> Run:
    """Start an agent in the workspace on a request for sound effects, speech, or both, and return its run once it is
    kept. The agent picks the tab each sound goes in from `tabs`, those open in the app."""
    if transcript is not None and not transcript.strip():
        raise invalid("The transcript is empty. Give the words to speak, or leave it out.")
    request = validated(
        ProduceAudioRequest,
        prompt=SPEAK if transcript is not None and not prompt.strip() else prompt,
        kind=kind,
        transcript=transcript.strip() if transcript is not None else None,
        voice=voice,
        stability=stability,
        similarity=similarity,
        clone_strength=clone_strength,
        language=language,
        output_format=output_format,
        filter=filter,
        room=room,
        echo=echo,
        background=background,
        distance=distance,
        position=position,
        draft=draft,
        workspace=workspace,
        references=references or [],
        audio_provider=audio_provider,
        sfx_model=sfx_model,
        duration_seconds=duration_seconds,
        loop=loop,
        prompt_influence=prompt_influence,
        takes=takes,
        new_flow=new_flow,
        chat=chat,
        resume_session=resume_session,
        agent_provider=agent_provider,
        model=model,
        reasoning_effort=reasoning_effort,
        timeout_seconds=timeout_seconds,
        origin=origin,
        tabs=tabs,
    )
    return await begin(request, detach, intelligence)


async def begin(request: ProduceAudioRequest, detach: bool, intelligence: Intelligence | None) -> Run:
    """Start the run here, or in a process of its own when `detach`."""
    if not detach:
        return await start(request, intelligence)
    if intelligence is not None:
        raise invalid(
            "An intelligence passed in cannot be used by a detached run, which runs in a process of its own. Leave out "
            "detach or the intelligence."
        )
    _require_arguments(request)
    # Made absolute here, so the run's process, and the agent in it, work in the same workspace, with the same files,
    # whatever directory it starts in.
    place = located(request.workspace)
    absolute = {"workspace": place.workspace, "references": run_references.resolved(request.references)}
    return await detaching.detach(BACKGROUND_COMMAND, request.model_copy(update=absolute), place.workspace)


class Context(NamedTuple):
    """What the agent's work goes on with once its run is kept."""

    request: ProduceAudioRequest
    audio_provider: AudioProvider
    place: Located
    run: RunRecord
    intelligence: Intelligence
    model: str
    reasoning_effort: ReasoningEffort
    resumed: RunRecord | None
    earlier: list[RunRecord]  # the chat's runs so far, for a new session in it; none for one that remembers them
    hears: bool


async def start(request: ProduceAudioRequest, intelligence: Intelligence | None = None) -> InProcessRun:
    """Check the request, keep the run unless its chat has one going, and start the work that runs the agent."""
    _require_arguments(request)
    place = located(request.workspace)
    voice = await _picked_voice(request)
    make_data_directory(place.data)
    run_id = store.new_run_id()
    run_folder = store.run_folder(place.folder, run_id)
    # Copied before the runs are held, since a long file takes a while.
    try:
        given = await asyncio.to_thread(run_references.given, request.references, run_folder, place.workspace)
        if request.transcript is not None:
            transcripts.keep(run_folder, request.transcript)
        with store.beginning(place.folder) as runs:
            context = _context(request, place, runs, intelligence, run_id, given, voice)
            runs.append(context.run)
    except BaseException:
        shutil.rmtree(run_folder, ignore_errors=True)
        raise
    if request.new_flow:
        elevenlabs_flows.leave(place.folder)
    return InProcessRun(
        place.folder,
        place.workspace,
        context.run,
        lambda output: _work(context, output),
        request.timeout_seconds,
        f"Making audio with {context.model}, as run {context.run.id}.",
    )


async def _picked_voice(request: ProduceAudioRequest) -> Voice | None:
    """The voice the person picked for the request, looked up before the agent starts, so its commands need not."""
    if request.voice is None:
        return None
    voice = await asyncio.to_thread(elevenlabs_voices.named, request.voice)
    if request.clone_strength is not None and not voice.takes_clone_strength:
        raise invalid(
            f"{voice.name} takes no clone strength, which is for a professional voice clone trained for Eleven v4. Leave "
            "out clone_strength (--clone-strength)."
        )
    return voice


def _context(
    request: ProduceAudioRequest,
    place: Located,
    runs: list[RunRecord],
    intelligence: Intelligence | None,
    run_id: str,
    given: list[str],
    voice: Voice | None,
) -> Context:
    """The run the request starts, as `run_id`, with the references it was `given` and the runs there are, and what its
    agent's work goes on with."""
    named = chats.chat_of(place, runs, request.chat) if request.chat is not None else None
    chat, resumed = sessions.continued(runs, named, request.resume_session, request.agent_provider)
    so_far = [run for run in runs if run.chat == chat]
    if at_work := store.going(so_far):
        raise AudioProductionError(BUSY.format(run=at_work[0].id), "already-running")
    provider = resumed.agent_provider if resumed is not None else request.agent_provider
    if intelligence is None:
        provider = resolve_agent_provider(provider)
    intelligence, model, effort = select_intelligence(intelligence, provider, request.model, request.reasoning_effort)
    previous = resumed or (so_far[-1] if so_far else None)
    audio_provider: AudioProvider = request.audio_provider or (
        previous.request.get("audio_provider", "elevenlabs") if previous else "elevenlabs"
    )
    if request.audio_provider is None:
        _require_settings(request, audio_provider)
    elevenlabs = audio_provider == "elevenlabs"
    flow = elevenlabs_flows.current(place.folder) if elevenlabs and not request.new_flow else None
    run = RunRecord(
        id=run_id,
        prompt=request.prompt,
        request={
            "kind": request.kind,
            "transcript": request.transcript is not None,
            "draft": request.draft,
            "references": given,
            "model": model,
            "reasoning_effort": effort,
            "agent_provider": provider,
            "audio_provider": audio_provider,
            "sfx_model": (request.sfx_model or SFX_MODELS[0]) if elevenlabs else None,
            "duration_seconds": request.duration_seconds,
            "loop": request.loop,
            "prompt_influence": request.prompt_influence,
            "takes": request.takes,
            "voice": voice.name if voice is not None else None,
            "voice_id": voice.id if voice is not None else None,
            **request.model_dump(include=set(SpeechParameters.model_fields)),
            "new_flow": request.new_flow,
            "flow": flow.id if flow is not None else None,
            "timeout_seconds": request.timeout_seconds,
            "resumed": resumed.session_id if resumed is not None else None,
        },
        origin=request.origin,
        agent_provider=provider,
        session_id=resumed.session_id if resumed is not None else None,
        chat=chat or run_id,
        pid=os.getpid(),
        started=datetime.now(UTC),
    )
    return Context(
        request=request,
        audio_provider=audio_provider,
        place=place,
        run=run,
        intelligence=intelligence,
        model=model,
        reasoning_effort=effort,
        resumed=resumed,
        earlier=so_far if resumed is None else [],
        hears=listening.hears(provider, model),
    )


async def _work(context: Context, output: RunOutput) -> str:
    """Run the agent on the request, and report what it does."""
    request, run, place = context.request, context.run, context.place
    prompt = await asyncio.to_thread(_prompt, context)
    agent = await context.intelligence.start(
        agent_request(
            prompt=prompt,
            model=context.model,
            reasoning_effort=context.reasoning_effort,
            place=place,
            run_id=run.id,
            audio_provider=context.audio_provider,
            hears=context.hears,
            timeout_seconds=(
                None if request.timeout_seconds is None else request.timeout_seconds + AGENT_GRACE_SECONDS
            ),
            resume=context.resumed.session_id if context.resumed is not None else None,
            draft=request.draft,
        )
    )
    run.session_id = agent.session_id or run.session_id
    # Kept before the agent's first event, so a request for the session meanwhile finds it at work.
    store.save_run(place.folder, run)
    delivering = asyncio.create_task(_deliver(agent, context, output))
    try:
        async for event in agent.events():
            if agent.session_id is not None:
                run.session_id = agent.session_id
            if event.kind == "terminal":
                continue
            output.event("agent", agent_events.shown(event), agent_events.kept(event))
            if event.kind == "usage":
                output.used(agent_events.added(run.usage, event.data))
    finally:
        delivering.cancel()
        await asyncio.wait([delivering])
        await agent.cancel()
        calls.ended(place.folder, run.id)
    ended = await agent.result()
    if ended.error is not None or ended.cancelled:
        stopped = ended.error or "it was stopped."
        raise AudioProductionError(
            f"The agent did not finish: {stopped} What it saved is kept, and the next request goes on in its session.",
            "agent-failed",
        )
    return ended.text


def _prompt(context: Context) -> str:
    request, place = context.request, context.place
    earlier = prompting.told(context.earlier)
    # What the agent knows of the audio is from its last turn, or from the first of those it is told of.
    knows = context.resumed or next(iter(earlier), None)
    audio = prompting.audio(
        found(place.root, place.data).names, moves.since(place.data, knows.started) if knows is not None else ()
    )
    parameters = SfxParameters(
        duration_seconds=request.duration_seconds, prompt_influence=request.prompt_influence, loop=request.loop
    )
    run_folder = store.run_folder(place.folder, context.run.id)
    given = run_references.files(run_folder, context.run.request["references"], place.workspace)
    references = prompting.references(given, context.hears, place.workspace)
    speech = SpeechParameters.model_validate(request.model_dump(include=set(SpeechParameters.model_fields)))
    picked = prompting.picks(parameters, request.takes, speech, context.run.request["voice"])
    tabs = prompting.tabs(request.tabs)
    kinds = _kinds(context.audio_provider)
    if context.resumed is None:
        left_out = len(context.earlier) - len(earlier)
        chat = prompting.chat(activity.of_runs(place, earlier), left_out, place.folder, place.workspace)
        return prompting.new(
            request=request.prompt,
            transcript=request.transcript,
            chat_block=chat,
            attached=references,
            audio_block=audio,
            tabs_block=tabs,
            kind=request.kind,
            picked=picked,
            kinds_block=kinds,
            hears=context.hears,
            workspace=place.workspace,
            draft=request.draft,
        )
    return prompting.resume(
        request=request.prompt,
        transcript=request.transcript,
        attached=references,
        audio_block=audio,
        tabs_block=tabs,
        kind=request.kind,
        picked=picked,
        kinds_block=kinds,
        hears=context.hears,
        draft=request.draft,
    )


def _kinds(provider: AudioProvider) -> str:
    """What the agent is told of the sounds it can make. A request for sound effects needs no voices, so when they
    cannot be read the agent goes without them, and knows why."""
    try:
        voices, problem = elevenlabs_voices.list_voices(), None
    except AudioProductionError as error:
        voices, problem = None, str(error)
    return prompting.kinds(provider, voices, problem)


async def _deliver(agent: AgentRun, context: Context, output: RunOutput) -> None:
    """Deliver each steering message left for the run, looking for them as often as for a cancel."""
    workspace = context.place.workspace
    run_folder = store.run_folder(context.place.folder, context.run.id)
    steering_mode: Steering = context.intelligence.steering
    while True:
        for message in steering.pending(run_folder):
            given = steering.delivered(message, run_folder)
            files = run_references.files(run_folder, given.references, workspace)
            error: str | None = None
            try:
                await agent.steer(prompting.steered(given.message, files, context.hears, workspace))
            except AudioProductionError as failure:
                error = str(failure)
            output.event(
                "steered",
                f"Steered: {given.message}" if error is None else f"The steering message was not delivered: {error}",
                {
                    "message": given.message,
                    "references": given.references,
                    "origin": given.origin,
                    "steering": steering_mode,
                    "error": error,
                },
            )
        await asyncio.sleep(agent_runs.POLL_SECONDS)


def _require_arguments(request: ProduceAudioRequest) -> None:
    """Raise for arguments the request cannot take, before anything is kept or started."""
    if not request.prompt.strip():
        raise invalid("The prompt is empty. Say what to make, or what to change, or give a transcript to speak.")
    if request.timeout_seconds is not None and request.timeout_seconds <= 0:
        raise invalid("timeout_seconds must be more than 0, or None for no limit.")
    if request.audio_provider is not None:
        _require_settings(request, request.audio_provider)


def _require_settings(request: ProduceAudioRequest, provider: AudioProvider) -> None:
    seconds = request.duration_seconds
    if provider == "chatgpt":
        if request.new_flow or request.prompt_influence is not None or request.sfx_model is not None:
            raise invalid("Only ElevenLabs takes new_flow, prompt_influence and sfx_model. Leave them out for ChatGPT.")
        if seconds is not None and seconds != round(seconds, 1):
            raise invalid("ChatGPT takes duration_seconds in tenths of a second, from 0.1 to 180.")
    elif seconds is not None and not 0.5 <= seconds <= 30:
        raise invalid("ElevenLabs takes duration_seconds from 0.5 to 30.")


def main() -> int:
    return detaching.serve(lambda request: start(ProduceAudioRequest.model_validate_json(request)))


if __name__ == "__main__":
    raise SystemExit(main())
