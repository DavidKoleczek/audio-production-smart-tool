"""Drives the Claude adapter with the SDK's client faked, so neither Claude Code nor an Anthropic account is needed."""

import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Callable
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("claude_agent_sdk")

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ContentBlock,
    Message,
    ModelUsage,
    ResultMessage,
    SessionKey,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from audio_production.intelligence import claude as adapter
from audio_production.intelligence.claude import ClaudeIntelligence, FolderSessionStore, account_sign_in
from audio_production.intelligence.schemas import AgentEvent, AgentRequest, McpServer
from audio_production.schemas import AudioProductionError
from audio_production.shared import config

SESSION = "fake-session"
MODEL = "claude-sonnet-5-5"
REMOTE = McpServer(name="elevenlabs", url="https://example.test/mcp", enabled_tools=["account_get_usage"])
LOCAL = McpServer(name="listen", command=["python", "-m", "listen"])


def model_usage(cost: float) -> ModelUsage:
    return {
        "inputTokens": 10,
        "outputTokens": 2,
        "cacheReadInputTokens": 3,
        "cacheCreationInputTokens": 4,
        "webSearchRequests": 0,
        "costUSD": cost,
        "contextWindow": 200000,
        "maxOutputTokens": 64000,
    }


def init() -> SystemMessage:
    return SystemMessage(subtype="init", data={"session_id": SESSION})


def echo(sent: dict[str, Any]) -> UserMessage:
    """The message as Claude Code replays it."""
    return UserMessage(content=sent["message"]["content"], uuid=sent["uuid"])


def assistant(*blocks: ContentBlock, parent: str | None = None) -> AssistantMessage:
    return AssistantMessage(content=list(blocks), model=MODEL, parent_tool_use_id=parent, session_id=SESSION)


def result(
    text: str | None = "done",
    is_error: bool = False,
    errors: list[str] | None = None,
    subtype: str = "success",
    total_cost_usd: float = 0.01,
) -> ResultMessage:
    return ResultMessage(
        subtype=subtype,
        duration_ms=1,
        duration_api_ms=1,
        is_error=is_error,
        num_turns=1,
        session_id=SESSION,
        total_cost_usd=total_cost_usd,
        usage={"input_tokens": 10, "output_tokens": 2, "cache_read_input_tokens": 3, "cache_creation_input_tokens": 4},
        result=text,
        model_usage={MODEL: model_usage(0.01)},
        errors=errors,
    )


class FakeClient:
    """Answers each sent message with the next script, whose messages the adapter reads on a later iteration."""

    def __init__(self, world: "FakeWorld", options: ClaudeAgentOptions) -> None:
        self._world = world
        self.options = options
        self._queue: asyncio.Queue[Message | None] = asyncio.Queue()
        # The SDK's own control channel, for requests it has no method for.
        self._query = SimpleNamespace(_send_control_request=self._control)

    def push(self, *messages: Message | None) -> None:
        for message in messages:
            self._queue.put_nowait(message)

    async def _control(self, request: dict[str, Any], timeout: float) -> dict[str, Any]:
        self._world.controls.append(request)
        answer = self._world.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def connect(self) -> None:
        self._world.calls.append("connect")
        if self._world.failure is not None:
            raise self._world.failure

    async def get_mcp_status(self) -> dict[str, Any]:
        servers = []
        for name, reports in self._world.servers.items():
            report = reports.pop(0) if len(reports) > 1 else reports[0]
            servers.append({"name": name} | report)
        return {"mcpServers": servers}

    async def query(self, prompt: AsyncIterable[dict[str, Any]]) -> None:
        async for sent in prompt:
            self._world.sent.append(sent)
            self._world.scripts.pop(0)(self, sent)

    async def receive_messages(self) -> AsyncIterator[Message]:
        while (message := await self._queue.get()) is not None:
            yield message

    async def interrupt(self) -> None:
        self._world.interrupted += 1

    async def disconnect(self) -> None:
        self._world.disconnected += 1

    async def get_server_info(self) -> dict[str, Any] | None:
        return {"account": self._world.account}

    async def __aenter__(self) -> "FakeClient":
        await self.connect()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.disconnect()


Script = Callable[[FakeClient, dict[str, Any]], None]


def answers(text: str) -> Script:
    return lambda client, sent: client.push(init(), echo(sent), assistant(TextBlock(text)), result(text))


