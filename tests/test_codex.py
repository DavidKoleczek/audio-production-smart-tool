"""Drives the Codex adapter with the SDK's client faked, so neither a Codex sign-in nor a network is needed."""

import asyncio
from collections.abc import AsyncIterator, Callable
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("openai_codex")

from openai_codex import ApprovalMode, CodexConfig, InvalidRequestError, Sandbox
from openai_codex.generated.notification_registry import NOTIFICATION_MODELS
from openai_codex.models import Notification, UnknownNotification
from openai_codex.types import GetAccountResponse, ReasoningEffort

from audio_production.intelligence.codex import connections, setup
from audio_production.intelligence.codex import run as running
from audio_production.intelligence.codex.run import CodexIntelligence
from audio_production.intelligence.schemas import AgentEvent, AgentRequest, McpServer
from audio_production.schemas import AudioProductionError
from audio_production.shared import sound

THREAD = "fake-thread"
REMOTE = McpServer(name="elevenlabs", url="https://example.test/mcp", disabled_tools=["get_more_tools"])
DENIED = McpServer(name="denied", url="https://denied.example.test/mcp")
LOCAL = McpServer(name="listen", command=["python", "-m", "listen"])


def notification(method: str, params: dict[str, Any]) -> Notification:
    """The notification as the SDK hands it over: a typed payload when it parses, else the raw params."""
    model = NOTIFICATION_MODELS.get(method)
    if model is None:
        return Notification(method=method, payload=UnknownNotification(params=params))
    return Notification(method=method, payload=model.model_validate(params))


def started(item: dict[str, Any]) -> Notification:
    return notification("item/started", {"item": item, "threadId": THREAD, "turnId": "t", "startedAtMs": 1_000})


def completed(item: dict[str, Any]) -> Notification:
    return notification("item/completed", {"item": item, "threadId": THREAD, "turnId": "t", "completedAtMs": 2_000})


def message(text: str) -> Notification:
    return completed({"id": "msg_1", "type": "agentMessage", "phase": "final_answer", "text": text})


def command(exit_code: int | None = None, output: str = "") -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": "exec-1",
        "type": "commandExecution",
        "command": "/bin/bash -lc 'echo hi'",
        "commandActions": [{"command": "echo hi", "type": "unknown"}],
        "cwd": "/work",
        "status": "inProgress",
    }
    if exit_code is not None:
        item |= {"status": "completed" if exit_code == 0 else "failed", "exitCode": exit_code}
        item["aggregatedOutput"] = output
    return item


def usage(last_input: int, last_output: int, total: int) -> Notification:
    def counts(input_tokens: int, output_tokens: int, total_tokens: int) -> dict[str, int]:
        return {
            "inputTokens": input_tokens,
            "outputTokens": output_tokens,
            "cachedInputTokens": 3,
            "cacheWriteInputTokens": 0,
            "reasoningOutputTokens": 1,
            "totalTokens": total_tokens,
        }

    return notification(
        "thread/tokenUsage/updated",
        {
            "threadId": THREAD,
            "turnId": "t",
            "tokenUsage": {
                "last": counts(last_input, last_output, last_input + last_output),
                "total": counts(0, 0, total),
            },
        },
    )


def turn_completed(status: str = "completed", error: str | None = None) -> Notification:
    turn: dict[str, Any] = {"id": "t", "items": [], "status": status}
    if error is not None:
        turn["error"] = {"message": error}
    return notification("turn/completed", {"threadId": THREAD, "turn": turn})


class FakeTurn:
    """One turn whose notifications are queued by a script, by a steer, or by an interrupt."""

    def __init__(self, world: "FakeWorld") -> None:
        self._world = world
        self._queue: asyncio.Queue[Notification] = asyncio.Queue()
        self.ended = False
        self.after_steer: list[Notification] = []
        # The turn ends just as a steer goes out, so the steer is refused the way the runtime refuses it.
        self.ends_on_steer = False

    def emit(self, *notifications: Notification) -> None:
        for each in notifications:
            self._queue.put_nowait(each)

    async def stream(self) -> AsyncIterator[Notification]:
        while True:
            each = await self._queue.get()
            yield each
            if each.method == "turn/completed":
                self.ended = True
                return

    async def steer(self, input: Any) -> None:
        self._world.steers.append(input)
        if self.ended:
            raise InvalidRequestError(-32600, "no active turn to steer")
        self.emit(*self.after_steer)
        if self.ends_on_steer:
            raise InvalidRequestError(-32600, "no active turn to steer")

    async def interrupt(self) -> None:
        self._world.interrupts += 1
        self.emit(turn_completed("interrupted"))


