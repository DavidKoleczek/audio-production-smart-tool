"""An agent provider and ElevenLabs faked for sound effects: an agent that makes its sounds through the library, as the
real one does through the CLI, and ElevenLabs's MCP server, which answers in the shapes the real one does."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Coroutine, Generator
import contextlib
import copy
from pathlib import Path
import shutil
from typing import Any
import uuid

from conftest import tone
import pytest

from audio_production import lib
from audio_production.capabilities.produce_audio import produce
from audio_production.capabilities.produce_audio.providers import elevenlabs as elevenlabs_provider
from audio_production.capabilities.produce_audio.providers import elevenlabs_saving
from audio_production.capabilities.produce_audio.storage.calls import RUN_VARIABLE
from audio_production.capabilities.produce_audio.storage.files import located
from audio_production.intelligence.events import EventLog
from audio_production.intelligence.interface import McpCall, mcp_answer
from audio_production.intelligence.schemas import (
    AgentEvent,
    AgentEventKind,
    AgentRequest,
    AgentResult,
    McpServer,
    Steering,
)
from audio_production.schemas import SFX_MODELS, AgentProvider, AudioCreated, AudioProductionError, AudioProvider
from audio_production.shared.runs import runs, store

FLOW = "FLOW1"
MODEL = SFX_MODELS[0]
# What a second of a sound is charged here, and how long one with no duration is reckoned to be.
CREDITS_PER_SECOND = 10 / 3
UNSET_SECONDS = 5
# How far under the lowest node ElevenLabs puts a new one.
GAP = 316


def link(session: str, generation: str) -> str:
    """A take's link, as ElevenLabs signs one."""
    content = f"database/workspace/WORKSPACE/content_generation/{session}/{generation}/content.mp3"
    return f"https://elevenlabsusercontent.com/{content}?Expires=1798045200&KeyName=key-1&Signature=SIGNED"