def keeps_working(client: FakeClient, sent: dict[str, Any]) -> None:
    client.push(init(), echo(sent), assistant(TextBlock("Working.")))


class FakeWorld:
    """Stands in for ClaudeSDKClient and records what the adapter asked of it."""

    def __init__(self, *scripts: Script) -> None:
        self.scripts = list(scripts)
        self.options: list[ClaudeAgentOptions] = []
        self.sent: list[dict[str, Any]] = []
        self.calls: list[str] = []
        self.interrupted = 0
        self.disconnected = 0
        self.failure: Exception | None = None
        self.account: dict[str, Any] = {"apiKeySource": "ANTHROPIC_API_KEY", "tokenSource": "none"}
        # What each MCP server reports when asked, one after another by its name; the last one stays.
        self.servers: dict[str, list[dict[str, Any]]] = {}
        # What each control request gives, in turn.
        self.answers: list[dict[str, Any] | Exception] = []
        self.controls: list[dict[str, Any]] = []

    def client(self, options: ClaudeAgentOptions) -> FakeClient:
        self.options.append(options)
        return FakeClient(self, options)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakeWorld]:
    monkeypatch.setattr(adapter, "MCP_POLL_SECONDS", 0)
    # Whether this machine has Git Bash would otherwise decide the shell a run gets on Windows.
    monkeypatch.setattr(adapter, "git_bash", lambda: Path("C:/Program Files/Git/bin/bash.exe"))

    def install(*scripts: Script) -> FakeWorld:
        fake = FakeWorld(*scripts)
        monkeypatch.setattr(adapter, "ClaudeSDKClient", fake.client)
        return fake

    return install


def request(workspace: Path, **fields: Any) -> AgentRequest:
    fields = {"model": MODEL, "reasoning_effort": "high", "timeout_seconds": 60} | fields
    return AgentRequest(prompt="Do the work.", workspace=workspace, **fields)


async def collect(run: adapter.ClaudeRun) -> list[AgentEvent]:
    return [each async for each in run.events()]


async def until_message(run: adapter.ClaudeRun, text: str) -> None:
    async for each in run.events():
        if each.kind == "message" and each.text == text:
            return


def tools(*names: str) -> list[dict[str, str]]:
    return [{"name": name} for name in names]


async def test_a_run_gets_its_workspace_skills_and_mcp_servers_with_only_the_enabled_tools_shown(
    world: Callable[..., FakeWorld], tmp_path: Path
) -> None:
    skills, bin_directory, work = tmp_path / "skills", tmp_path / "bin", tmp_path / "work"
    (skills / "prompting").mkdir(parents=True)
    (skills / "prompting" / "SKILL.md").write_text("A skill.", encoding="utf-8")
    work.mkdir()
    fake = world(answers("done"), answers("again"))
    listed = tools("account_get_usage", "agents_create", "voices_list")
    fake.servers = {
        "elevenlabs": [{"status": "pending"}, {"status": "connected", "tools": listed}],
        "listen": [{"status": "connected", "tools": tools("listen")}],
    }
    sent = request(
        work,
        reasoning_effort="max",
        session_directory=tmp_path / "session",
        skill_directories=[skills],
        path_directories=[bin_directory],
        mcp_servers=[REMOTE, LOCAL],
    )

    first = await (await ClaudeIntelligence().start(sent)).result()
    second = await (await ClaudeIntelligence().start(sent)).result()

    assert (first.text, first.error, first.session_id, second.text) == ("done", None, SESSION, "again")
    # The first time, the server's tools are not yet known, so Claude Code starts again to hide those it lists.
    seeing_all, hiding, remembering = fake.options
    hidden = ["mcp__elevenlabs__agents_create", "mcp__elevenlabs__voices_list"]
    assert (seeing_all.disallowed_tools, hiding.disallowed_tools, remembering.disallowed_tools) == ([], hidden, hidden)
    assert fake.calls == ["connect"] * 3
    assert (fake.disconnected, fake.interrupted) == (3, 0)
    assert (config.state_directory() / "claude" / adapter.MCP_TOOLS_FILE).is_file()

    options = remembering
    assert options.cwd == work.resolve()
    assert options.model == MODEL
    assert options.tools == [*adapter.TOOLS, "Skill"]
    assert options.permission_mode == "bypassPermissions"
    assert options.effort == "max"
    assert options.thinking == {"type": "adaptive", "display": "summarized"}
    assert options.extra_args == {"replay-user-messages": None}
    assert options.max_buffer_size == adapter.MAX_MESSAGE_BYTES
    assert options.mcp_servers == {
        "elevenlabs": {"type": "http", "url": "https://example.test/mcp"},
        "listen": {"type": "stdio", "command": "python", "args": ["-m", "listen"]},
    }
    assert options.strict_mcp_config is False
    assert options.env == {**adapter.TELEMETRY_OFF, "PATH": options.env["PATH"]}
    assert options.env["PATH"].startswith(f"{bin_directory}{os.pathsep}")
    assert isinstance(options.session_store, FolderSessionStore)
    assert options.session_store.directory == tmp_path / "session"
    assert options.session_store_flush == "eager"
    assert (options.skills, options.setting_sources) == ("all", adapter.SETTING_SOURCES)
    [plugin] = options.plugins
    root = Path(plugin["path"])
    assert root.name == adapter.PLUGIN_NAME
    assert (root / "skills" / "prompting" / "SKILL.md").read_text(encoding="utf-8") == "A skill."
    assert [sent["message"]["content"] for sent in fake.sent] == ["Do the work.", "Do the work."]