Script = Callable[[FakeTurn], None]


def answers(text: str) -> Script:
    return lambda turn: turn.emit(message(text), turn_completed())


def keeps_working(turn: FakeTurn) -> None:
    turn.emit(started(command()))


class FakeThread:
    def __init__(self, world: "FakeWorld", thread_id: str) -> None:
        self.id = thread_id
        self._world = world

    async def turn(self, input: Any, **options: Any) -> FakeTurn:
        self._world.turns.append((input, options))
        turn = FakeTurn(self._world)
        self._world.scripts.pop(0)(turn)
        return turn

    async def read(self) -> SimpleNamespace:
        return SimpleNamespace(thread=SimpleNamespace(path=self._world.rollout))


class FakeWorld:
    """Stands in for AsyncCodex and records what the adapter asked of it."""

    def __init__(self, *scripts: Script) -> None:
        self.scripts = list(scripts)
        self.configs: list[CodexConfig | None] = []
        self.thread_options: list[dict[str, Any]] = []
        self.resumed: list[str] = []
        self.turns: list[tuple[Any, dict[str, Any]]] = []
        self.steers: list[Any] = []
        self.interrupts = 0
        self.closed = 0
        self.rollout: str | None = None
        self.start_failure: Exception | None = None
        self.thread_failure: Exception | None = None
        self.account: GetAccountResponse | Exception = GetAccountResponse(requires_openai_auth=False)
        self.requests: list[tuple[str, Any]] = []
        # What each MCP server reports when asked, one after another by its name; the last one stays.
        self.servers: dict[str, list[dict[str, Any]]] = {}
        # What each call of a server's tool by code gives, in turn.
        self.answers: list[dict[str, Any] | Exception] = []

    def server_status(self, name: str) -> list[dict[str, Any]]:
        reports = self.servers.get(name)
        if not reports:
            return []
        report = reports.pop(0) if len(reports) > 1 else reports[0]
        return [{"name": name, "authStatus": "oAuth", "resourceTemplates": [], "resources": [], "tools": {}} | report]

    def codex(self, config: CodexConfig | None = None) -> Any:
        world = self
        world.configs.append(config)

        async def request(method: str, params: Any, response_model: Any) -> Any:
            world.requests.append((method, params))
            if method == connections.MCP_STATUS_METHOD:
                return response_model.model_validate({"data": world.server_status(params["serverName"])})
            if method == connections.MCP_CALL_METHOD:
                answer = world.answers.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                return response_model.model_validate(answer)
            return response_model()

        class Codex:
            # The SDK's own client, for requests it has no method for.
            _client = SimpleNamespace(request=request)

            async def __aenter__(self) -> "Codex":
                if world.start_failure is not None:
                    raise world.start_failure
                return self

            async def __aexit__(self, *_: object) -> None:
                world.closed += 1

            async def account(self) -> GetAccountResponse:
                if isinstance(world.account, Exception):
                    raise world.account
                return world.account

            async def thread_start(self, **options: Any) -> FakeThread:
                if world.thread_failure is not None:
                    raise world.thread_failure
                world.thread_options.append(options)
                return FakeThread(world, THREAD)

            async def thread_resume(self, thread_id: str, **options: Any) -> FakeThread:
                world.resumed.append(thread_id)
                world.thread_options.append(options)
                return FakeThread(world, thread_id)

        return Codex()


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakeWorld]:
    monkeypatch.setattr(connections, "MCP_POLL_SECONDS", 0)

    def install(*scripts: Script) -> FakeWorld:
        fake = FakeWorld(*scripts)
        for module in (running, connections):
            monkeypatch.setattr(module, "AsyncCodex", fake.codex)
        return fake

    return install


def request(workspace: Path, **fields: Any) -> AgentRequest:
    fields = {"model": "gpt-6.1-sol", "reasoning_effort": "medium", "timeout_seconds": 60} | fields
    return AgentRequest(prompt="Do the work.", workspace=workspace, **fields)


async def collect(run: running.CodexRun) -> list[AgentEvent]:
    return [each async for each in run.events()]


