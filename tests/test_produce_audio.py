"""Sound effects, made by an agent and by the command it makes them with, with the agent provider and ElevenLabs
faked."""

import asyncio
import base64
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import timedelta
from io import BytesIO
import json
import os
from pathlib import Path
from typing import Any

from conftest import tone
import detached_sfx
from fake_sfx import (
    FLOW,
    FakeSfxAgent,
    FakeSfxRun,
    fake_elevenlabs,
    fake_provider,
    hangs,
    link,
    makes_a_door_slam,
    says,
    waits_for_a_message,
)
from mcp import Client, StdioServerParameters
from mcp.types import AudioContent
import pytest
from typer.testing import CliRunner

from audio_production import lib
from audio_production.capabilities.app import tabs as app_tabs
from audio_production.capabilities.app.settings import read_app_state, save_app_state
from audio_production.capabilities.produce_audio import produce
from audio_production.capabilities.produce_audio.agent_setup import agent_request, listening, prompting
from audio_production.capabilities.produce_audio.providers import chatgpt, elevenlabs_flows, elevenlabs_saving
from audio_production.capabilities.produce_audio.providers import elevenlabs as elevenlabs_provider
from audio_production.capabilities.produce_audio.storage import calls, records
from audio_production.capabilities.produce_audio.storage.files import located
from audio_production.cli import app
from audio_production.core.skill import DISTRIBUTION
from audio_production.intelligence import interface
from audio_production.intelligence.interface import McpCall, not_signed_in
from audio_production.schemas import (
    AGENT_PROVIDERS,
    AUDIO_FOLDER,
    AUDIO_PROVIDERS,
    DEFAULT_INTELLIGENCE_MODELS,
    DEFAULT_REASONING_EFFORTS,
    SFX_MODELS,
    AppState,
    AudioCall,
    AudioCreated,
    AudioProductionError,
    AudioRecord,
    AudioRelinking,
    IntelligenceModel,
    SfxParameters,
)
from audio_production.shared import sound
from audio_production.shared.audio import ffmpeg
from audio_production.shared.elevenlabs import ELEVENLABS
from audio_production.shared.runs import references, runs, store