async def test_claude_messages_become_agent_events_ending_in_one_terminal(
    world: Callable[..., FakeWorld], tmp_path: Path
) -> None:
    def script(client: FakeClient, sent: dict[str, Any]) -> None:
        client.push(
            init(),
            echo(sent),
            assistant(
                ThinkingBlock(thinking="Think.", signature="s"),
                ThinkingBlock(thinking="", signature="s"),
                TextBlock(""),
                TextBlock("Looking."),
                ToolUseBlock(id="call-1", name="Bash", input={"command": "echo hi"}),
            ),
            UserMessage(
                content=[ToolResultBlock(tool_use_id="call-1", content=[{"type": "text", "text": "x" * 2000}])]
            ),
            assistant(ToolUseBlock(id="call-2", name="Read", input={"file_path": "a.md"}), parent="task-1"),
            UserMessage(
                content=[ToolResultBlock(tool_use_id="call-2", content="no such file", is_error=True)],
                parent_tool_use_id="task-1",
            ),
            assistant(ToolUseBlock(id="call-3", name="mcp__elevenlabs__account_get_usage", input={})),
            UserMessage(content=[ToolResultBlock(tool_use_id="call-3", content='{"character_count": 260}')]),
            assistant(TextBlock("Done.")),
            result("Done."),
        )

    world(script)

    run = await ClaudeIntelligence().start(request(tmp_path))
    events = await collect(run)

    assert [each.kind for each in events] == [
        "reasoning",
        "message",
        "tool_call",
        "tool_result",
        "tool_call",
        "tool_result",
        "tool_call",
        "tool_result",
        "message",
        "usage",
        "terminal",
    ]
    reasoning, said, call, outcome, sub_call, sub_outcome, mcp_call, mcp_outcome, _, usage, terminal = events
    assert (reasoning.text, reasoning.data) == ("Think.", {})
    assert said.text == "Looking."
    assert call.text == 'Bash {"command": "echo hi"}'
    assert call.data == {"tool_call_id": "call-1", "tool_name": "Bash", "arguments": {"command": "echo hi"}}
    assert outcome.data == {"tool_call_id": "call-1", "tool_name": "Bash", "success": True, "result": "x" * 2000}
    assert sub_call.data["agent_id"] == "task-1"
    assert sub_outcome.data == {
        "tool_call_id": "call-2",
        "tool_name": "Read",
        "success": False,
        "result": "no such file",
        "agent_id": "task-1",
    }
    assert mcp_call.text == "account_get_usage {}"
    assert mcp_call.data == {
        "tool_call_id": "call-3",
        "tool_name": "account_get_usage",
        "server": "elevenlabs",
        "arguments": {},
    }
    assert (mcp_outcome.data["tool_name"], mcp_outcome.data["server"]) == ("account_get_usage", "elevenlabs")
    assert usage.data == {
        "model": MODEL,
        "input_tokens": 10,
        "fresh_input_tokens": 10,
        "output_tokens": 2,
        "cache_read_tokens": 3,
        "cache_write_tokens": 4,
        "cost": {"USD": 0.01},
        "model_usage": {MODEL: model_usage(0.01)},
    }
    assert (terminal.text, terminal.data["text"], terminal.data["session_id"]) == ("Done.", "Done.", SESSION)
    assert run.session_id == SESSION
    assert await collect(run) == events