async def test_a_run_connects_its_mcp_servers_before_its_first_turn_and_reports_what_the_agent_does(
    world: Callable[..., FakeWorld], tmp_path: Path
) -> None:
    skills, tools, work = tmp_path / "skills", tmp_path / "bin", tmp_path / "work"
    (skills / "prompting").mkdir(parents=True)
    (skills / "prompting" / "SKILL.md").write_text("A skill.", encoding="utf-8")
    work.mkdir()
    failing = command() | {"id": "exec-2", "commandActions": [{"command": "false", "type": "unknown"}]}
    call = {
        "id": "mcp-1",
        "type": "mcpToolCall",
        "server": "elevenlabs",
        "tool": "account_get_usage",
        "arguments": {},
        "status": "inProgress",
    }
    answered = call | {
        "status": "completed",
        "result": {"content": [{"type": "text", "text": '{"character_count": 260}'}, {"type": "audio", "data": "AA"}]},
    }

    def script(turn: FakeTurn) -> None:
        turn.emit(
            started({"id": "rs_0", "type": "reasoning", "summary": [], "content": []}),
            completed({"id": "rs_0", "type": "reasoning", "summary": [], "content": []}),
            started({"id": "rs_1", "type": "reasoning", "summary": [], "content": []}),
            completed({"id": "rs_1", "type": "reasoning", "summary": ["Plan.", "Run it."], "content": []}),
            started(command()),
            usage(10, 2, 12),
            usage(10, 2, 12),
            completed(command(0, "x" * 2000)),
            started(failing),
            completed(failing | {"status": "failed", "exitCode": 1, "aggregatedOutput": "starting\nno such file\n"}),
            started(call),
            completed(answered),
            completed({"id": "msg_0", "type": "agentMessage", "text": ""}),
            usage(20, 4, 36),
            message("done"),
            turn_completed(),
        )

    fake = world(script)
    fake.servers = {"elevenlabs": [{"runtimeStatus": "starting"}, {"runtimeStatus": "connected"}]}
    fake.servers["listen"] = [{"runtimeStatus": "connected"}]

    run = await CodexIntelligence().start(
        request(
            work,
            model="gpt-6.3-astra",
            reasoning_effort="persistent",
            skill_directories=[skills],
            path_directories=[tools],
            mcp_servers=[REMOTE, LOCAL],
            denied_mcp_servers=[DENIED],
        )
    )
    events = await collect(run)
    result = await run.result()

    assert (result.text, result.session_id, result.error) == ("done", THREAD, None)
    [config] = fake.configs
    assert config is not None
    assert config.config_overrides == (
        *setup.TELEMETRY_OFF,
        *setup.NO_BUNDLED_SKILLS,
        'mcp_servers.elevenlabs.url="https://example.test/mcp"',
        "mcp_servers.elevenlabs.enabled=true",
        'mcp_servers.elevenlabs.default_tools_approval_mode="approve"',
        'mcp_servers.elevenlabs.disabled_tools=["get_more_tools"]',
        'mcp_servers.listen.command="python"',
        'mcp_servers.listen.args=["-m", "listen"]',
        "mcp_servers.listen.enabled=true",
        'mcp_servers.listen.default_tools_approval_mode="approve"',
        'mcp_servers.denied.url="https://denied.example.test/mcp"',
        "mcp_servers.denied.enabled=false",
    )
    assert config.env is not None
    assert config.env["PATH"].startswith(f"{tools}{os.pathsep}")
    cwd = str(work.resolve())
    assert fake.thread_options == [
        {
            "cwd": cwd,
            "model": "gpt-6.3-astra",
            "sandbox": Sandbox.full_access,
            "approval_mode": ApprovalMode.deny_all,
            "config": {**setup.THREAD_CONFIG, "projects": {cwd: {"trust_level": "trusted"}}},
        }
    ]
    status = {"detail": "toolsAndAuthOnly", "threadId": THREAD}
    assert fake.requests == [
        (setup.SKILL_ROOTS_METHOD, {"extraRoots": [str(skills.resolve())]}),
        (connections.MCP_STATUS_METHOD, {"serverName": "elevenlabs", **status}),
        (connections.MCP_STATUS_METHOD, {"serverName": "elevenlabs", **status}),
        (connections.MCP_STATUS_METHOD, {"serverName": "listen", **status}),
    ]
    assert list(work.iterdir()) == []
    [(content, options)] = fake.turns
    assert content == "Do the work."
    assert options["effort"] == ReasoningEffort("persistent")
    assert options["summary"] == setup.SUMMARY
    assert fake.closed == 1

    assert [each.kind for each in events] == [
        "reasoning_started",
        "reasoning",
        "reasoning_started",
        "reasoning",
        "tool_call",
        "usage",
        "tool_result",
        "tool_call",
        "tool_result",
        "tool_call",
        "tool_result",
        "usage",
        "message",
        "terminal",
    ]
    _, unsummarized, began, reasoning, *rest = events
    call_event, first_usage, outcome, _, failure, mcp_call, mcp_result, second_usage, said, terminal = rest
    assert (unsummarized.text, unsummarized.data) == ("", {"reasoning_id": "rs_0"})
    assert (began.time.timestamp(), began.data) == (1.0, {"reasoning_id": "rs_1"})
    assert (reasoning.time.timestamp(), reasoning.text) == (2.0, "Plan.\n\nRun it.")
    assert call_event.text == 'commandExecution {"command": "echo hi", "cwd": "/work"}'
    assert call_event.data == {
        "tool_call_id": "exec-1",
        "tool_name": "commandExecution",
        "arguments": {"command": "echo hi", "cwd": "/work"},
    }
    assert call_event.time.timestamp() == 1.0
    assert (outcome.text, outcome.data["success"]) == ("x" * 2000, True)
    assert (failure.data["success"], failure.data["error"]) == (False, "no such file")
    assert mcp_call.data == {
        "tool_call_id": "mcp-1",
        "tool_name": "account_get_usage",
        "arguments": {},
        "server": "elevenlabs",
    }
    assert mcp_result.data == {
        "tool_call_id": "mcp-1",
        "tool_name": "account_get_usage",
        "success": True,
        "result": '{"character_count": 260}',
        "server": "elevenlabs",
    }
    assert first_usage.data == {
        "model": "gpt-6.3-astra",
        "input_tokens": 10,
        "fresh_input_tokens": 7,
        "output_tokens": 2,
        "cache_read_tokens": 3,
        "cache_write_tokens": 0,
        "reasoning_tokens": 1,
    }
    assert second_usage.data["input_tokens"] == 20
    assert (said.text, terminal.text, terminal.data["session_id"]) == ("done", "done", THREAD)
    assert await collect(run) == events