runner = CliRunner()


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A workspace, which is also the working directory."""
    folder = tmp_path / "my-game"
    folder.mkdir()
    monkeypatch.chdir(folder)
    return folder


@pytest.fixture
def agent(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> FakeSfxAgent:
    return fake_elevenlabs(monkeypatch, tmp_path_factory.mktemp("elevenlabs"))


def test_chatgpt_makes_wav_takes_in_the_same_chat_and_recovers_a_pending_take_without_resubmitting(
    workspace: Path, agent: FakeSfxAgent, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = located(workspace)
    data = {"wav": tone(workspace / "ring.wav").read_bytes(), "dat": b"state"}
    sent: list[tuple[str, dict[str, Any]]] = []
    resources = [
        {
            "type": "resource_link",
            "mimeType": mime,
            "size": len(data[ext]),
            "_meta": {"openai/downloadUrl": f"https://sdmnt1.oaiusercontent.com/{ext}"},
        }
        for ext, mime in (("wav", "audio/wav"), ("dat", "application/octet-stream"))
    ]
    complete = {"content": [*resources, {"type": "text", "text": "Task ID: audiogen_private"}]}
    pending = {"structuredContent": {"status": "pending", "task_id": "audiogen_private", "retry_after_seconds": 20}}
    lost: dict[str, Any] = {}
    answers: list[dict[str, Any]] = [
        complete,
        complete,
        pending,
        complete,
        {"isError": True, "structuredContent": {"error_code": "moderation_blocked"}},
    ]

    async def call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        sent.append((tool, arguments))
        answer = answers.pop(0)
        if answer is lost:
            raise AudioProductionError("Codex did not confirm the result.", "mcp-call-failed")
        return answer

    @asynccontextmanager
    async def connection() -> AsyncGenerator[McpCall]:
        yield call

    class Download(BytesIO):
        status = 200

    class Host:
        def open(self, url: str, timeout: int) -> Download:
            return Download(data[url.rsplit("/", 1)[1]])

    monkeypatch.setattr(sound, "connection", connection)
    monkeypatch.setattr(sound, "build_opener", lambda handler: Host())
    monkeypatch.setattr(sound, "WAIT_SECONDS", 10)
    fake_provider(monkeypatch, agent)

    async def ring(run: FakeSfxRun) -> None:
        await run.creates("phone", "Rotary phone ringing", tab="Phones")
        run.finishes("Two rings.")

    agent.behavior = ring
    produced = runner.invoke(
        app,
        [
            "produce-audio",
            "A phone",
            "--audio-provider",
            "chatgpt",
            "--agent-provider",
            "claude",
            "--duration-seconds",
            "1.2",
            "--takes",
            "2",
            "--loop",
        ],
    )
    assert produced.exit_code == 0, produced.output
    request = agent.runs[0].request
    # A run for ChatGPT starts also when ElevenLabs is not signed in.
    assert ELEVENLABS not in request.mcp_servers
    assert "Make sound effects with `audio-production create-chatgpt-sfx`" in request.prompt
    assert [tool for tool, _ in sent] == ["sound.generate_audio"] * 2
    for _, arguments in sent:
        assert arguments["seconds"] == 1.2
        assert arguments["caption"]["description"].startswith("Rotary phone ringing")
        assert "seamless loop" in arguments["caption"]["description"]
    activity = lib.read_audio_activity()
    [made] = activity.calls
    assert made.audio_provider == "chatgpt"
    assert made.tool_call_id
    assert made.status == "completed"
    assert activity.flow is None
    assert made.node_id is None
    assert made.model is None
    files = [take.files[0] for take in made.takes]
    assert lib.list_tabs().tabs[0].audio == files == ["phone.wav", "phone-2.wav"]
    for file in files:
        assert (place.root / file).read_bytes() == data["wav"]
        record = records.record_named(place.folder, file)
        assert record
        assert record.audio_provider == "chatgpt"
        assert record.duration_seconds == 1
        assert (place.folder / "sound" / f"{record.generation_id}.dat").read_bytes() == data["dat"]
    assert not list(place.root.rglob("*.mp3"))
    assert "audiogen_private" not in activity.model_dump_json()
    assert "oaiusercontent" not in (place.folder / calls.CALLS).read_text()

    lib.move_audio("phone-2.wav", "new/phone.wav")
    retake = ["create-chatgpt-sfx", "--name", "new/phone", "--json"]
    waiting = runner.invoke(app, retake)
    assert waiting.exit_code != 0
    assert "still generating" in str(waiting.exception)
    recovered = runner.invoke(app, retake)
    assert recovered.exit_code == 0, recovered.output
    result = AudioCreated.model_validate_json(recovered.stdout)
    assert result.saved[0].name == "new/phone-2.wav"
    assert result.call.prompt == made.prompt
    assert result.call.parameters == made.parameters
    assert sent[-1] == ("sound.get_audio_result", {"task_id": "audiogen_private"})
    assert not calls.load(place.folder).unsaved
    blocked = runner.invoke(app, retake)
    assert blocked.exit_code != 0
    assert "Sound blocked this clip." in str(blocked.exception)
    assert len(sent) == 5
    assert lib.read_audio_activity().calls[-1].status == "failed"

    # A submission lost before Sound named its task is made anew by the same request.
    bell = ["create-chatgpt-sfx", "--name", "bell.wav", "--prompt", "A bell", "--json"]
    working = {"structuredContent": {"status": "pending", "task_id": "audiogen_private", "retry_after_seconds": 1}}
    busy = {"isError": True, "structuredContent": {"error_code": "resource_exhausted", "retry_after_seconds": 1}}
    wav_only = {**complete, "content": [resources[0]]}
    answers += [lost, working, busy, wav_only, {"isError": True, "structuredContent": {"status": "failed"}}]
    assert runner.invoke(app, bell).exit_code != 0
    # Being busy as it is checked on does not lose the take, nor does what goes wrong once its audio is there.
    result = AudioCreated.model_validate_json(runner.invoke(app, bell).stdout)
    assert ([record.name for record in result.saved], result.call.error) == (["bell.wav"], None)
    assert [tool for tool, _ in sent[5:]] == ["sound.generate_audio"] * 2 + ["sound.get_audio_result"] * 3
    # A task Sound no longer knows is dropped, so the request after makes the take anew.
    answers += [pending, {"structuredContent": {"status": "unknown"}}, complete]
    outcomes = [runner.invoke(app, [*bell, "--loop"]).exit_code for _ in range(3)]
    assert ([code != 0 for code in outcomes], answers) == ([True, True, False], [])
    assert [tool for tool, _ in sent[-3:]] == ["sound.generate_audio", "sound.get_audio_result", "sound.generate_audio"]
    assert not calls.load(place.folder).unsaved

    # A retake keeps the settings of the last take, unless it asks for the defaults.
    answers += [complete, complete]
    kept, reset = (
        AudioCreated.model_validate_json(runner.invoke(app, [*bell, *more]).stdout).call.parameters
        for more in ([], ["--defaults"])
    )
    assert ((kept.duration_seconds, kept.loop), (reset.duration_seconds, reset.loop)) == ((5, True), (5, None))

    # Waiting for several takes ends before the agent's shell gives up on the command, which then goes on with the rest.
    async def chimes(run: FakeSfxRun) -> None:
        made = [await run.creates("chime.wav", "A chime", takes=2)]
        # A take the user deletes meanwhile stays deleted.
        lib.delete_audio("chime.wav")
        made.append(await run.creates("chime.wav", "A chime", takes=2))
        assert [[record.name for record in each.saved] for each in made] == [["chime.wav"], ["chime-1.wav"]]
        assert "Make the same request again" in str(made[0].call.error)
        assert made[1].call.error is None
        run.finishes("Two chimes.")

    agent.behavior = chimes
    answers += [complete, complete]
    with monkeypatch.context() as patch:
        patch.setattr(chatgpt, "AGENT_WAIT_SECONDS", 0)
        assert runner.invoke(app, ["produce-audio", "A chime", "--audio-provider", "chatgpt"]).exit_code == 0

    agent.behavior = says("Kept the provider.")
    assert runner.invoke(app, ["produce-audio", "Keep the same provider"]).exit_code == 0
    assert "Make sound effects with `audio-production create-chatgpt-sfx`" in agent.runs[-1].request.prompt

    # One request can use both providers, whichever is selected, and each makes its sounds with what the user picked.
    async def engines(run: FakeSfxRun) -> None:
        for provider in ("elevenlabs", "chatgpt"):
            await run.creates("diesel", "A diesel engine starting", provider=provider, tab="Diesel")
        run.finishes("One of each.")

    agent.behavior = engines
    answers += [complete]
    both = ["produce-audio", "A diesel engine with both", "--audio-provider", "elevenlabs", "--duration-seconds", "1.5"]
    result = runner.invoke(app, both)
    assert result.exit_code == 0, result.output
    assert agent.runs[-1].request.resume == agent.runs[0].session_id
    assert "Make sound effects with `audio-production create-elevenlabs-sfx`" in agent.runs[-1].request.prompt
    made_by = {call.audio_provider: call for call in lib.read_audio_activity().calls[-2:]}
    assert {provider: call.takes[0].files for provider, call in made_by.items()} == {
        "elevenlabs": ["diesel.mp3"],
        "chatgpt": ["diesel.wav"],
    }
    assert [call.parameters.duration_seconds for call in made_by.values()] == [1.5, 1.5]

    # A length only ChatGPT takes is refused for ElevenLabs, until the agent passes one of its own.
    async def long(run: FakeSfxRun) -> None:
        with pytest.raises(AudioProductionError, match="less than or equal to 30"):
            await run.creates("engine", "An engine", provider="elevenlabs")
        await run.creates("engine", "An engine", provider="elevenlabs", duration_seconds=2)
        run.finishes("One engine.")

    agent.behavior = long
    assert (
        runner.invoke(
            app, ["produce-audio", "Switch back", "--audio-provider", "chatgpt", "--duration-seconds", "180"]
        ).exit_code
        == 0
    )
    for options in (
        ["--audio-provider", "elevenlabs", "--duration-seconds", "30.1"],
        ["--audio-provider", "chatgpt", "--new-flow"],
        ["--audio-provider", "chatgpt", "--duration-seconds", "1.23"],
    ):
        assert runner.invoke(app, ["produce-audio", "Invalid", *options]).exit_code != 0
    assert len(agent.runs) == 5


async def retakes_the_door_slam(run: FakeSfxRun) -> None:
    """An agent that makes its sound again another way, and saves its last take over the first."""
    await run.creates("doors/slam", "Deeper door slam", prompt_influence=0.6)
    lib.save_sfx(name="doors/slam.mp3", take="TAKE3", replace=True, workspace=run.request.workspace)
    run.finishes("Two deeper takes.")


async def test_a_request_makes_a_flow_and_a_sound_saves_it_with_its_record_and_a_retake_goes_on_the_same_node(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = located(workspace)
    tone(place.root / "theme.wav")
    lib.open_tab(audio=["theme.wav"], name="Music")
    lib.open_tab(name="Empty", focus=False)
    hears = IntelligenceModel(
        agent_provider="codex", id="hears-1", label="Hears 1", reasoning_efforts=["low"], hearing=True
    )
    monkeypatch.setattr(listening, "INTELLIGENCE_MODELS", (hears,))
    agent.behavior = makes_a_door_slam
    notes = [workspace / "notes.txt", workspace / "old" / "notes.txt"]
    notes[1].parent.mkdir()
    for note in notes:
        note.write_text(str(note), encoding="utf-8")

    run = await lib.produce_audio(
        prompt="A heavy door slam.",
        references=[Path("notes.txt"), notes[1], place.root / "theme.wav"],
        duration_seconds=1,
        agent_provider="codex",
        model=hears.id,
        origin="app",
        intelligence=agent,
    )
    events = [event async for event in run.events()]
    result = await run.result()
    kept_as = ["notes.txt", "notes-2.txt", f"{AUDIO_FOLDER}/theme.wav"]
    given = references.files(store.run_folder(place.folder, run.run_id), kept_as, workspace)
    activity = lib.read_audio_activity()
    since = lib.read_audio_activity(after=activity.cursor)
    kept = place.folder / records.RECORDS / "doors/slam.mp3.json"
    record = AudioRecord.model_validate_json(kept.read_text(encoding="utf-8"))
    tabs = lib.list_tabs()
    agent.behavior = retakes_the_door_slam
    again = await lib.produce_audio(prompt="Deeper. Two takes.", takes=2, intelligence=agent)
    retaken = await again.result()
    after = lib.read_audio_activity(after=activity.cursor)
    printed = runner.invoke(app, ["read-audio-activity"]).output
    agent.behavior = says("It is short enough.")
    lib.move_audio("theme.wav", "score/theme.wav")
    switched = await lib.produce_audio(prompt="Shorter.", agent_provider="claude", intelligence=agent)
    moved = await switched.result()
    chats = [each.chat for each in lib.read_audio_activity().runs]
    asked = await lib.produce_audio(prompt="Which slam is longest?", kind="chat", intelligence=agent)
    await asked.result()
    sorting = await lib.produce_audio(prompt="Sort my audio.", kind="chat", resume_session=False, intelligence=agent)
    await sorting.result()

    # The agent runs in the workspace on the model asked for, which hears, with the tool, its skills, and
    # ElevenLabs's own tools.
    request, resumed = agent.runs[0].request, agent.runs[1].request
    assert (request.workspace, request.model) == (workspace, hears.id)
    assert request.mcp_servers == [ELEVENLABS, listening.server(workspace)]
    assert "-m audio_production.cli" in (request.path_directories[0] / DISTRIBUTION).read_text(encoding="utf-8")
    skills = {path.parent.name for directory in request.skill_directories for path in directory.glob("*/SKILL.md")}
    assert skills == {
        "prompting-elevenlabs-sounds",
        "prompting-chatgpt-sounds",
        "prompting-elevenlabs-speech",
        DISTRIBUTION,
    }
    assert (request.resume, request.session_directory) == (None, place.folder / store.SESSIONS)
    # A new session is told the request, the audio there, what was picked, and what to read of each kind of sound.
    for told in (
        "A heavy door slam.",
        prompting.references(given, hears=True, workspace=workspace) + "\n" + prompting.audio(["theme.wav"]),
        "     - theme.wav, in the workspace's audio\n",
        "- Music (the user is on it): theme.wav\n4. ",
        prompting.picks(SfxParameters(duration_seconds=1), takes=None),
        prompting.LISTENS,
        str(workspace),
        *(str(directory / "SKILL.md") for directory in map(agent_request.sfx_skill, AUDIO_PROVIDERS)),
        str(agent_request.SPEECH_SKILL / "SKILL.md"),
        "Speech cannot be made now. When the request asks for it, tell the user why: Listing voices needs an ElevenLabs",
    ):
        assert told in request.prompt
    assert "$" not in request.prompt.replace("${", "")
    # The run keeps its own copy of each reference, two of one name included, but the workspace's audio is given as it is.
    assert [file.read_text(encoding="utf-8") for file in given[:2]] == [str(note) for note in notes]
    assert (given[2], len(list(given[0].parent.iterdir()))) == (place.root / "theme.wav", 2)
    assert events[0].data["references"] == kept_as

    # The run's events are the request, each thing the agent did, and how it ended.
    assert [event.kind for event in events] == ["started", *["agent"] * 4, "finished"]
    assert events[0].data["prompt"] == "A heavy door slam."
    assert (events[0].data["origin"], events[0].data["duration_seconds"], events[0].data["flow"]) == ("app", 1, None)
    assert events[0].data["sfx_model"] == SFX_MODELS[0]
    assert (result.status, result.message) == ("done", "I made a door slam and saved it as doors/slam.mp3.")
    assert (result.session_id, result.workspace) == (agent.runs[0].session_id, workspace)
    assert result.usage is not None
    assert (result.usage.input_tokens, result.usage.output_tokens, result.usage.cost) == (200, 40, 0.02)

    # The sound is in the workspace's audio, with a record of what made it, and the app shows it.
    assert ffmpeg.duration_seconds(place.root / "doors/slam.mp3") == pytest.approx(1, abs=0.1)
    assert record.model_dump(exclude={"saved", "duration_seconds"}) == {
        "name": "doors/slam.mp3",
        "kind": "sfx",
        "audio_provider": "elevenlabs",
        "model": SFX_MODELS[0],
        "prompt": "Heavy wooden door slamming shut, deep resonant thud",
        "parameters": {"duration_seconds": 1, "prompt_influence": 0.3, "loop": False},
        "speech": None,
        "seed": None,
        "credits": 3,
        "flow_id": FLOW,
        "node_id": "NODE1",
        "session_id": "SESSION1",
        "generation_id": "TAKE1",
    }
    assert [(tab.name, tab.audio) for tab in tabs.tabs] == [
        ("Music", ["theme.wav"]),
        ("Door slam", ["doors/slam.mp3"]),
        ("Empty", []),
    ]

    # The activity has the run, its events, the call with its take, the flow, and the credits.
    assert [(each.id, each.status, each.session_id) for each in activity.runs] == [
        (run.run_id, "done", result.session_id)
    ]
    assert (activity.events, since.events, since.cursor) == (events, [], activity.cursor)
    assert activity.cursor is not None
    assert activity.cursor.startswith(f"{run.run_id}:")
    assert activity.flow is not None
    assert (activity.flow.id, activity.flow.name) == (FLOW, elevenlabs_flows.NAME.format(workspace=workspace.name))
    assert activity.flow.url == elevenlabs_flows.FLOW_URL.format(flow_id=FLOW)
    assert activity.credits is not None
    assert (activity.credits.used, activity.credits.limit) == (260, 10000)
    [call] = activity.calls
    assert (call.run_id, call.flow_id, call.node_id, call.label) == (run.run_id, FLOW, "NODE1", "doors/slam")
    # The call says which of the agent's commands made it.
    assert (call.tool_call_id, call.resumed_by) == (events[1].data["data"]["tool_call_id"], [])
    assert call.finished is not None
    assert events[1].time < call.time < call.finished < events[2].time
    assert (call.status, call.prompt) == ("completed", "Heavy wooden door slamming shut, deep resonant thud")
    assert call.node_url == elevenlabs_flows.node_url(FLOW, "NODE1")
    assert call.parameters.model_dump() == {"duration_seconds": 1, "prompt_influence": 0.3, "loop": False}
    assert [take.model_dump() for take in call.takes] == [
        {
            "generation_id": "TAKE1",
            "session_id": "SESSION1",
            "status": "completed",
            "credits": 3,
            "duration_seconds": 1,
            "files": ["doors/slam.mp3"],
            "deleted": False,
            "seed": None,
        }
    ]

    # The next request goes on in the session, and its retake is a second call on the same node, which keeps what the
    # agent did not change and takes what the user picked.
    assert (retaken.status, resumed.resume, retaken.session_id) == ("done", result.session_id, result.session_id)
    for told in (
        "Deeper. Two takes.",
        prompting.audio(["doors/slam.mp3", "theme.wav"]),
        prompting.tabs(tabs),
        prompting.picks(SfxParameters(), takes=2),
        prompting.CANNOT_LISTEN,
    ):
        assert told in resumed.prompt
    assert not any(left in resumed.prompt for left in ("$", "<transcript>", "A heavy door slam."))
    assert [event.run_id for event in after.events] == [again.run_id] * len(after.events)
    assert [event.kind for event in after.events][0::5] == ["started", "finished"]
    first, second = after.calls
    assert (second.node_id, second.prompt, second.run_id) == ("NODE1", "Deeper door slam", again.run_id)
    assert second.parameters.model_dump() == {"duration_seconds": 1, "prompt_influence": 0.6, "loop": False}
    # A file saved over holds the take it was last saved from.
    assert [take.files for take in first.takes] == [[]]
    assert [(take.generation_id, take.files) for take in second.takes] == [
        ("TAKE2", ["doors/slam-2.mp3"]),
        ("TAKE3", ["doors/slam-3.mp3", "doors/slam.mp3"]),
    ]
    assert [each.id for each in after.runs] == [run.run_id, again.run_id]
    assert f"{run.run_id} started: Making audio with {hears.id}, as run {run.run_id}." in printed
    assert f"Runs going: none. To read only what comes next, pass --after {after.cursor}" in printed
    # An agent provider that cannot resume the session goes on in the chat with a new one, whose agent is told what was
    # said and made in it.
    request = agent.runs[2].request
    assert (moved.status, request.resume, moved.session_id != result.session_id) == ("done", None, True)
    so_far = [
        "User: A heavy door slam.",
        *(f"  - {file}" for file in given[:2]),
        "  - theme.wav, in the workspace's audio",
        "Agent: I made a door slam and saved it as doors/slam.mp3.",
        "User: Deeper. Two takes.",
        "Agent: Two deeper takes.",
        "Sounds made:",
        '  - doors/slam, from the prompt "Deeper door slam"',
    ]
    assert "<request>\nShorter.\n</request>\n" in request.prompt
    assert "\n".join(["<chat>", *so_far, "</chat>"]) in request.prompt
    assert f"{prompting.MOVED}\n     - theme.wav is now score/theme.wav\n" in request.prompt
    assert "<chat>" not in agent.runs[0].request.prompt
    assert chats == [run.run_id] * 3
    # One that just chats is told to make only the sounds its message asks for, in a session that goes on and a new one.
    answered, sorted_out = agent.runs[3].request, agent.runs[4].request
    assert (answered.resume, sorted_out.resume) == (moved.session_id, None)
    assert "<request>\nWhich slam is longest?\n</request>\n" in answered.prompt
    assert str(workspace) in sorted_out.prompt
    for chatting in (answered.prompt, sorted_out.prompt):
        assert prompting.KIND_PICKED["chat"] in chatting
        assert "     - score/theme.wav\n" in chatting
        assert "$" not in chatting
    # A project commits the records, and nothing else the tool keeps.
    committed = f"!/{place.folder.name}/{records.RECORDS}/**"
    assert committed in (place.data / ".gitignore").read_text(encoding="utf-8")


async def test_agents_work_at_once_each_in_a_session_of_its_own_and_are_steered_and_stopped_from_any_process(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(listening, "INTELLIGENCE_MODELS", ())

    async def makes_a_sound_that_takes_long(fake: FakeSfxRun) -> None:
        fake.names_its_chat("Lasers")
        await fake.creates("ui/coin", "Coin pickup, bright chime", duration_seconds=2, loop=True)

    agent.behavior = waits_for_a_message
    run = await lib.produce_audio(prompt="A coin pickup.", agent_provider="claude", intelligence=agent)
    while run.session_id is None:
        await asyncio.sleep(0.01)
    with pytest.raises(AudioProductionError) as busy:
        await lib.produce_audio(prompt="Another.", intelligence=agent)
    agent.behavior = makes_a_sound_that_takes_long
    agent.elevenlabs.status = "processing"
    beside = await lib.produce_audio(prompt="A laser.", resume_session=False, intelligence=agent)
    while not any(call.takes for call in lib.read_audio_activity().calls):
        await asyncio.sleep(0.01)
    going = lib.read_audio_activity()
    with pytest.raises(AudioProductionError) as which:
        lib.steer_audio(message="Make it brighter.")
    chime = tone(workspace / "chime.wav")
    lib.steer_audio(message="Make it brighter.", origin="app", run_id=run.run_id, references=[chime])
    steered = await run.result()
    sent = references.files(store.run_folder(run.folder, run.run_id), ["chime.wav"], workspace)
    told = prompting.steered("Make it brighter.", sent, hears=False, workspace=workspace)
    events = [event async for event in run.events()]
    since = lib.read_audio_activity(after=going.cursor)
    lib.rename_chat(name=" Laser\nzaps ", run_id=beside.run_id)
    kept = agent.runs[1].names_its_chat("Lasers")
    with pytest.raises(AudioProductionError) as unnamed:
        lib.rename_chat(name=" ", run_id=beside.run_id)
    with pytest.raises(AudioProductionError) as of_no_run:
        lib.rename_chat(name="Coins")
    with pytest.raises(AudioProductionError) as unknown:
        lib.rename_chat(name="Coins", run_id="no-run")
    with pytest.raises(AudioProductionError) as late:
        await run.steer("Too late.")
    with pytest.raises(AudioProductionError) as ended:
        lib.steer_audio(message="Anyone?", run_id=run.run_id)
    lib.cancel_audio()
    cancelled = await beside.result()
    stopped = lib.read_audio_activity()
    last = lib.read_audio_activity(after=since.cursor)
    with pytest.raises(AudioProductionError) as nothing_to_cancel:
        lib.cancel_audio()
    agent.behavior = hangs
    assert steered.session_id is not None
    timed = await lib.produce_audio(
        prompt="Quickly.", timeout_seconds=0.5, resume_session=steered.session_id, intelligence=agent
    )
    timed_out = await timed.result()
    agent.behavior = waits_for_a_message
    # The last chat is another one, so this one is named, by any of its runs.
    fresh = await lib.produce_audio(prompt="Go on.", chat=timed.run_id, resume_session=False, intelligence=agent)
    with pytest.raises(AudioProductionError) as taken:
        await lib.produce_audio(prompt="Go on.", chat=run.run_id, agent_provider="codex", intelligence=agent)
    with pytest.raises(AudioProductionError) as no_chat:
        await lib.produce_audio(prompt="Go on.", chat="no-run", intelligence=agent)
    while len(agent.runs) < 4:
        await asyncio.sleep(0.01)
    await fresh.cancel()
    chats = [each.chat for each in lib.read_audio_activity().runs]

    # A chat takes one request at a time, and another agent starts beside it in a chat of its own.
    assert (busy.value.reason, taken.value.reason, no_chat.value.reason) == (*["already-running"] * 2, "no-such-run")
    assert all(told in str(busy.value) for told in (run.run_id, "steer_audio", "resume_session"))
    assert chats == [run.run_id, beside.run_id, run.run_id, run.run_id]
    # A new session in the chat hears what the user told the agent while it worked, and how each run ended.
    assert agent.runs[3].request.resume is None
    for heard in (
        f"User: A coin pickup.\nUser: Make it brighter.\n  - {sent[0]}\nAgent: Heard: ",
        f"User: Quickly.\n{prompting.FAILED.format(error=timed_out.error)}\n</chat>",
    ):
        assert heard in agent.runs[3].request.prompt
    assert (agent.runs[1].request.resume, beside.session_id != run.session_id) == (None, True)
    assert [(each.id, each.status) for each in going.runs] == [(run.run_id, "running"), (beside.run_id, "running")]
    # With several at work, the one to steer or stop is named.
    assert which.value.reason == "invalid-request"
    assert all(told in str(which.value) for told in (run.run_id, beside.run_id, "--run"))
    assert (steered.status, steered.message, agent.runs[0].steered) == ("done", f"Heard: {told}", [told])
    assert (told.startswith("Make it brighter.\n\n- "), f"\n  - {sent[0]}\n" in told) == (True, True)
    assert sent[0].read_bytes() == chime.read_bytes()
    delivered = next(event for event in events if event.kind == "steered")
    assert delivered.data == {
        "message": "Make it brighter.",
        "references": ["chime.wav"],
        "origin": "app",
        "steering": "queued",
        "error": None,
    }
    assert (late.value.reason, ended.value.reason, nothing_to_cancel.value.reason) == ("not-running",) * 3
    # A cursor holds a place in every run going, so what each does next is read once, whichever ends first.
    assert going.cursor is not None
    assert [part.rpartition(":")[0] for part in going.cursor.split(",")] == [run.run_id, beside.run_id]
    assert [(event.run_id, event.kind) for event in since.events] == [
        (run.run_id, "steered"),
        (run.run_id, "agent"),
        (run.run_id, "agent"),
        (run.run_id, "finished"),
    ]
    assert since.cursor is not None
    assert since.cursor.rpartition(":")[0] == beside.run_id
    assert [(event.run_id, event.kind) for event in last.events] == [(beside.run_id, "finished")]
    # An agent names its own chat. The name the user gives it stays, whatever the agent and its run do after.
    assert (since.chat_names, stopped.chat_names) == ({beside.run_id: "Lasers"}, {beside.run_id: "Laser zaps"})
    assert kept == "Laser zaps"
    assert [each.value.reason for each in (unnamed, of_no_run, unknown)] == ["invalid-request"] * 2 + ["no-such-run"]
    # A model not known to hear gets no tool to listen with, and is told how to check a sound instead.
    assert agent.runs[0].request.mcp_servers == [ELEVENLABS]
    assert (agent.runs[0].request.model, agent.runs[0].request.reasoning_effort) == (
        DEFAULT_INTELLIGENCE_MODELS["claude"],
        DEFAULT_REASONING_EFFORTS["claude"],
    )
    assert prompting.CANNOT_LISTEN in agent.runs[0].request.prompt
    # A take is running until ElevenLabs is done with it, and unknown once its run ended before that.
    assert (going.calls[0].run_id, going.calls[0].status, going.calls[0].takes[0].status) == (
        beside.run_id,
        "running",
        "running",
    )
    assert (cancelled.status, [each.status for each in stopped.runs]) == ("cancelled", ["done", "cancelled"])
    assert (stopped.calls[0].status, stopped.calls[0].takes[0].status) == ("unknown", "unknown")
    assert (stopped.calls[0].takes[0].credits, stopped.calls[0].parameters.loop) == (7, True)
    assert stopped.calls[0].tool_call_id is not None
    # A request goes on in the session it names, on that session's agent provider, and is stopped when it takes too
    # long.
    assert (agent.runs[2].request.resume, agent.runs[2].request.timeout_seconds) == (
        steered.session_id,
        0.5 + produce.AGENT_GRACE_SECONDS,
    )
    assert agent.runs[2].request.model == DEFAULT_INTELLIGENCE_MODELS["claude"]
    assert timed_out.status == "timed-out"
    assert timed_out.error is not None
    assert "timeout_seconds" in timed_out.error


async def test_sounds_made_at_once_are_each_kept_from_the_start_and_through_every_command_that_works_on_them(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elevenlabs = agent.elevenlabs
    sounds = {"ui/coin": "Coin pickup, bright chime", "ui/coin-heavy": "Heavy coin pickup, low chime"}
    monkeypatch.setattr(elevenlabs_provider, "WAIT_SECONDS", 0)

    async def makes_two_at_once_and_goes_on_with_them(fake: FakeSfxRun) -> None:
        tries = [fake.creates(name, prompt, duration_seconds=1) for name, prompt in reversed(sounds.items())]
        slow = await asyncio.gather(*tries, return_exceptions=True)
        assert all(isinstance(each, AudioProductionError) for each in slow)
        elevenlabs.status = "completed"
        for name, prompt in sounds.items():
            await fake.creates(name, prompt, duration_seconds=1)
        elevenlabs.limit = elevenlabs.used
        with pytest.raises(AudioProductionError):
            await fake.creates("ui/laser", "Short laser", duration_seconds=1)
        elevenlabs.limit = 10000
        await fake.creates("ui/laser", "Short laser", duration_seconds=1)
        elevenlabs.answering.clear()
        await fake.creates("ui/click", "Soft click", duration_seconds=1)

    elevenlabs.status = "processing"
    elevenlabs.answering.clear()
    agent.behavior = makes_two_at_once_and_goes_on_with_them
    run = await lib.produce_audio(prompt="A coin, light and heavy.", intelligence=agent)
    while len(lib.read_audio_activity().calls) < len(sounds):
        await asyncio.sleep(0.01)
    asked = lib.read_audio_activity()
    elevenlabs.answering.set()
    while (activity := lib.read_audio_activity()).calls[-1].label != "ui/click":
        await asyncio.sleep(0.01)
    await run.cancel()
    stopped = lib.read_audio_activity()
    commands = [
        event.data["data"]["tool_call_id"]
        for event in activity.events
        if event.kind == "agent" and event.data["kind"] == "tool_call"
    ]
    heavy, coin, laser, click = activity.calls

    # Each is there under its own command before ElevenLabs has answered anything, in the order they were asked for.
    assert [(call.label, call.tool_call_id) for call in asked.calls] == [
        ("ui/coin-heavy", commands[0]),
        ("ui/coin", commands[1]),
    ]
    assert [call.prompt for call in asked.calls] == list(reversed(sounds.values()))
    assert {(call.status, call.node_id, call.finished) for call in asked.calls} == {("running", None, None)}
    assert not any(call.takes for call in asked.calls)
    # A command that goes on with a sound is one of its own, and one refused is asked for again in its place.
    assert (coin.id, coin.tool_call_id, coin.resumed_by) == (asked.calls[1].id, commands[1], [commands[2]])
    assert (heavy.id, heavy.tool_call_id, heavy.resumed_by) == (asked.calls[0].id, commands[0], [commands[3]])
    assert (laser.tool_call_id, laser.resumed_by, laser.error) == (commands[4], [commands[5]], None)
    assert [call.takes[0].files for call in (heavy, coin, laser)] == [
        ["ui/coin-heavy.mp3"],
        ["ui/coin.mp3"],
        ["ui/laser.mp3"],
    ]
    assert all(call.finished is not None and call.time < call.finished for call in (heavy, coin, laser))
    # One the run ended before ElevenLabs was asked for says so.
    assert (click.status, click.tool_call_id) == ("running", commands[6])
    assert (stopped.calls[-1].status, stopped.calls[-1].error) == ("failed", calls.NOT_ASKED)


async def test_a_run_whose_agent_cannot_start_fails_saying_why_and_a_request_that_does_not_fit_is_refused(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    low_only = IntelligenceModel(
        agent_provider=AGENT_PROVIDERS[0], id="low-1", label="Low 1", reasoning_efforts=["low"], hearing=False
    )
    monkeypatch.setattr(interface, "INTELLIGENCE_MODELS", (low_only,))
    refusal = not_signed_in("codex", ELEVENLABS)
    agent.refuses = refusal

    run = await lib.produce_audio(prompt="A door slam.", intelligence=agent)
    failed = await run.result()
    events = [event async for event in run.events()]
    agent.refuses = None
    await lib.create_elevenlabs_sfx(name="ui/click", prompt="Soft click", duration_seconds=0.5)
    agent.behavior = makes_a_door_slam
    next_run = await lib.produce_audio(prompt="A door slam.", new_flow=True, intelligence=agent)
    went_on = await next_run.result()
    activity = lib.read_audio_activity()
    note = workspace / "note.txt"
    note.write_text("A door.", encoding="utf-8")
    requests: dict[str, dict[str, Any]] = {
        "empty": {"prompt": " "},
        "takes": {"prompt": "A door.", "takes": 0},
        "duration": {"prompt": "A door.", "duration_seconds": 0},
        "sfx model": {"prompt": "A door.", "sfx_model": "no-such-model"},
        "session": {"prompt": "A door.", "resume_session": "no-such-session", "references": [note]},
        "reference": {"prompt": "A door.", "references": [note, workspace]},
        "detached": {"prompt": "A door.", "detach": True},
        "effort": {"prompt": "A door.", "reasoning_effort": "high", "model": low_only.id},
    }
    refused = {}
    for name, arguments in requests.items():
        with pytest.raises(AudioProductionError) as error:
            await lib.produce_audio(intelligence=agent, **arguments)
        refused[name] = error.value.reason

    assert failed.status == "failed"
    assert failed.error is not None
    assert str(refusal) in failed.error
    assert [event.kind for event in events] == ["started", "failed"]
    assert went_on.status == "done"
    # The sound made outside a run is no run's, and the run asked for a new flow makes its sounds on one.
    assert [(call.label, call.run_id, call.flow_id) for call in activity.calls] == [
        ("ui/click", None, "FLOW1"),
        ("doors/slam", next_run.run_id, "FLOW2"),
    ]
    assert activity.flow is not None
    assert (activity.flow.id, activity.flow.name) == (
        "FLOW2",
        f"{elevenlabs_flows.NAME.format(workspace=workspace.name)} 2",
    )
    assert refused == {
        "empty": "invalid-request",
        "takes": "invalid-request",
        "duration": "invalid-request",
        "sfx model": "invalid-request",
        "session": "no-such-session",
        "reference": "no-such-file",
        "detached": "invalid-request",
        "effort": None,
    }
    # Nothing a refused request started is left: the two runs that started are the only ones kept.
    assert [each.status for each in lib.read_audio_activity().runs] == ["failed", "done"]
    assert len(list((located(workspace).folder / store.RUN_FOLDERS).iterdir())) == 2


def test_a_sound_is_made_from_a_prompt_in_the_next_place_on_the_flow_and_its_name_makes_it_again(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(elevenlabs_flows, "COLUMNS", 3)
    monkeypatch.setattr(elevenlabs_flows, "COLUMN_WIDTH", 500)
    monkeypatch.setattr(elevenlabs_flows, "ROW_HEIGHT", 300)
    monkeypatch.setattr(elevenlabs_flows, "ELEVENLABS_GAP", 400)
    elevenlabs = agent.elevenlabs
    slam = ["create-elevenlabs-sfx", "--name", "doors/slam"]

    async def make_at_once(*names: str) -> list[AudioCreated]:
        return await asyncio.gather(
            *(
                lib.create_elevenlabs_sfx(
                    name=name, prompt=f"A {name}", duration_seconds=1, tab="doors", agent_provider="claude"
                )
                for name in names
            )
        )

    first = runner.invoke(app, [*slam, "--prompt", "Heavy door slam", "--duration-seconds", "1", "--tab", "Doors"])
    made_with = elevenlabs.tools()
    asyncio.run(make_at_once("doors/creak", "doors/knock", "doors/latch", "doors/bell", "doors/squeak"))
    places = elevenlabs.places()
    elevenlabs.tools()
    retaken = runner.invoke(app, [*slam, "--takes", "2", "--prompt-influence", "0.5"])
    [changed] = [arguments for tool, arguments in elevenlabs.asked if tool == "creative_update_node"]
    elevenlabs.tools()
    replaced = json.loads(runner.invoke(app, [*slam[:2], "doors/slam-2.mp3", "--replace", "--json"]).output)
    replaced_with = elevenlabs.tools()
    unset = json.loads(
        runner.invoke(app, [*slam, "--prompt", "Heavy door slam", "--replace", "--defaults", "--json"]).output
    )
    twice = asyncio.run(make_at_once("doors/creak", "doors/creak"))
    # The person drags a sound far under the others.
    next(iter(elevenlabs.flows[FLOW].values()))["position"]["y"] = 5000
    asyncio.run(make_at_once("doors/gate"))
    gate = elevenlabs.places()["doors/gate"]
    [tab] = lib.list_tabs().tabs
    # The person looks at all of it, and one is then made again with no tab named.
    data = located(workspace).data
    made, there = read_app_state(data), [audio.name for audio in lib.list_audio().audio]
    seen = made.model_copy(update={"new_audio": [], "tabs": [tab.model_copy(update={"new": False})]})
    save_app_state(seen, data)
    runner.invoke(app, [*slam, "--prompt", "Heavy door slam", "--replace"])
    remade = read_app_state(data)
    # And deletes the flow, and later asks for another.
    del elevenlabs.flows[FLOW]
    asyncio.run(make_at_once("doors/hinge"))
    fresh = asyncio.run(lib.create_elevenlabs_sfx(name="doors/hinge", prompt="A hinge", new_flow=True))

    # The first sound makes the flow, and is charged only once the account is known to have the credits.
    assert made_with == [
        "account_get_usage",
        "creative_create_flow",
        "creative_add_flow_node",
        "creative_run_flow_nodes",
        "creative_run_flow_nodes",
        "creative_get_flow_run_status",
    ]
    assert first.exit_code == 0
    assert first.output.startswith("Saved doors/slam.mp3: 1.")
    assert first.output.endswith(" s\nUsed 3 credits.\n")
    # Sounds made at once fill a row, then the one under it, and none is left where ElevenLabs puts it.
    assert places["doors/slam"] == (0, 0)
    assert sorted(places.values()) == [(0, 0), (0, 300), (500, 0), (500, 300), (1000, 0), (1000, 300)]
    # A retake keeps what it was not given, all of which ElevenLabs is sent, and is numbered after the takes there are.
    assert changed["prompt"] == "Heavy door slam"
    assert changed["model_parameters"] == {"duration_seconds": 1, "prompt_influence": 0.5, "loop": False}
    assert [line.partition(":")[0] for line in retaken.output.splitlines()] == [
        "Saved doors/slam-2.mp3",
        "Saved doors/slam-3.mp3",
        "Used 6 credits.",
    ]
    # A file the sound was saved as names it too, and its node is changed only when something is.
    assert [record["name"] for record in replaced["saved"]] == ["doors/slam-2.mp3"]
    assert (replaced["call"]["label"], replaced["call"]["node_id"]) == ("doors/slam", changed["node_id"])
    assert "creative_update_node" not in replaced_with
    # With the defaults, a parameter left out is ElevenLabs's own again.
    assert unset["call"]["parameters"] == {"duration_seconds": None, "prompt_influence": 0.3, "loop": False}
    # The same sound made twice at once is two takes, each a call of its own and in a file of its own.
    assert len({created.call.takes[0].generation_id for created in twice}) == 2
    assert sorted(record.name for created in twice for record in created.saved) == [
        "doors/creak-2.mp3",
        "doors/creak-3.mp3",
    ]
    assert (tab.name, len(tab.audio), len(set(tab.audio))) == ("Doors", 9, 9)
    # Each is new in the app until the person looks at it, and so is a tab that has one.
    assert (tab.new, sorted(made.new_audio)) == (True, there)
    assert (remade.new_audio, [(each.name, each.new) for each in remade.tabs]) == (
        ["doors/slam.mp3"],
        [("Doors", True)],
    )
    assert elevenlabs.agent_providers[:2] == [AGENT_PROVIDERS[0], "claude"]
    # Once the person has arranged the flow, a sound goes where ElevenLabs puts it, which is under all the others.
    assert gate[1] > 5000
    hinge = lib.read_audio_activity().calls[-2]
    assert (hinge.flow_id, fresh.call.flow_id) == ("FLOW2", "FLOW3")
    assert elevenlabs.places("FLOW3") == {"doors/hinge": (0, 0)}


async def test_a_sound_stays_with_the_chat_and_the_prompt_that_made_it_as_its_file_is_renamed_copied_and_deleted(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch, trashed: Path
) -> None:
    place = located(workspace)
    give = elevenlabs_saving.download

    def gives_each_take_its_own(url: str, path: Path) -> None:
        give(url, path)
        with path.open("ab") as file:
            file.write(url.encode())

    monkeypatch.setattr(elevenlabs_saving, "download", gives_each_take_its_own)

    def made_calls() -> list[AudioCall]:
        return [call for call in lib.read_audio_activity().calls if call.takes]

    def sounds() -> list[tuple[str | None, list[list[str]], bool]]:
        """Each call's name, the files of its takes, and whether they were all deleted."""
        return [
            (call.label, [take.files for take in call.takes], all(take.deleted for take in call.takes))
            for call in made_calls()
        ]

    agent.behavior = makes_a_door_slam
    first = await (await lib.produce_audio(prompt="A heavy door slam.", intelligence=agent)).result()
    lib.move_audio("DOORS/slam.mp3", "doors/thud")
    lib.move_folder("doors", "props/doors")
    renamed, tabs = sounds(), lib.list_tabs().tabs
    record = records.record_named(place.folder, "props/doors/thud.mp3")
    recorded = records.recorded(place.folder)
    with pytest.raises(AudioProductionError) as old_name:
        lib.view_audio("doors/slam.mp3")
    with pytest.raises(AudioProductionError) as no_prompt:
        await lib.create_elevenlabs_sfx(name="doors/slam")

    async def makes_it_again_and_another_of_its_old_name(fake: FakeSfxRun) -> None:
        await fake.creates("props/doors/thud", "Deeper thud")
        await fake.creates("doors/slam", "Light door slam")
        fake.finishes()

    agent.behavior = makes_it_again_and_another_of_its_old_name
    again = await (await lib.produce_audio(prompt="Deeper, and a light one.", intelligence=agent)).result()
    made = made_calls()
    lib.copy_audio("doors/slam.mp3", "doors/", numbered=True)
    copied = sounds()[-1]
    lib.delete_audio("doors/slam.mp3")
    lib.delete_audio("doors/slam (2).mp3")
    deleted = sounds()[-1]
    # Outside the tool, one is put back from the trash, one is renamed, one is moved and changed, and one is copied.
    (trashed / "slam.mp3").rename(place.root / "doors" / "slam.mp3")
    (place.root / "props/doors/thud.mp3").rename(place.root / "boom.mp3")
    changed = place.root / "props/doors/thud-2.mp3"
    (place.root / "final").mkdir()
    changed.rename(place.root / "final/thud-2.mp3")
    with (place.root / "final/thud-2.mp3").open("ab") as file:
        file.write(b"Changed.")
    (place.root / "bell.mp3").write_bytes((place.root / "boom.mp3").read_bytes())
    found = lib.relink_audio()
    printed = runner.invoke(app, ["relink-audio", "--likely", "props/doors/thud-2.mp3"]).output
    settled = lib.relink_audio()
    agent.behavior = says("Nothing to do.")
    await (await lib.produce_audio(prompt="Thanks.", intelligence=agent)).result()

    # The call and the tab name the file where it is, and its record is the only one.
    assert renamed == [("props/doors/thud", [["props/doors/thud.mp3"]], False)]
    assert [tab.audio for tab in tabs] == [["props/doors/thud.mp3"]]
    assert record is not None
    assert (record.name, record.generation_id, recorded) == ("props/doors/thud.mp3", "TAKE1", ["props/doors/thud.mp3"])
    # Whoever asks by the old name is told the new one, and so is the agent with its next request.
    assert (old_name.value.reason, no_prompt.value.reason) == ("no-such-audio", "invalid-request")
    assert all("props/doors/thud.mp3" in str(error.value) for error in (old_name, no_prompt))
    told = prompting.audio(
        ["props/doors/thud.mp3"], [("doors/slam.mp3", "props/doors/thud.mp3"), ("doors", "props/doors")]
    )
    assert told in agent.runs[1].request.prompt
    assert again.session_id == first.session_id
    # Made again, it is a take on its own node, which takes its name. Its old name is free for another sound.
    assert [(call.label, call.node_id, call.takes[0].files) for call in made] == [
        ("props/doors/thud", "NODE1", ["props/doors/thud.mp3"]),
        ("props/doors/thud", "NODE1", ["props/doors/thud-2.mp3"]),
        ("doors/slam", made[2].node_id, ["doors/slam.mp3"]),
    ]
    assert made[2].node_id != "NODE1"
    assert set(agent.elevenlabs.places()) == {"props/doors/thud", "doors/slam"}
    # A copy is another file of the same take. Once both are deleted the take is.
    assert copied == ("doors/slam", [["doors/slam.mp3", "doors/slam (2).mp3"]], False)
    assert deleted == ("doors/slam", [[]], True)
    # What a file holds says which sound it is, and one that was changed is linked only when asked to be.
    assert [(move.name, move.new_name) for move in found.relinked] in (
        [("props/doors/thud.mp3", "boom.mp3")],
        [("props/doors/thud.mp3", "bell.mp3")],
    )
    assert sorted([*found.linked, found.relinked[0].new_name]) == ["bell.mp3", "boom.mp3", "doors/slam.mp3"]
    assert [(move.name, move.new_name) for move in found.likely] == [("props/doors/thud-2.mp3", "final/thud-2.mp3")]
    assert printed == "props/doors/thud-2.mp3 is now final/thud-2.mp3\n"
    assert settled == AudioRelinking()
    after = [(set(call.takes[0].files), call.takes[0].deleted) for call in made_calls()]
    assert after == [({"boom.mp3", "bell.mp3"}, False), ({"final/thud-2.mp3"}, False), ({"doors/slam.mp3"}, False)]
    assert sorted(records.recorded(place.folder)) == ["bell.mp3", "boom.mp3", "doors/slam.mp3", "final/thud-2.mp3"]
    assert "props/doors/thud-2.mp3 is now final/thud-2.mp3" in agent.runs[2].request.prompt