async def test_steering_is_answered_in_the_same_run_even_after_an_early_result_and_not_after_its_end(
    world: Callable[..., FakeWorld], tmp_path: Path
) -> None:
    def late(client: FakeClient, sent: dict[str, Any]) -> None:
        client.push(
            result("DONE1"),
            init(),
            echo(sent),
            assistant(TextBlock("STEERED2")),
            result("STEERED2", total_cost_usd=0.03),
        )

    fake = world(keeps_working, late)

    run = await ClaudeIntelligence().start(request(tmp_path))
    await until_message(run, "Working.")
    await run.steer("Also say STEERED2.")
    answered = await run.result()
    events = await collect(run)

    assert answered.text == "STEERED2"
    assert [sent["message"]["content"] for sent in fake.sent] == ["Do the work.", "Also say STEERED2."]
    assert fake.sent[0]["uuid"] != fake.sent[1]["uuid"]
    costs = [each.data["cost"]["USD"] for each in events if each.kind == "usage"]
    assert costs == pytest.approx([0.01, 0.02])
    with pytest.raises(AudioProductionError, match="has ended") as late_steer:
        await run.steer("More.")
    assert SESSION in str(late_steer.value)


@pytest.mark.parametrize("stop", ["cancel", "timeout"])
async def test_a_stopped_run_interrupts_and_disconnects_so_the_session_can_be_resumed(
    world: Callable[..., FakeWorld], tmp_path: Path, stop: str
) -> None:
    fake = world(keeps_working)

    run = await ClaudeIntelligence().start(request(tmp_path, timeout_seconds=0.05 if stop == "timeout" else 60))
    if stop == "cancel":
        await until_message(run, "Working.")
        await run.cancel()
    stopped = await run.result()

    assert (stopped.cancelled, stopped.session_id) == (stop == "cancel", SESSION)
    if stop == "cancel":
        assert (stopped.error, stopped.text) == (None, "Working.")
    else:
        assert stopped.error is not None
        assert "0.05 seconds" in stopped.error
    assert (fake.interrupted, fake.disconnected) == (1, 1)
    assert (await collect(run))[-1].kind == "terminal"
    await run.cancel()
    assert fake.disconnected == 1


@pytest.mark.parametrize(
    ("report", "reason", "named"),
    [
        (
            {"status": "needs-auth"},
            "mcp-not-signed-in",
            "`claude mcp add --transport http elevenlabs https://example.test/mcp`, then `claude mcp login elevenlabs`",
        ),
        ({"status": "failed", "error": "Handshake failed."}, "mcp-not-connected", "Handshake failed."),
        ({"status": "disabled"}, "mcp-not-connected", "turned off"),
        ({"status": "pending"}, "mcp-not-connected", "did not all connect within"),
    ],
    ids=["not-signed-in", "failed", "disabled", "never-connects"],
)
async def test_a_run_whose_mcp_server_does_not_connect_fails_to_start_and_ends_claude_code(
    world: Callable[..., FakeWorld],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    report: dict[str, Any],
    reason: str,
    named: str,
) -> None:
    monkeypatch.setattr(adapter, "MCP_STARTUP_SECONDS", 0.05)
    fake = world()
    fake.servers = {"elevenlabs": [report]}

    with pytest.raises(AudioProductionError) as failure:
        await ClaudeIntelligence().start(request(tmp_path, mcp_servers=[REMOTE]))

    assert failure.value.reason == reason
    assert named in str(failure.value)
    assert (fake.sent, fake.disconnected) == ([], 1)