@pytest.mark.parametrize(
    ("report", "reason", "named"),
    [
        (
            {"runtimeStatus": "authenticationRequired", "authStatus": "notLoggedIn"},
            "mcp-not-signed-in",
            "`audio-production sign-in-audio-provider --audio-provider elevenlabs --agent-provider codex`",
        ),
        ({"runtimeStatus": "failed", "toolsError": "Handshake failed."}, "mcp-not-connected", "Handshake failed."),
        ({"runtimeStatus": "starting"}, "mcp-not-connected", "did not connect within"),
    ],
    ids=["not-signed-in", "failed", "never-connects"],
)
async def test_a_run_whose_mcp_server_does_not_connect_fails_to_start_and_closes_its_runtime(
    world: Callable[..., FakeWorld],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    report: dict[str, Any],
    reason: str,
    named: str,
) -> None:
    monkeypatch.setattr(connections, "MCP_STARTUP_SECONDS", 0.05)
    fake = world()
    fake.servers = {"elevenlabs": [report]}

    with pytest.raises(AudioProductionError) as failure:
        await CodexIntelligence().start(request(tmp_path, mcp_servers=[REMOTE]))

    assert failure.value.reason == reason
    assert named in str(failure.value)
    assert (fake.turns, fake.closed) == ([], 1)


async def test_code_calls_an_mcp_server_s_tools_through_a_runtime_that_runs_no_turn(
    world: Callable[..., FakeWorld],
) -> None:
    fake = world()
    fake.servers = {"elevenlabs": [{"runtimeStatus": "starting"}, {"runtimeStatus": "connected"}]}
    fake.answers = [
        {"content": [{"type": "text", "text": '{"character_count": 260}'}]},
        {"content": [{"type": "text", "text": '{"error": "Flow \'X\' was not found."}'}], "isError": True},
        RuntimeError("The runtime went away."),
    ]

    async with connections.mcp_connection(REMOTE) as call:
        used = await call("account_get_usage", {})
        with pytest.raises(AudioProductionError) as missing:
            await call("creative_get_flow", {"flow_id": "X"})
        with pytest.raises(AudioProductionError) as lost:
            await call("account_get_usage", {})
    fake.servers = {"elevenlabs": [{"runtimeStatus": "authenticationRequired", "authStatus": "notLoggedIn"}]}
    with pytest.raises(AudioProductionError) as not_signed_in:
        async with connections.mcp_connection(REMOTE):
            pass

    assert used == {"character_count": 260}
    assert (missing.value.reason, lost.value.reason) == ("mcp-call-failed", "mcp-call-failed")
    assert str(missing.value).endswith("failed: Flow 'X' was not found.")
    assert "The runtime went away." in str(lost.value)
    assert not_signed_in.value.reason == "mcp-not-signed-in"
    assert [params for method, params in fake.requests if method == connections.MCP_CALL_METHOD][1] == {
        "server": "elevenlabs",
        "threadId": THREAD,
        "tool": "creative_get_flow",
        "arguments": {"flow_id": "X"},
    }
    assert (fake.thread_options[0]["ephemeral"], fake.turns, fake.closed) == (True, [], 2)
    assert fake.configs[0] is not None
    assert set(fake.configs[0].config_overrides) >= set(setup.TELEMETRY_OFF)