async def test_a_sound_has_a_place_in_its_tab_from_when_it_is_asked_for_until_its_files_take_it_or_it_is_not_made(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elevenlabs = agent.elevenlabs
    data = located(workspace).data
    tone(located(workspace).root / "theme.wav")
    await lib.create_elevenlabs_sfx(name="doors/slam", prompt="Heavy door slam", duration_seconds=1, tab="Doors")
    lib.open_tab(tab="1", audio=["theme.wav"], add=True)
    lib.open_tab(name="Other")

    async def asked_for(count: int) -> AppState:
        while len((state := read_app_state(data)).making) < count:
            await asyncio.sleep(0.01)
        return state

    # A retake, a sound that goes with it, and one for a new tab, none of which ElevenLabs has answered yet.
    elevenlabs.answering.clear()
    retake = asyncio.create_task(lib.create_elevenlabs_sfx(name="doors/slam", takes=2, tab="doors"))
    await asked_for(1)
    creak = asyncio.create_task(lib.create_elevenlabs_sfx(name="doors/creak", prompt="A creak", tab="Doors"))
    await asked_for(2)
    knock = asyncio.create_task(lib.create_elevenlabs_sfx(name="doors/knock", prompt="A knock", tab="Doors"))
    in_doors = await asked_for(3)
    rain = asyncio.create_task(lib.create_elevenlabs_sfx(name="rain", prompt="Rain", tab="Ambience"))
    wind = asyncio.create_task(lib.create_elevenlabs_sfx(name="wind", prompt="Wind", tab="Ambience"))
    everywhere = await asked_for(5)
    lib.move_audio("theme.wav", "music/theme.wav")
    # The person goes back to another tab, and the sound of the new one is stopped.
    lib.open_tab(tab="2")
    rain.cancel()
    await asyncio.wait([rain])
    half_left = read_app_state(data)
    wind.cancel()
    await asyncio.wait([wind])
    left = read_app_state(data)
    elevenlabs.answering.set()
    made = await asyncio.gather(retake, creak, knock)
    done = read_app_state(data)
    # One whose tab the person closed is made all the same, and one whose process was killed is let go of.
    elevenlabs.answering.clear()
    closed = asyncio.create_task(lib.create_elevenlabs_sfx(name="bell", prompt="A bell", tab="Other"))
    await asked_for(1)
    lib.close_tab("2")
    elevenlabs.answering.set()
    bell = await closed
    with monkeypatch.context() as patch:
        patch.setattr("os.getpid", lambda: 2**22 + 1)
        with app_tabs.making("Killed", workspace) as killed:
            killed.begun("gone", None, 1, [])
            patch.setattr(killed, "drop", lambda: None)
    before = read_app_state(data)
    app_tabs.drop_gone(workspace)
    after = read_app_state(data)

    # Each brings its tab into view as it is asked for. A retake goes after the sound's own files, and others at the end.
    assert in_doors.active == "1"
    assert [(each.name, each.prompt, each.takes, each.after) for each in in_doors.making] == [
        ("doors/slam", "Heavy door slam", 2, "doors/slam.mp3"),
        ("doors/creak", "A creak", 1, "theme.wav"),
        ("doors/knock", "A knock", 1, "theme.wav"),
    ]
    assert [(tab.name, tab.audio) for tab in everywhere.tabs] == [
        ("Doors", ["doors/slam.mp3", "theme.wav"]),
        ("Ambience", []),
        ("Other", []),
    ]
    # The tab opened for sounds of which none was made closes with the last of them, and leaves the person where they are.
    assert [tab.name for tab in half_left.tabs] == ["Doors", "Ambience", "Other"]
    assert ([tab.name for tab in left.tabs], left.active) == (["Doors", "Other"], "2")
    assert [each.after for each in left.making] == ["doors/slam.mp3", "music/theme.wav", "music/theme.wav"]
    # The files take the places, in the order the sounds were asked for, with the tab marked and not brought into view.
    assert done.tabs[0].audio == [
        "doors/slam.mp3",
        *(record.name for record in made[0].saved),
        "music/theme.wav",
        "doors/creak.mp3",
        "doors/knock.mp3",
    ]
    assert (len(made[0].saved), done.tabs[0].new, done.active, done.making) == (2, True, "2", [])
    assert (bell.tab, [record.name for record in bell.saved]) == (None, ["bell.mp3"])
    assert ([tab.name for tab in before.tabs], len(before.making)) == (["Doors", "Killed"], 1)
    assert ([tab.name for tab in after.tabs], after.active, after.making) == (["Doors"], "1", [])


async def test_a_sound_not_seen_through_is_gone_on_with_uncharged_and_one_that_cannot_be_made_is_not_started(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elevenlabs = agent.elevenlabs
    folder = located(workspace).folder
    asked: dict[str, Any] = {"name": "ui/coin", "prompt": "Coin pickup, bright chime", "duration_seconds": 1}

    def made_by(pid: int | None) -> None:
        ledger = calls.load(folder)
        [unsaved] = ledger.unsaved.values()
        unsaved.pid = pid
        # The process went on with it just now, however long ago the sound was first asked for.
        ledger.calls[-1].time -= timedelta(days=1)
        (folder / calls.CALLS).write_text(ledger.model_dump_json(), encoding="utf-8")

    async def refusal(**arguments: Any) -> AudioProductionError:
        with pytest.raises(AudioProductionError) as error:
            await lib.create_elevenlabs_sfx(**arguments)
        return error.value

    elevenlabs.status = "processing"
    with monkeypatch.context() as patch:
        patch.setattr(elevenlabs_provider, "WAIT_SECONDS", 0)
        slow = await refusal(**asked)
    charged = elevenlabs.used
    [started] = lib.read_audio_activity().calls
    made_by(os.getppid())
    busy = await refusal(**asked)
    made_by(None)
    elevenlabs.status = "completed"
    elevenlabs.tools()
    gone_on = await lib.create_elevenlabs_sfx(**asked)
    gone_on_with, still_charged = elevenlabs.tools(), elevenlabs.used
    again = await lib.create_elevenlabs_sfx(**asked)
    elevenlabs.status = "failed"
    failed = await refusal(**asked)
    elevenlabs.status = "completed"
    elevenlabs.limit = elevenlabs.used + 5
    poor = await refusal(name="ui/laser", prompt="A laser")
    affordable = await lib.create_elevenlabs_sfx(name="ui/laser", prompt="A laser", duration_seconds=1)
    spent = elevenlabs.used
    refused = {
        name: (await refusal(**arguments)).reason
        for name, arguments in {
            "no prompt": {"name": "ui/new"},
            "long prompt": {"name": "ui/new", "prompt": "x" * (elevenlabs_provider.MAX_PROMPT_CHARACTERS + 1)},
            "takes": {"name": "ui/new", "prompt": "New.", "takes": 0},
            "takes to replace with": {"name": "ui/coin", "takes": 2, "replace": True},
            "wav": {"name": "ui/new.wav", "prompt": "New."},
            "outside": {"name": "../new", "prompt": "New."},
        }.items()
    }

    assert (slow.reason, started.status) == ("generation-unfinished", "running")
    assert "is not charged again" in str(slow)
    assert busy.reason == "already-running"
    # The same request goes on with the takes it started, and once they are saved it is a request for more.
    assert (gone_on.call.id, gone_on_with, still_charged) == (started.id, ["creative_get_flow_run_status"], charged)
    assert [record.name for record in gone_on.saved] == ["ui/coin.mp3"]
    assert ([record.name for record in again.saved], again.call.id != started.id) == (["ui/coin-2.mp3"], True)
    assert failed.reason == "generation-failed"
    assert started.node_url is not None
    assert str(failed).endswith(started.node_url)
    # ElevenLabs reckons with its longest sound for one with no duration, so the refusal says to pass one.
    assert poor.reason == "not-enough-credits"
    assert all(told in str(poor) for told in ("100 credits", "has 5 left", "--duration-seconds"))
    assert [record.name for record in affordable.saved] == ["ui/laser.mp3"]
    assert refused == dict.fromkeys(refused, "invalid-request")
    assert elevenlabs.used == spent


def test_a_take_is_saved_only_from_an_elevenlabs_link_as_audio_under_a_name_that_is_free(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = located(workspace)
    take = link("SESSION9", "TAKE9")

    saved = runner.invoke(app, ["save-sfx", "--url", take, "--name", "ui\\Click.mp3"])
    record = json.loads(
        runner.invoke(app, ["save-sfx", "--url", take, "--name", "ui/click.mp3", "--replace", "--json"]).output
    )
    fallback = lib.save_sfx(
        url="https://storage.googleapis.com/xi-backend/database/content_generation/S/T/content.mp3?X-Goog-Signature=x",
        name="fallback.mp3",
    )
    links: dict[str, dict[str, Any]] = {
        "taken": {"url": take, "name": "UI/CLICK.mp3"},
        "unknown take": {"take": "TAKE9", "name": "other.mp3"},
        "neither": {"name": "other.mp3"},
        "both": {"take": "TAKE9", "url": take, "name": "other.mp3"},
        "elsewhere": {"url": "https://example.test/content_generation/S/T/content.mp3", "name": "other.mp3"},
        "not https": {"url": take.replace("https://", "http://"), "name": "other.mp3"},
        "another bucket": {"url": "https://storage.googleapis.com/other/content.mp3", "name": "other.mp3"},
        "wav": {"url": take, "name": "other.wav"},
        "outside": {"url": take, "name": "../other.mp3"},
        "hidden": {"url": take, "name": f"{place.data.name}/other.mp3"},
    }
    refused = {}
    for name, arguments in links.items():
        with pytest.raises(AudioProductionError) as error:
            lib.save_sfx(**arguments)
        refused[name] = error.value.reason

    def gives_a_page(url: str, path: Path) -> None:
        path.write_text("<html>Sign in</html>", encoding="utf-8")

    monkeypatch.setattr(
        "audio_production.capabilities.produce_audio.providers.elevenlabs_saving.download", gives_a_page
    )
    with pytest.raises(AudioProductionError) as not_audio:
        lib.save_sfx(url=take, name="page.mp3")

    assert "Saved ui/Click.mp3: 1." in saved.output
    # Saved over under the name the file has, with what the link says of the take and nothing of a call nobody made.
    assert (record["name"], record["session_id"], record["generation_id"]) == ("ui/Click.mp3", "SESSION9", "TAKE9")
    assert (record["prompt"], record["flow_id"], record["credits"]) == (None, None, None)
    assert (fallback.session_id, fallback.generation_id) == ("S", "T")
    assert refused == {
        "taken": "already-exists",
        "unknown take": "no-such-take",
        "neither": "invalid-request",
        "both": "invalid-request",
        "elsewhere": "invalid-request",
        "not https": "invalid-request",
        "another bucket": "invalid-request",
        "wav": "invalid-request",
        "outside": "invalid-request",
        "hidden": "invalid-request",
    }
    assert not_audio.value.reason == "not-audio"
    audio = [path for path in place.root.rglob("*") if path.is_file() and not path.is_relative_to(place.data)]
    assert sorted(path.name for path in audio) == ["Click.mp3", "fallback.mp3"]


def test_a_model_that_hears_is_played_a_small_mp3_of_a_workspace_s_audio(workspace: Path) -> None:
    long = tone(located(workspace).root / "long.wav", seconds=3)
    heard = workspace / "heard.mp3"

    heard.write_bytes(listening.heard("LONG.wav", workspace))
    command = listening.server(workspace).command
    run_folder = store.run_folder(located(workspace).folder, store.new_run_id())
    outside = tone(workspace / references.REFERENCES / "long.wav", seconds=3)
    [reference] = references.files(run_folder, references.given([outside], run_folder, workspace), workspace)
    attached = listening.heard(str(reference), workspace)

    assert attached == heard.read_bytes()
    assert ffmpeg.duration_seconds(heard) == pytest.approx(3, abs=0.1)
    assert heard.stat().st_size < long.stat().st_size
    assert command[1:] == ["-I", "-m", listening.__name__, str(workspace)]
    for name in ("missing.wav", str(outside)):
        with pytest.raises(AudioProductionError) as missing:
            listening.heard(name, workspace)
        assert missing.value.reason == "no-such-audio"


def test_the_command_prints_what_the_agent_said_and_the_files_it_saved(
    agent: FakeSfxAgent, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_provider(monkeypatch, agent)
    agent.behavior = makes_a_door_slam
    for name in ("door.png", "slam.wav"):
        (workspace / name).touch()

    options = [
        "--sfx-model",
        SFX_MODELS[0],
        "--loop",
        "--takes",
        "1",
        "--reference",
        "door.png",
        "--reference",
        "slam.wav",
    ]
    made = runner.invoke(app, ["produce-audio", "A heavy door slam.", *options])
    other_model = runner.invoke(app, ["produce-audio", "A door.", "--sfx-model", "no-such-model"])

    async def prints_a_file(run: FakeSfxRun) -> None:
        printed = "first" + "x" * 1_000_000 + "last"
        run.emit("tool_call", "Bash cat", tool_call_id="call-1", tool_name="Bash", arguments={"command": "cat"})
        run.emit("tool_result", printed, tool_call_id="call-1", tool_name="Bash", success=True, result=printed)
        run.finishes("Nothing to change.")

    agent.behavior = prints_a_file
    lines = runner.invoke(app, ["produce-audio", "Thanks.", "--resume-session", "false", "--json"]).output.splitlines()

    assert (made.exit_code, other_model.exit_code, len(agent.runs)) == (0, 2, 2)
    assert made.output.splitlines()[-2:] == [
        "I made a door slam and saved it as doors/slam.mp3.",
        str(Path(AUDIO_FOLDER) / "doors" / "slam.mp3"),
    ]
    assert "Making audio with fake-model, as run " in made.output
    picked = prompting.picks(SfxParameters(loop=True), takes=1)
    assert all(flag in picked for flag in ("--loop", "--takes 1"))
    assert picked in agent.runs[0].request.prompt
    assert lib.read_audio_activity().runs[0].request["references"] == ["door.png", "slam.wav"]
    assert [json.loads(line)["kind"] for line in lines] == ["started", *["agent"] * 4, "finished"]
    # The log keeps the start and end of what a tool gave, once.
    called, printed = (json.loads(line)["data"] for line in lines[1:3])
    assert (called["text"], called["data"]["arguments"]) == ("", {"command": "cat"})
    assert (printed["text"], printed["data"]["result"][:6], printed["data"]["result"][-5:]) == ("", "firstx", "xlast")
    assert "990,009 characters left out" in printed["data"]["result"]
    assert len(printed["data"]["result"]) < 11_000
    assert (agent.runs[1].request.resume, json.loads(lines[-1])["data"]["message"]) == (None, "Nothing to change.")


@pytest.mark.detached
async def test_a_detached_run_goes_on_in_a_process_of_its_own_and_is_followed_steered_and_stopped_from_here(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(runs, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(produce, "BACKGROUND_COMMAND", detached_sfx.command(tmp_path / "sound", "waits"))

    (workspace / "coin.txt").write_text("Gold.", encoding="utf-8")
    run = await lib.produce_audio(prompt="A coin pickup.", references=[Path("coin.txt")], detach=True)
    [given] = references.files(store.run_folder(run.folder, run.run_id), ["coin.txt"], workspace)
    copied = given.read_text(encoding="utf-8")
    while run.session_id is None:
        await asyncio.sleep(0.05)
    with pytest.raises(AudioProductionError) as busy:
        await lib.produce_audio(prompt="Another.", detach=True)
    monkeypatch.setattr(produce, "BACKGROUND_COMMAND", detached_sfx.command(tmp_path / "sound", "hangs"))
    hanging = await lib.produce_audio(prompt="A laser.", resume_session=False, detach=True)
    going = [each.status for each in lib.read_audio_activity().runs]
    lib.steer_audio(message="Make it brighter.", run_id=run.run_id)
    steered = await run.result()
    lib.cancel_audio(run_id=hanging.run_id)
    cancelled = await hanging.result()
    with pytest.raises(AudioProductionError) as no_session:
        await lib.produce_audio(prompt="Go on.", resume_session="no-such-session", detach=True)

    assert (busy.value.reason, copied) == ("already-running", "Gold.")
    assert (steered.status, steered.message, steered.workspace) == ("done", "Heard: Make it brighter.", workspace)
    assert run.session_id == steered.session_id is not None
    # Two agents, each in a process and a session of its own, at work in the workspace at once.
    assert (going, cancelled.status) == (["running", "running"], "cancelled")
    assert hanging.session_id not in (None, steered.session_id)
    assert no_session.value.reason == "no-such-session"
    assert [each.status for each in lib.read_audio_activity().runs] == ["done", "cancelled"]
    assert (store.run_folder(located(workspace).folder, run.run_id) / store.PROCESS_LOG).is_file()


@pytest.mark.mcp_process
async def test_the_listen_server_plays_a_workspace_s_audio_to_the_agent_that_starts_it(workspace: Path) -> None:
    tone(located(workspace).root / "ui" / "click.wav")
    program, *arguments = listening.server(workspace).command
    heard = workspace / "heard.mp3"

    async with Client(StdioServerParameters(command=program, args=arguments)) as client:
        tools = await client.list_tools()
        played = await client.call_tool("listen", {"name": "ui/click.wav"})
        missing = await client.call_tool("listen", {"name": "ui/clack.wav"})

    assert [tool.name for tool in tools.tools] == ["listen"]
    [content] = played.content
    assert isinstance(content, AudioContent)
    heard.write_bytes(base64.b64decode(content.data))
    assert (content.mime_type, played.is_error) == ("audio/mpeg", False)
    assert ffmpeg.duration_seconds(heard) == pytest.approx(1, abs=0.1)
    assert missing.is_error