async def test_code_calls_an_mcp_server_s_tools_through_a_claude_code_that_is_sent_no_message(
    world: Callable[..., FakeWorld],
) -> None:
    fake = world()
    fake.servers = {"elevenlabs": [{"status": "pending"}, {"status": "connected", "tools": tools("account_get_usage")}]}
    fake.answers = [
        {"content": [{"type": "text", "text": '{"character_count": 260}'}]},
        {"content": [{"type": "text", "text": '{"error": "Flow \'X\' was not found."}'}], "isError": True},
        RuntimeError("Unsupported control request subtype: mcp_call"),
    ]

    async with adapter.mcp_connection(REMOTE) as call:
        used = await call("account_get_usage", {})
        with pytest.raises(AudioProductionError) as missing:
            await call("creative_get_flow", {"flow_id": "X"})
        with pytest.raises(AudioProductionError) as refused:
            await call("account_get_usage", {})
    fake.servers = {"elevenlabs": [{"status": "needs-auth"}]}
    with pytest.raises(AudioProductionError) as not_signed_in:
        async with adapter.mcp_connection(REMOTE):
            pass

    assert used == {"character_count": 260}
    assert (missing.value.reason, refused.value.reason) == ("mcp-call-failed", "mcp-call-failed")
    assert str(missing.value).endswith("failed: Flow 'X' was not found.")
    assert "Unsupported control request subtype" in str(refused.value)
    assert not_signed_in.value.reason == "mcp-not-signed-in"
    assert fake.controls[1] == {
        "subtype": "mcp_call",
        "server": "elevenlabs",
        "tool": "mcp__elevenlabs__creative_get_flow",
        "arguments": {"flow_id": "X"},
    }
    assert (fake.sent, fake.disconnected) == ([], 2)
    asked = fake.options[0]
    assert (asked.env, asked.tools, asked.strict_mcp_config) == (adapter.TELEMETRY_OFF, [], True)


@pytest.mark.parametrize(
    ("script", "error"),
    [
        (lambda client, sent: client.push(echo(sent), result("x", is_error=True, errors=["a", "b"])), "a; b"),
        (
            lambda client, sent: client.push(echo(sent), result("Issue with the model.", is_error=True)),
            "Issue with the model.",
        ),
        (
            lambda client, sent: client.push(echo(sent), result(None, is_error=True, subtype="error_max_turns")),
            "The run ended error_max_turns.",
        ),
        (
            lambda client, sent: client.push(init(), echo(sent), None),
            "RuntimeError: Claude Code ended the conversation without a result.",
        ),
    ],
    ids=["errors", "result", "subtype", "no-result"],
)
async def test_a_run_that_ends_in_error_reports_it_as_the_result_s_error(
    world: Callable[..., FakeWorld], tmp_path: Path, script: Script, error: str
) -> None:
    fake = world(script)

    run = await ClaudeIntelligence().start(request(tmp_path))
    ended = await run.result()

    assert ended.error == error
    assert (await collect(run))[-1].text == error
    assert fake.disconnected == 1
    with pytest.raises(AudioProductionError):
        await run.steer("More.")


async def test_a_request_claude_cannot_take_or_a_runtime_that_does_not_start_fails_the_start(
    world: Callable[..., FakeWorld], tmp_path: Path
) -> None:
    fake = world()
    with pytest.raises(AudioProductionError, match="'max'"):
        await ClaudeIntelligence().start(request(tmp_path, reasoning_effort="ultra"))
    assert fake.options == []

    fake.failure = RuntimeError("no runtime")
    with pytest.raises(AudioProductionError, match="The Claude Code runtime did not start") as failure:
        await ClaudeIntelligence().start(request(tmp_path))

    assert "no runtime" in str(failure.value)
    assert fake.disconnected == 1


@pytest.mark.parametrize(
    ("account", "how"),
    [
        (
            {"apiKeySource": "ANTHROPIC_API_KEY", "tokenSource": "none", "apiProvider": "firstParty"},
            "API key from ANTHROPIC_API_KEY",
        ),
        (
            {"apiKeySource": "/login managed key", "tokenSource": "none", "apiProvider": "firstParty"},
            "Anthropic Console account",
        ),
        ({"tokenSource": "claude.ai"}, "Token from claude.ai"),
        ({"email": "user@example.com", "subscriptionType": "unknown", "apiProvider": "firstParty"}, "Claude account"),
        ({"apiProvider": "bedrock"}, "Cloud provider bedrock"),
        ({"tokenSource": "none", "apiProvider": "firstParty"}, None),
        ({}, None),
    ],
    ids=["api-key", "console", "token", "claude-account", "cloud-provider", "none", "nothing"],
)
def test_how_the_account_is_signed_in_leaves_its_email_out(account: dict[str, Any], how: str | None) -> None:
    assert account_sign_in(account) == how