async def test_the_sound_connector_uses_chatgpt_and_preserves_file_links_without_running_a_turn(
    world: Callable[..., FakeWorld],
) -> None:
    fake = world()
    fake.account = GetAccountResponse.model_validate({"account": {"type": "apiKey"}, "requiresOpenaiAuth": True})
    with pytest.raises(AudioProductionError, match="Sign in to Codex with ChatGPT"):
        await sound.check()
    assert not fake.thread_options
    fake.account = GetAccountResponse.model_validate(
        {
            "account": {"type": "chatgpt", "email": "user@example.com", "planType": "unknown"},
            "requiresOpenaiAuth": True,
        }
    )
    fake.servers = {"codex_apps": [{"runtimeStatus": "connected"}]}
    with pytest.raises(AudioProductionError, match="enable the Sound plugin"):
        await sound.check()
    fake.servers["codex_apps"][0]["tools"] = {name: {"name": name, "inputSchema": {}} for name in sound.TOOLS}
    link = {"type": "resource_link", "_meta": {"openai/downloadUrl": "private"}}
    fake.answers = [{"content": [link], "structuredContent": {"status": "completed"}}]
    async with sound.connection() as call:
        result = await call("sound.get_audio_result", {"task_id": "example"})
        with pytest.raises(AudioProductionError, match="Unknown tool"):
            await call("other.tool", {})
    assert result["content"] == [link]
    assert result["structuredContent"]["status"] == "completed"
    assert fake.requests[-2][1]["connectorId"] == sound.CONNECTOR
    assert fake.requests[-1][1] == {
        "server": "codex_apps",
        "threadId": THREAD,
        "tool": "sound.get_audio_result",
        "arguments": {"task_id": "example"},
    }
    assert fake.thread_options[-1]["ephemeral"]
    assert not fake.turns


async def test_a_steer_lands_in_the_turn_in_flight_or_in_a_turn_of_its_own_and_none_lands_after_the_end(
    world: Callable[..., FakeWorld], tmp_path: Path
) -> None:
    def in_flight(turn: FakeTurn) -> None:
        keeps_working(turn)
        turn.after_steer = [message("done KIWI"), turn_completed()]

    def at_the_end(turn: FakeTurn) -> None:
        keeps_working(turn)
        turn.after_steer = [message("first"), turn_completed()]
        turn.ends_on_steer = True

    fake = world(in_flight, at_the_end, answers("second"))

    first = await CodexIntelligence().start(request(tmp_path))
    await first.steer("End with KIWI.")
    second = await CodexIntelligence().start(request(tmp_path))
    await second.steer("One more thing.")

    assert (await first.result()).text == "done KIWI"
    assert (await second.result()).text == "second"
    assert fake.steers == ["End with KIWI.", "One more thing."]
    assert [content for content, _ in fake.turns] == ["Do the work.", "Do the work.", "One more thing."]
    with pytest.raises(AudioProductionError, match="has ended") as late:
        await second.steer("Too late.")
    assert THREAD in str(late.value)


@pytest.mark.parametrize("stop", ["cancel", "timeout"])
async def test_a_stopped_run_interrupts_its_turn_and_keeps_its_session(
    world: Callable[..., FakeWorld], tmp_path: Path, stop: str
) -> None:
    fake = world(keeps_working)

    run = await CodexIntelligence().start(request(tmp_path, timeout_seconds=0.05 if stop == "timeout" else 60))
    if stop == "cancel":
        await run.cancel()
    result = await run.result()

    assert (result.cancelled, result.session_id) == (stop == "cancel", THREAD)
    if stop == "timeout":
        assert result.error is not None
        assert "0.05 seconds" in result.error
        assert THREAD in result.error
    assert (fake.interrupts, fake.closed) == (1, 1)
    assert (await collect(run))[-1].kind == "terminal"