class FakeElevenLabs:
    """ElevenLabs's MCP server and the account behind it. Ids count up from 1: FLOW1, NODE1, SESSION1, TAKE1."""

    def __init__(self) -> None:
        # Each flow's nodes by their ids, with where each is under `position`.
        self.flows: dict[str, dict[str, dict[str, Any]]] = {}
        self.used = 260
        self.limit = 10000
        # What every take is and has been, until a test says otherwise.
        self.status = "completed"
        # Cleared, every call waits for its answer until it is set again.
        self.answering = asyncio.Event()
        self.answering.set()
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.agent_providers: list[AgentProvider] = []
        self._takes: dict[str, dict[str, Any]] = {}
        self._made = {"FLOW": 0, "NODE": 0, "TAKE": 0}

    @contextlib.asynccontextmanager
    async def connection(self, agent_provider: AgentProvider, server: McpServer) -> AsyncGenerator[McpCall]:
        self.agent_providers.append(agent_provider)

        async def call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
            self.asked.append((tool, copy.deepcopy(arguments)))
            # Others go on while the server answers.
            await asyncio.sleep(0)
            await self.answering.wait()
            try:
                return copy.deepcopy(getattr(self, f"_{tool}")(**arguments))
            except LookupError as error:
                return mcp_answer(server, tool, f'{{"error": "{error.args[0]}"}}', failed=True)

        yield call

    def tools(self) -> list[str]:
        """The tools called since this was last asked."""
        tools = [tool for tool, _ in self.asked]
        self.asked.clear()
        return tools

    def places(self, flow: str = FLOW) -> dict[str, tuple[float, float]]:
        """Where each sound is on the flow, by its label."""
        return {node["label"]: (node["position"]["x"], node["position"]["y"]) for node in self.flows[flow].values()}

    def _new(self, kind: str) -> str:
        self._made[kind] += 1
        return f"{kind}{self._made[kind]}"

    def _flow(self, flow_id: str) -> dict[str, dict[str, Any]]:
        if flow_id not in self.flows:
            raise LookupError(f"Flow '{flow_id}' was not found. Pass a flow_id from creative_list_flows.")
        return self.flows[flow_id]

    def _account_get_usage(self) -> dict[str, Any]:
        return {
            "character_count": self.used,
            "character_limit": self.limit,
            "next_character_count_reset_unix": 1799022174,
        }

    def _creative_create_flow(self, name: str) -> dict[str, Any]:
        flow = self._new("FLOW")
        self.flows[flow] = {}
        return {"flow_id": flow, "flow_created": True, "name": name}

    def _creative_get_flow(self, flow_id: str) -> dict[str, Any]:
        nodes = [
            {key: value for key, value in node.items() if key != "position"} for node in self._flow(flow_id).values()
        ]
        return {"flow_id": flow_id, "nodes": nodes}

    def _creative_get_flow_node(self, flow_id: str, node_id: str) -> dict[str, Any]:
        return self._flow(flow_id)[node_id]

    def _creative_add_flow_node(
        self, flow_id: str, node_type: str, model_id: str, prompt: str, label: str, model_parameters: dict[str, Any]
    ) -> dict[str, Any]:
        flow = self._flow(flow_id)
        placed = [node["position"] for node in flow.values()]
        across = [position["x"] for position in placed] or [0]
        node = {
            "id": self._new("NODE"),
            "label": label,
            "type": "generation",
            "model_id": model_id,
            "prompt": prompt,
            "model_parameters": {"prompt_influence": 0.3, "loop": False, **model_parameters},
            "position": {
                "x": (min(across) + max(across)) / 2,
                "y": max((position["y"] for position in placed), default=-GAP) + GAP,
            },
        }
        flow[node["id"]] = node
        return {"flow_id": flow_id, "success": True, "node_ids": [node["id"]], "created_nodes": [node]}

    def _creative_update_node(
        self, flow_id: str, node_id: str, label: str, prompt: str, model_id: str, model_parameters: dict[str, Any]
    ) -> dict[str, Any]:
        # A parameter left out goes back to its default.
        parameters = {"prompt_influence": 0.3, "loop": False, **model_parameters}
        self._flow(flow_id)[node_id].update(label=label, prompt=prompt, model_id=model_id, model_parameters=parameters)
        return {"flow_id": flow_id, "success": True}

    def _creative_duplicate_flow_nodes(
        self, flow_id: str, node_ids: list[str], offset_x: float, offset_y: float, labels: dict[str, str]
    ) -> dict[str, Any]:
        [node_id] = node_ids
        flow = self._flow(flow_id)
        node: dict[str, Any] = {**copy.deepcopy(flow[node_id]), "id": self._new("NODE"), "label": labels[node_id]}
        node["position"] = {"x": node["position"]["x"] + offset_x, "y": node["position"]["y"] + offset_y}
        flow[node["id"]] = node
        return {"flow_id": flow_id, "success": True, "node_ids": [node["id"]]}

    def _creative_delete_flow_nodes(self, flow_id: str, node_ids: list[str]) -> dict[str, Any]:
        for node_id in node_ids:
            del self._flow(flow_id)[node_id]
        return {"flow_id": flow_id, "success": True}

    def _creative_run_flow_nodes(
        self, flow_id: str, node_ids: list[str], generations_count: int, estimate_only: bool = False
    ) -> dict[str, Any]:
        [node_id] = node_ids
        seconds = self._flow(flow_id)[node_id]["model_parameters"].get("duration_seconds")
        if estimate_only:
            # It reckons with the longest sound there is when the node has no duration.
            return {"estimate": {"credits": (seconds or 30) * CREDITS_PER_SECOND * generations_count}}
        results = []
        for _ in range(generations_count):
            take = self._new("TAKE")
            session = take.replace("TAKE", "SESSION")
            credits = round((seconds or UNSET_SECONDS) * CREDITS_PER_SECOND)
            self.used += credits
            self._takes[session] = {"id": take, "model_id": MODEL, "duration_secs": seconds or 1}
            self._takes[session]["price"] = {"credits": credits, "cost_fiat_currency": "usd"}
            results.append({"success": True, "session_id": session, "credit_costs": {take: credits}})
        return {"flow_id": flow_id, "results": results, "poll_after_seconds": 0.01}

    def _creative_get_flow_run_status(self, flow_id: str, session_ids: list[str]) -> dict[str, Any]:
        takes = {session: self._takes[session] | {"status": self.status} for session in session_ids}
        return {
            "flow_id": flow_id,
            "generation_links": [
                {"generation_id": take["id"], "kind": "audio", "download_url": link(session, take["id"])}
                for session, take in takes.items()
                if self.status == "completed"
            ],
            "generations": list(takes.values()),
            "poll_after_seconds": 0.01,
        }