async def test_preflight_and_mcp_sign_in_ask_claude_code_with_telemetry_off_inside_a_running_loop(
    world: Callable[..., FakeWorld],
) -> None:
    fake = world()
    intelligence = ClaudeIntelligence()
    intelligence.preflight()
    intelligence.preflight()
    fake.servers = {"elevenlabs": [{"status": "pending"}, {"status": "connected"}]}
    signed_in = adapter.mcp_signed_in(REMOTE)
    fake.servers = {"elevenlabs": [{"status": "needs-auth"}]}
    not_signed_in = adapter.mcp_signed_in(REMOTE)
    fake.account = {"apiProvider": "firstParty", "tokenSource": "none"}

    with pytest.raises(AudioProductionError, match="ANTHROPIC_API_KEY"):
        ClaudeIntelligence().preflight()
    assert (signed_in, not_signed_in) == (True, False)
    account, asked, _, _ = fake.options
    assert (account.env, account.tools, account.mcp_servers) == (adapter.TELEMETRY_OFF, [], {})
    assert asked.mcp_servers == {"elevenlabs": {"type": "http", "url": "https://example.test/mcp"}}
    assert (asked.strict_mcp_config, asked.tools) == (True, [])
    assert (intelligence.steering, intelligence.implementation.startswith("claude-agent-sdk ")) == ("queued", True)


@pytest.mark.parametrize(
    ("git_bash", "shell"),
    [(Path("C:/Program Files/Git/bin/bash.exe"), "Bash"), (None, adapter.POWERSHELL_TOOL)],
    ids=["git-bash", "no-git-bash"],
)
async def test_on_windows_the_agent_runs_commands_in_git_bash_or_else_in_powershell(
    world: Callable[..., FakeWorld],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    git_bash: Path | None,
    shell: str,
) -> None:
    fake = world(answers("done"))
    monkeypatch.setattr(adapter.sys, "platform", "win32")
    monkeypatch.setattr(adapter, "git_bash", lambda: git_bash)

    await (await ClaudeIntelligence().start(request(tmp_path))).result()

    [options] = fake.options
    assert options.tools == [shell if tool == "Bash" else tool for tool in adapter.TOOLS]
    assert options.env.get("CLAUDE_CODE_USE_POWERSHELL_TOOL") == (None if shell == "Bash" else "1")
    assert options.env.items() >= adapter.TELEMETRY_OFF.items()


def test_git_bash_is_found_where_claude_code_looks_for_it_in_its_order(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    named, installed, beside = (
        tmp_path / "named" / "bash.exe",
        tmp_path / "Git/bin/bash.exe",
        tmp_path / "Git2/bin/bash.exe",
    )
    for path in (named, installed, beside):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"")
    git = tmp_path / "Git2" / "cmd" / "git.exe"
    monkeypatch.setattr(adapter, "GIT_BASH_INSTALLS", (tmp_path / "missing" / "bash.exe", installed))
    monkeypatch.setattr(adapter.shutil, "which", lambda name: str(git) if name == "git" else None)
    found = []

    monkeypatch.setenv("CLAUDE_CODE_GIT_BASH_PATH", str(named))
    found.append(adapter.git_bash())
    monkeypatch.setenv("CLAUDE_CODE_GIT_BASH_PATH", str(tmp_path / "named" / "git.exe"))
    found.append(adapter.git_bash())
    installed.unlink()
    found.append(adapter.git_bash())
    beside.unlink()
    found.append(adapter.git_bash())

    assert found == [named, installed, beside, None]


async def test_a_folder_session_store_keeps_transcripts_it_can_load_list_and_delete(tmp_path: Path) -> None:
    store = FolderSessionStore(tmp_path)
    main: SessionKey = {"project_key": "p", "session_id": SESSION}
    sub: SessionKey = {"project_key": "p", "session_id": SESSION, "subpath": "subagents/agent-1"}

    await store.append(main, [{"type": "user", "uuid": "u1"}])
    await store.append(main, [{"type": "assistant", "uuid": "a1"}])
    await store.append(sub, [{"type": "user", "uuid": "u2"}])

    assert await store.load(main) == [{"type": "user", "uuid": "u1"}, {"type": "assistant", "uuid": "a1"}]
    assert [entry["session_id"] for entry in await store.list_sessions("p")] == [SESSION]
    assert await store.list_subkeys(main) == ["subagents/agent-1"]
    await store.delete(main)
    assert await store.load(main) is None
    assert await store.load(sub) is None