async def test_a_resumed_run_resumes_the_thread_copies_its_rollout_and_reports_a_failed_turn(
    world: Callable[..., FakeWorld], tmp_path: Path
) -> None:
    fake = world(lambda turn: turn.emit(turn_completed("failed", "Unsupported value: 'none'")))
    rollout = tmp_path / "rollout.jsonl"
    rollout.write_text('{"type": "session_meta"}\n', encoding="utf-8")
    fake.rollout = str(rollout)

    run = await CodexIntelligence().start(request(tmp_path, resume="earlier", session_directory=tmp_path / "session"))
    result = await run.result()

    assert fake.resumed == ["earlier"]
    assert (result.session_id, result.error, result.cancelled) == ("earlier", "Unsupported value: 'none'", False)
    assert (tmp_path / "session" / "earlier.jsonl").read_text(encoding="utf-8") == '{"type": "session_meta"}\n'


async def test_a_runtime_that_does_not_start_fails_the_start_and_a_thread_that_does_not_is_the_result_s_error(
    world: Callable[..., FakeWorld], tmp_path: Path
) -> None:
    fake = world()
    fake.start_failure = FileNotFoundError("codex")
    with pytest.raises(AudioProductionError, match="The Codex runtime did not start"):
        await CodexIntelligence().start(request(tmp_path))

    fake.start_failure = None
    fake.thread_failure = RuntimeError("no rollout found")
    run = await CodexIntelligence().start(request(tmp_path))

    assert (await run.result()).error == "RuntimeError: no rollout found"
    assert [each.kind for each in await collect(run)] == ["terminal"]
    assert fake.closed == 1


@pytest.mark.parametrize(
    ("account", "how"),
    [
        (
            {
                "account": {"type": "chatgpt", "email": "user@example.com", "planType": "unknown"},
                "requiresOpenaiAuth": True,
            },
            connections.ACCOUNT_KINDS["chatgpt"],
        ),
        ({"account": {"type": "apiKey"}, "requiresOpenaiAuth": True}, connections.ACCOUNT_KINDS["apiKey"]),
        ({"account": None, "requiresOpenaiAuth": False}, "Model provider in config.toml"),
        ({"account": None, "requiresOpenaiAuth": True}, "codex login"),
        (RuntimeError("bad config"), "~/.codex/config.toml"),
    ],
    ids=["chatgpt", "api-key", "custom-provider", "not-signed-in", "no-runtime"],
)
def test_preflight_says_how_codex_is_signed_in_without_the_email_or_names_what_to_configure(
    world: Callable[..., FakeWorld], account: dict[str, Any] | Exception, how: str
) -> None:
    fake = world()
    fake.account = account if isinstance(account, Exception) else GetAccountResponse.model_validate(account)

    if how in ("codex login", "~/.codex/config.toml"):
        with pytest.raises(AudioProductionError, match=how):
            CodexIntelligence().preflight()
    else:
        CodexIntelligence().preflight()
        assert connections.signed_in_with() == how
    assert fake.configs[0] is not None
    assert fake.configs[0].config_overrides == setup.TELEMETRY_OFF


def test_whether_codex_is_signed_in_to_an_mcp_server_is_asked_of_a_runtime_with_only_it_added(
    world: Callable[..., FakeWorld],
) -> None:
    fake = world()
    fake.servers = {"elevenlabs": [{"authStatus": "oAuth"}]}
    signed_in = connections.mcp_signed_in(REMOTE)
    fake.servers = {"elevenlabs": [{"authStatus": "notLoggedIn"}]}
    not_signed_in = connections.mcp_signed_in(REMOTE)

    assert (signed_in, not_signed_in) == (True, False)
    asked = {"serverName": "elevenlabs", "detail": "toolsAndAuthOnly"}
    assert fake.requests == [(connections.MCP_STATUS_METHOD, asked)] * 2
    assert fake.configs[0] is not None
    assert set(fake.configs[0].config_overrides) >= {
        *setup.TELEMETRY_OFF,
        'mcp_servers.elevenlabs.url="https://example.test/mcp"',
    }
    assert CodexIntelligence().steering == "mid-turn"