class FakeSfxRun:
    """An agent that works as its behavior says, and records what it was sent."""

    def __init__(self, request: AgentRequest, behavior: "Behavior") -> None:
        self.request = request
        self.steered: list[str] = []
        self._session = request.resume or f"session-{uuid.uuid4().hex[:6]}"
        self._messages: asyncio.Queue[str] = asyncio.Queue()
        self._log = EventLog()
        self._ended: asyncio.Future[AgentResult] = asyncio.get_running_loop().create_future()
        self._task = asyncio.create_task(behavior(self))
        self._task.add_done_callback(self._raised)

    def _raised(self, task: asyncio.Task[None]) -> None:
        """End the run with what a behavior raised, so a test shows it rather than waiting out the run."""
        if not task.cancelled() and (error := task.exception()) is not None:
            self.end(AgentResult(error=f"The fake agent raised {error!r}", session_id=self._session))

    @property
    def session_id(self) -> str | None:
        return self._session

    def events(self) -> AsyncIterator[AgentEvent]:
        return self._log.replay()

    async def steer(self, message: str) -> None:
        if self._ended.done():
            raise AudioProductionError("The agent run has ended, so the steering message was not delivered.")
        self.steered.append(message)
        self._messages.put_nowait(message)

    async def cancel(self) -> None:
        self._task.cancel()
        await asyncio.wait([self._task])
        self.end(AgentResult(cancelled=True, session_id=self._session))

    async def result(self) -> AgentResult:
        return await self._ended

    def emit(self, kind: AgentEventKind, text: str = "", **data: Any) -> None:
        self._log.emit(AgentEvent(kind=kind, text=text, data=data))

    def end(self, result: AgentResult) -> None:
        if not self._ended.done():
            self._ended.set_result(result)
            self._log.emit(AgentEvent(kind="terminal", text=result.error or result.text, data=result.model_dump()))

    async def creates(
        self, name: str, prompt: str | None = None, provider: AudioProvider | None = None, **asked: Any
    ) -> AudioCreated:
        """Make a sound effect as the agent's shell would, with the audio provider the user selected unless another is
        named."""
        selected = "Make sound effects with `audio-production create-chatgpt-sfx`" in self.request.prompt
        chatgpt = selected if provider is None else provider == "chatgpt"
        command = f'create-{"chatgpt" if chatgpt else "elevenlabs"}-sfx --name {name} --prompt "{prompt}"'
        create = lib.create_chatgpt_sfx if chatgpt else lib.create_elevenlabs_sfx
        return await self._runs(command, create(name=name, prompt=prompt, workspace=self.request.workspace, **asked))

    async def speaks(self, name: str, text: str | None = None, **asked: Any) -> AudioCreated:
        """Make speech as the agent's shell would."""
        command = f"create-elevenlabs-speech --name {name}" + (f' --text "{text}"' if text else "")
        speaking = lib.create_elevenlabs_speech(name=name, text=text, workspace=self.request.workspace, **asked)
        return await self._runs(command, speaking)

    async def _runs(self, command: str, making: Coroutine[Any, Any, AudioCreated]) -> AudioCreated:
        """Run what a command of the agent's does, in the environment its commands run in."""
        call_id = f"call-{uuid.uuid4().hex[:8]}"
        command = f"audio-production {command}"
        arguments = {"command": command}
        self.emit("tool_call", f"Bash {command}", tool_call_id=call_id, tool_name="Bash", arguments=arguments)
        # A command takes a moment to start, by when the run has told of it.
        run_id = self.request.environment[RUN_VARIABLE]
        told = store.run_folder(located(self.request.workspace).folder, run_id) / store.EVENTS
        while call_id not in told.read_text(encoding="utf-8"):
            await asyncio.sleep(0.001)
        with self._shell():
            # A command reads its environment as it starts, and here that is every agent's.
            task = asyncio.Task(making, loop=asyncio.get_running_loop(), eager_start=True)
        try:
            created = await task
        except AudioProductionError as error:
            self.emit("tool_result", str(error), tool_call_id=call_id, tool_name="Bash", success=False)
            raise
        saved = "\n".join(f"Saved {record.name}" for record in created.saved)
        self.emit("tool_result", saved, tool_call_id=call_id, tool_name="Bash", success=True)
        return created

    def names_its_chat(self, name: str) -> str:
        """Name the chat as the agent's shell would, in the environment its commands run in."""
        with self._shell():
            return lib.rename_chat(name=name, workspace=self.request.workspace)

    @contextlib.contextmanager
    def _shell(self) -> Generator[None]:
        with pytest.MonkeyPatch.context() as patch:
            for variable, value in self.request.environment.items():
                patch.setenv(variable, value)
            yield

    async def message(self) -> str:
        return await self._messages.get()

    def finishes(self, text: str = "I made the sound.") -> None:
        self.emit("message", text)
        self.emit("usage", model="fake", input_tokens=200, output_tokens=40, cost={"USD": 0.02})
        self.end(AgentResult(text=text, session_id=self._session))


Behavior = Callable[[FakeSfxRun], Coroutine[Any, Any, None]]


async def makes_a_door_slam(run: FakeSfxRun) -> None:
    """An agent that makes one sound."""
    await run.creates("doors/slam", "Heavy wooden door slamming shut, deep resonant thud", tab="Door slam")
    run.finishes("I made a door slam and saved it as doors/slam.mp3.")


def says(text: str) -> Behavior:
    """An agent that makes nothing."""

    async def behave(run: FakeSfxRun) -> None:
        run.finishes(text)

    return behave


async def says_where_it_runs(run: FakeSfxRun) -> None:
    run.finishes(str(run.request.workspace))


async def waits_for_a_message(run: FakeSfxRun) -> None:
    heard = await run.message()
    run.finishes(f"Heard: {heard}")


async def hangs(run: FakeSfxRun) -> None:
    await asyncio.Event().wait()


class FakeSfxAgent:
    """Stands in for an agent provider, recording each agent it starts."""

    implementation = "fake"
    steering: Steering = "queued"

    def __init__(self, elevenlabs: FakeElevenLabs) -> None:
        self.elevenlabs = elevenlabs
        self.behavior: Behavior = says("Nothing to do.")
        self.runs: list[FakeSfxRun] = []
        self.refuses: AudioProductionError | None = None

    def preflight(self) -> None:
        pass

    async def start(self, request: AgentRequest) -> FakeSfxRun:
        if self.refuses is not None:
            raise self.refuses
        run = FakeSfxRun(request, self.behavior)
        self.runs.append(run)
        return run


def fake_elevenlabs(monkeypatch: pytest.MonkeyPatch, folder: Path) -> FakeSfxAgent:
    """An agent provider, ElevenLabs's MCP server, and its content host faked, for as long as `monkeypatch` lasts:
    every link gives one second of a tone, made in `folder`."""
    sound = tone(folder / "sound.mp3")
    agent = FakeSfxAgent(FakeElevenLabs())
    monkeypatch.setattr(elevenlabs_provider, "mcp_connection", agent.elevenlabs.connection)
    monkeypatch.setattr(elevenlabs_saving, "download", lambda url, path: shutil.copyfile(sound, path))
    monkeypatch.setattr(runs, "POLL_SECONDS", 0.01)
    return agent


def fake_provider(monkeypatch: pytest.MonkeyPatch, agent: FakeSfxAgent) -> None:
    """Make `agent` the agent provider a request with no intelligence of its own runs on, as one from the command line
    or in a process of its own does."""
    monkeypatch.setattr(produce, "resolve_agent_provider", lambda provider: provider or "codex")
    monkeypatch.setattr(
        produce,
        "select_intelligence",
        lambda intelligence, provider, model, effort: (agent, model or "fake-model", effort or "medium"),
    )
