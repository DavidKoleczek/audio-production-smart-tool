"""Claude Agent SDK implementation of the intelligence interface."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from concurrent.futures import ThreadPoolExecutor
import contextlib
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from typing import Any
import uuid

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    McpServerConfig,
    McpServerStatus,
    Message,
    ResultMessage,
    SessionKey,
    SessionListSubkeysKey,
    SessionStore,
    SessionStoreEntry,
    SessionStoreListEntry,
    SessionSummaryEntry,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    fold_session_summary,
)
from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport

from audio_production.core.skill import DISTRIBUTION
from audio_production.intelligence.events import EventLog
from audio_production.intelligence.interface import (
    McpCall,
    agent_environment,
    mcp_answer,
    not_signed_in,
    state_directory,
)
from audio_production.intelligence.schemas import (
    AgentEvent,
    AgentEventKind,
    AgentRequest,
    AgentResult,
    McpServer,
    Steering,
)
from audio_production.schemas import AudioProductionError
from audio_production.shared.files import read_atomically, write_atomically

AUTHENTICATION_DOCUMENTATION = "https://code.claude.com/docs/en/agent-sdk/quickstart"
# What Claude Code reports as the API key's source once signed in with an Anthropic Console account.
CONSOLE_KEY_SOURCE = "/login managed key"
# Claude Code's own tools an agent gets, so AskUserQuestion is not among them: nobody answers a question while a run
# works. MCP servers, the request's and the person's own, come on top.
TOOLS = ["Read", "Glob", "Grep", "Bash", "WebSearch", "WebFetch", "Edit", "Write"]
# Claude Code runs Bash through Git Bash on Windows, and runs commands through this one in its place without it.
POWERSHELL_TOOL = "PowerShell"
# Where Claude Code looks for Git Bash, in its order, before it looks beside the git on PATH.
GIT_BASH_INSTALLS = (Path("C:/Program Files/Git/bin/bash.exe"), Path("C:/Program Files (x86)/Git/bin/bash.exe"))
GIT_BASH_NAMES = ("bash.exe", "sh.exe", "bash", "sh")
# Claude Code otherwise reports usage, errors, and other nonessential traffic to Anthropic.
TELEMETRY_OFF = {
    "DISABLE_TELEMETRY": "1",
    "DISABLE_ERROR_REPORTING": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}
# The plugin the request's skills are loaded as, so the agent sees them as `audio-production:<name>`.
PLUGIN_NAME = DISTRIBUTION
PLUGIN_HASH_LENGTH = 16
# Every source the CLI loads by default, which setting skills would narrow to the user's and the project's.
SETTING_SOURCES: list[Any] = ["user", "project", "local"]
# How long a stopping run waits for Claude Code to abort its tools before ending the process anyway.
INTERRUPT_SECONDS = 5
# A file the agent reads back can come as one base64 JSON line, well past the SDK's 1 MB default for a line.
MAX_MESSAGE_BYTES = 64 * 1024 * 1024
# How Claude Code names an MCP server's tool to the agent: this, the server's name, two underscores, and the tool's.
MCP_TOOL_PREFIX = "mcp__"
# How long a run waits for its MCP servers to connect before its first message, and how often it asks. A remote
# server connects in one or two seconds.
MCP_STARTUP_SECONDS = 60
MCP_POLL_SECONDS = 0.25
MCP_CALL_SECONDS = 60
# The tools each MCP server listed when Claude Code last connected to it, by the server's name.
MCP_TOOLS_FILE = "mcp-tools.json"


class ClaudeRun:
    """One agent in its own Claude Code process, driven in a background task from construction until it answers."""

    def __init__(self, client: ClaudeSDKClient, request: AgentRequest) -> None:
        self._client = client
        self._request = request
        self._log = EventLog()
        self._running: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._stopping = asyncio.Event()
        self._session_id: str | None = request.resume
        self._last_text = ""
        self._answered = False
        # User messages sent and not yet echoed back by Claude Code. A result ends the run only when there are none,
        # since a steering message that arrives late in a turn starts another one.
        self._unechoed: set[str] = set()
        # Claude Code reports the cost of its whole process on each result, and each result's tokens alone.
        self._cost_reported = 0.0
        self._tool_names: dict[str, str] = {}
        self._messages = aiter(client.receive_messages())
        self._task = asyncio.create_task(self._drive())

    @property
    def session_id(self) -> str | None:
        return self._session_id

    async def running(self) -> None:
        """Return once the first prompt is sent, or once the run ended trying."""
        await self._running

    def events(self) -> AsyncIterator[AgentEvent]:
        return self._log.replay()

    async def steer(self, message: str) -> None:
        if self._answered or self._task.done():
            raise AudioProductionError(
                "The agent run has ended, so the steering message was not delivered. Start a new run with "
                f"resume={self._session_id!r} and the message as its prompt."
            )
        try:
            await self._send(message)
        except Exception as error:
            raise AudioProductionError(
                f"The steering message was not delivered: {type(error).__name__}: {error} Send it again, or cancel "
                "the run and resume its session with the message as the prompt."
            ) from error

    async def cancel(self) -> None:
        if self._task.done():
            return
        self._stopping.set()
        await asyncio.wait([self._task])

    async def result(self) -> AgentResult:
        return await asyncio.shield(self._task)

    async def _drive(self) -> AgentResult:
        timeout = self._request.timeout_seconds
        stopping = asyncio.create_task(self._stopping.wait())
        turns: asyncio.Task[AgentResult] | None = None
        try:
            async with asyncio.timeout(timeout):
                turns = asyncio.create_task(self._turns())
                await asyncio.wait([turns, stopping], return_when=asyncio.FIRST_COMPLETED)
            result = turns.result() if turns.done() else self._cancelled()
        except TimeoutError:
            result = AgentResult(
                text=self._last_text,
                error=f"The agent did not finish within {timeout} seconds; resume session {self._session_id} to go on.",
                session_id=self._session_id,
            )
        except Exception as error:  # an SDK or runtime failure is the caller's data, not a crash
            result = AgentResult(error=f"{type(error).__name__}: {error}", session_id=self._session_id)
        finally:
            stopping.cancel()
            if turns is not None and not turns.done():
                turns.cancel()
                await asyncio.wait([turns])
            if not self._running.done():
                self._running.set_result(None)
            await self._close(interrupt=not self._answered)
        self._emit("terminal", result.error or result.text, result.model_dump(mode="json"))
        return result

    async def _turns(self) -> AgentResult:
        await self._send(self._request.prompt)
        if not self._running.done():
            self._running.set_result(None)
        answer = await self._answer()
        self._answered = True
        if answer.is_error:
            return AgentResult(text=self._last_text, error=describe(answer), session_id=self._session_id)
        return AgentResult(text=answer.result or "", session_id=self._session_id)

    async def _answer(self) -> ResultMessage:
        """Read messages until a result that answers every message sent so far."""
        while True:
            message = await anext(self._messages, None)
            if message is None:
                raise RuntimeError("Claude Code ended the conversation without a result.")
            self._note(message)
            if isinstance(message, ResultMessage) and not self._unechoed:
                return message

    async def _send(self, text: str) -> None:
        # Claude Code echoes a user message under the uuid it was sent with, which is how the run sees it taken.
        identifier = str(uuid.uuid4())
        self._unechoed.add(identifier)
        message = {
            "type": "user",
            "uuid": identifier,
            "message": {"role": "user", "content": text},
            "parent_tool_use_id": None,
        }
        try:
            await self._client.query(_one(message))
        except Exception:
            self._unechoed.discard(identifier)
            raise

    async def _close(self, interrupt: bool) -> None:
        """End the Claude Code process; an unfinished run first has it abort its tools, so none outlive it."""
        if interrupt:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._client.interrupt(), INTERRUPT_SECONDS)
        with contextlib.suppress(Exception):
            await self._client.disconnect()

    def _cancelled(self) -> AgentResult:
        return AgentResult(text=self._last_text, cancelled=True, session_id=self._session_id)

    def _note(self, message: Message) -> None:
        match message:
            case SystemMessage() as system:
                session_id = system.data.get("session_id")
                if isinstance(session_id, str):
                    self._session_id = session_id
            case AssistantMessage() as assistant:
                if assistant.session_id is not None:
                    self._session_id = assistant.session_id
                self._note_assistant(assistant)
            case UserMessage() as user:
                if user.uuid is not None:
                    self._unechoed.discard(user.uuid)
                self._note_user(user)
            case ResultMessage() as answer:
                self._session_id = answer.session_id
                self._note_usage(answer)

    def _note_assistant(self, message: AssistantMessage) -> None:
        agent = _agent(message.parent_tool_use_id)
        texts: list[str] = []
        for block in message.content:
            match block:
                case TextBlock(text=text) if text.strip():
                    texts.append(text)
                    self._emit("message", text, agent)
                case ThinkingBlock(thinking=thinking) if thinking.strip():
                    self._emit("reasoning", thinking, agent)
                case ToolUseBlock(id=call_id, name=name, input=arguments):
                    self._tool_names[call_id] = name
                    tool = _tool(name)
                    self._emit(
                        "tool_call",
                        f"{tool['tool_name']} {json.dumps(arguments, default=str)}".strip(),
                        {"tool_call_id": call_id, **tool, "arguments": arguments, **agent},
                    )
        if texts and message.parent_tool_use_id is None:
            self._last_text = "\n\n".join(texts)

    def _note_user(self, message: UserMessage) -> None:
        if isinstance(message.content, str):
            return
        agent = _agent(message.parent_tool_use_id)
        for block in message.content:
            if isinstance(block, ToolResultBlock):
                content = tool_result_text(block.content)
                self._emit(
                    "tool_result",
                    content,
                    {
                        "tool_call_id": block.tool_use_id,
                        **_tool(self._tool_names.get(block.tool_use_id, "")),
                        "success": not block.is_error,
                        "result": content,
                        **agent,
                    },
                )

    def _note_usage(self, message: ResultMessage) -> None:
        usage = message.usage or {}
        model_usage = message.model_usage or {}
        model = self._request.model
        cost: dict[str, float] | None = None
        if message.total_cost_usd is not None:
            cost = {"USD": message.total_cost_usd - self._cost_reported}
            self._cost_reported = message.total_cost_usd
        if model_usage and model not in model_usage:
            model = next(iter(model_usage))
        self._emit(
            "usage",
            "",
            {
                "model": model,
                "input_tokens": usage.get("input_tokens"),
                # Anthropic counts cache reads and writes apart from input_tokens.
                "fresh_input_tokens": usage.get("input_tokens"),
                "output_tokens": usage.get("output_tokens"),
                "cache_read_tokens": usage.get("cache_read_input_tokens"),
                "cache_write_tokens": usage.get("cache_creation_input_tokens"),
                "cost": cost,
                "model_usage": dict(model_usage),
            },
        )

    def _emit(self, kind: AgentEventKind, text: str, data: dict[str, Any]) -> None:
        self._log.emit(AgentEvent(kind=kind, text=text, data=data))


class FolderSessionStore(SessionStore):
    """A copy of every transcript of a session in one directory, from which the session can also be resumed."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    async def append(self, key: SessionKey, entries: list[SessionStoreEntry]) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as transcript:
            transcript.writelines(json.dumps(entry) + "\n" for entry in entries)

    async def load(self, key: SessionKey) -> list[SessionStoreEntry] | None:
        path = self._path(key)
        if not path.is_file():
            return None
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]

    async def list_sessions(self, project_key: str) -> list[SessionStoreListEntry]:
        return [
            {"session_id": path.stem, "mtime": path.stat().st_mtime_ns // 1_000_000}
            for path in sorted(self.directory.glob("*.jsonl"))
        ]

    async def list_session_summaries(self, project_key: str) -> list[SessionSummaryEntry]:
        summaries: list[SessionSummaryEntry] = []
        for session in await self.list_sessions(project_key):
            key: SessionKey = {"project_key": project_key, "session_id": session["session_id"]}
            summary = fold_session_summary(None, key, await self.load(key) or [])
            summary["mtime"] = session["mtime"]
            summaries.append(summary)
        return summaries

    async def delete(self, key: SessionKey) -> None:
        self._path(key).unlink(missing_ok=True)
        if not key.get("subpath"):
            shutil.rmtree(self.directory / key["session_id"], ignore_errors=True)

    async def list_subkeys(self, key: SessionListSubkeysKey) -> list[str]:
        folder = self.directory / key["session_id"]
        return sorted(path.relative_to(folder).with_suffix("").as_posix() for path in folder.rglob("*.jsonl"))

    def _path(self, key: SessionKey) -> Path:
        # The directory belongs to one run's session, so the project key Claude Code scopes sessions by is left out.
        subpath = key.get("subpath")
        if subpath:
            return self.directory / key["session_id"] / f"{subpath}.jsonl"
        return self.directory / f"{key['session_id']}.jsonl"


class ClaudeIntelligence:
    """Runs agents through the Claude Code runtime the SDK bundles, with the user's Claude Code settings."""

    def __init__(self) -> None:
        self.implementation = f"claude-agent-sdk {version('claude-agent-sdk')}"
        self.steering: Steering = "queued"
        self._signed_in = False

    def preflight(self) -> None:
        if self._signed_in:
            return
        signed_in_with()
        self._signed_in = True

    async def start(self, request: AgentRequest) -> ClaudeRun:
        run = ClaudeRun(await connect(request), request)
        await run.running()
        return run


async def connect(request: AgentRequest) -> ClaudeSDKClient:
    """Claude Code for the request, with each of its MCP servers connected and only the tools a server enables shown.

    Claude Code hides tools only as it starts, and a server lists its tools only once connected, so each server's
    tools are remembered from the last time. When a server lists tools it did not have then, Claude Code starts once
    more, hiding them too.
    """
    known = remembered_tools(request.mcp_servers)
    client, listed = await _connected(request, known)
    if all(listed[name] <= known[name] for name in known):
        return client
    remember_tools(request.mcp_servers, listed)
    with contextlib.suppress(Exception):
        await client.disconnect()
    client, _ = await _connected(request, listed)
    return client


async def _connected(request: AgentRequest, known: dict[str, set[str]]) -> tuple[ClaudeSDKClient, dict[str, set[str]]]:
    client = ClaudeSDKClient(options=claude_options(request, known))
    try:
        await client.connect()
        return client, await connected_tools(client, request.mcp_servers)
    except Exception as error:
        with contextlib.suppress(Exception):
            await client.disconnect()
        if isinstance(error, AudioProductionError):
            raise
        raise _unavailable(error) from error


async def connected_tools(client: ClaudeSDKClient, servers: list[McpServer]) -> dict[str, set[str]]:
    """Every tool each server lists, by the server's name, once all are connected; raises naming what to do when one
    will not connect."""
    names = {server.name for server in servers}
    try:
        async with asyncio.timeout(MCP_STARTUP_SECONDS):
            while True:
                statuses = {status["name"]: status for status in (await client.get_mcp_status())["mcpServers"]}
                if all(name in statuses and statuses[name]["status"] != "pending" for name in names):
                    break
                await asyncio.sleep(MCP_POLL_SECONDS)
    except TimeoutError:
        raise AudioProductionError(
            f"The MCP servers {', '.join(sorted(names))} did not all connect within {MCP_STARTUP_SECONDS} seconds. Try "
            "again, and check the network when it happens again.",
            "mcp-not-connected",
        ) from None
    return {server.name: _tools(server, statuses[server.name]) for server in servers}


def _tools(server: McpServer, status: McpServerStatus) -> set[str]:
    match status["status"]:
        case "connected":
            return {tool["name"] for tool in status.get("tools") or []}
        case "needs-auth":
            raise not_signed_in("claude", server)
        case "disabled":
            raise AudioProductionError(
                f"The MCP server {server.name} is turned off in Claude Code's settings. Turn it on with `/mcp` in "
                "Claude Code, then try again.",
                "mcp-not-connected",
            )
        case failed:
            raise AudioProductionError(
                f"The MCP server {server.name} did not connect ({failed}): "
                f"{status.get('error') or 'Claude Code gave no reason.'}",
                "mcp-not-connected",
            )


def remembered_tools(servers: list[McpServer]) -> dict[str, set[str]]:
    """The tools each server that hides some listed when Claude Code last connected to it, by the server's name."""
    path = state_directory("claude") / MCP_TOOLS_FILE
    kept: dict[str, Any] = json.loads(read_atomically(path)) if path.is_file() else {}
    remembered: dict[str, set[str]] = {}
    for server in servers:
        if server.enabled_tools is None:
            continue
        entry = kept.get(server.name) or {}
        remembered[server.name] = set(entry.get("tools") or []) if entry.get("source") == _source(server) else set()
    return remembered


def remember_tools(servers: list[McpServer], listed: dict[str, set[str]]) -> None:
    path = state_directory("claude") / MCP_TOOLS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    kept: dict[str, Any] = json.loads(read_atomically(path)) if path.is_file() else {}
    for server in servers:
        if server.enabled_tools is not None:
            kept[server.name] = {"source": _source(server), "tools": sorted(listed[server.name])}
    write_atomically(path, json.dumps(kept, indent=2))


def _source(server: McpServer) -> str | list[str]:
    return server.url if server.url is not None else server.command


def signed_in_with() -> str:
    """How Claude Code is signed in, such as with an API key; raises naming what to configure when it has no
    credentials, or why it did not start."""
    try:
        # Its own thread and event loop, since a caller may already be running one.
        with ThreadPoolExecutor(max_workers=1) as pool:
            account = pool.submit(asyncio.run, _account()).result()
    except Exception as error:  # whatever stops the runtime from starting, the remedy is the same
        raise _unavailable(error) from error
    how = account_sign_in(account)
    if how is None:
        raise AudioProductionError(
            "The Claude Agent SDK has no credentials. Set ANTHROPIC_API_KEY to a Claude Console API key, or set "
            "CLAUDE_CODE_USE_BEDROCK, CLAUDE_CODE_USE_ANTHROPIC_AWS, CLAUDE_CODE_USE_VERTEX, or "
            f"CLAUDE_CODE_USE_FOUNDRY to 1 with that cloud's credentials, as {AUTHENTICATION_DOCUMENTATION} "
            "describes."
        )
    return how


def mcp_signed_in(server: McpServer) -> bool:
    """Whether Claude Code has a sign-in for the remote MCP server, kept by its name and URL."""
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            status = pool.submit(asyncio.run, _server_status(server)).result()
    except Exception as error:
        raise _unavailable(error) from error
    return status != "needs-auth"


def sign_in_to_mcp(server: McpServer) -> None:
    """Sign Claude Code in to the remote MCP server, in this process's terminal and the person's browser."""
    # The SDK has no function for where the runtime it comes with is.
    runtime = SubprocessCLITransport(prompt="", options=ClaudeAgentOptions())._find_cli()
    # Claude Code signs in only to a server in its settings. One added there for a directory of the tool's own
    # leaves the person's as they are, and stays there, so adding it again is refused and changes nothing.
    directory = state_directory("claude")
    directory.mkdir(parents=True, exist_ok=True)
    environment = {**os.environ, **TELEMETRY_OFF}
    add = [runtime, "mcp", "add", "--transport", "http", server.name, str(server.url)]
    subprocess.run(add, cwd=directory, env=environment, stdin=subprocess.DEVNULL, capture_output=True, check=False)
    subprocess.run([runtime, "mcp", "login", server.name], cwd=directory, env=environment, check=False)


@contextlib.asynccontextmanager
async def mcp_connection(server: McpServer) -> AsyncGenerator[McpCall]:
    """The MCP server's tools, for code to call through a Claude Code process of its own, which is sent no message."""
    async with contextlib.AsyncExitStack() as stack:
        try:
            client = await stack.enter_async_context(ClaudeSDKClient(options=_only(server)))
        except Exception as error:
            raise _unavailable(error) from error
        await connected_tools(client, [server])

        async def call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
            request = {
                "subtype": "mcp_call",
                "server": server.name,
                "tool": f"{MCP_TOOL_PREFIX}{server.name}__{tool}",
                "arguments": arguments,
            }
            try:
                if client._query is None:
                    raise RuntimeError("Claude Code is not running.")
                # The SDK has no method for it, so it goes through the control channel the SDK keeps.
                response = await client._query._send_control_request(request, timeout=MCP_CALL_SECONDS)
            except Exception as error:
                return mcp_answer(server, tool, str(error), failed=True)
            failed = response.get("isError") is True
            return mcp_answer(server, tool, tool_result_text(response.get("content")), failed)

        yield call


def git_bash() -> Path | None:
    """The Git Bash Claude Code runs Bash with on Windows, found as it finds it, or None when it would find none."""
    named = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if named and Path(named).name.lower() in GIT_BASH_NAMES and Path(named).exists():
        return Path(named)
    for install in GIT_BASH_INSTALLS:
        if install.exists():
            return install
    git = shutil.which("git")
    if git is not None and (beside := Path(git).parents[1] / "bin" / "bash.exe").exists():
        return beside
    return None


def claude_options(request: AgentRequest, known: dict[str, set[str]]) -> ClaudeAgentOptions:
    """The options one run's Claude Code process starts with, hiding the `known` tools each server does not enable."""
    effort = request.reasoning_effort
    if effort in ("ultra", "persistent"):
        raise AudioProductionError(
            f"Claude models do not take {effort!r} reasoning effort. Pass --reasoning-effort max "
            f"(reasoning_effort='max'), or pick a Codex model that takes {effort!r}."
        )
    tools = [*TOOLS, "Skill"] if request.skill_directories else list(TOOLS)
    environment = {**agent_environment(request), **TELEMETRY_OFF}
    if sys.platform == "win32" and git_bash() is None:
        # Through the SDK, Claude Code offers PowerShell only once it is both named and switched on.
        tools = [POWERSHELL_TOOL if tool == "Bash" else tool for tool in tools]
        environment["CLAUDE_CODE_USE_POWERSHELL_TOOL"] = "1"
    hidden = [
        f"{MCP_TOOL_PREFIX}{server.name}__{tool}"
        for server in request.mcp_servers
        if server.enabled_tools is not None
        for tool in sorted(known.get(server.name, set()) - set(server.enabled_tools))
    ]
    # The shell is not sandboxed to the workspace; the caller's prompt bounds the agent and the caller validates
    # before anything the agent wrote is kept.
    options = ClaudeAgentOptions(
        cwd=request.workspace.resolve(),
        model=request.model,
        tools=tools,
        permission_mode="bypassPermissions",
        effort=effort,
        # Newer models leave their reasoning out unless asked; its summary is what the events show of it.
        thinking={"type": "adaptive", "display": "summarized"},
        resume=request.resume,
        extra_args={"replay-user-messages": None},
        max_buffer_size=MAX_MESSAGE_BYTES,
        env=environment,
        mcp_servers={server.name: mcp_config(server) for server in request.mcp_servers},
        # A denied tool is left out of what the agent is told it has, not only refused.
        disallowed_tools=hidden,
    )
    if request.session_directory is not None:
        options.session_store = FolderSessionStore(request.session_directory)
        options.session_store_flush = "eager"
    if request.skill_directories:
        options.plugins = [{"type": "local", "path": str(skills_plugin(request.skill_directories))}]
        options.skills = "all"
        options.setting_sources = SETTING_SOURCES
    return options


def mcp_config(server: McpServer) -> McpServerConfig:
    """The server as Claude Code takes it. One of the same name in the person's settings gives way to it."""
    if server.url is not None:
        return {"type": "http", "url": server.url}
    return {"type": "stdio", "command": server.command[0], "args": server.command[1:]}


def skills_plugin(skill_directories: list[Path]) -> Path:
    """A local plugin holding a copy of every skill in the directories, since Claude Code loads skills only from plugins.

    Named by the skills' content, so a written plugin never changes and runs at once can share it. Of two skills with
    one name, the one in the earlier directory is kept.
    """
    skills: dict[str, Path] = {}
    for directory in skill_directories:
        for found in sorted(directory.glob("*/SKILL.md")):
            skills.setdefault(found.parent.name, found.parent)
    digest = hashlib.sha256()
    for name, folder in sorted(skills.items()):
        digest.update(f"{name}\0".encode())
        for path in sorted(each for each in folder.rglob("*") if each.is_file()):
            digest.update(f"{path.relative_to(folder).as_posix()}\0".encode())
            digest.update(path.read_bytes())
    root = scratch_directory() / "plugins" / digest.hexdigest()[:PLUGIN_HASH_LENGTH]
    plugin = root / PLUGIN_NAME
    if plugin.is_dir():
        return plugin
    # Written aside and renamed, so a run never loads half a plugin.
    partial = root.with_name(f"{root.name}.{secrets.token_hex(3)}.tmp")
    for name, folder in skills.items():
        shutil.copytree(folder, partial / PLUGIN_NAME / "skills" / name)
    (partial / PLUGIN_NAME / "skills").mkdir(parents=True, exist_ok=True)
    try:
        partial.rename(root)
    except OSError:
        # Another run wrote the same plugin first.
        shutil.rmtree(partial, ignore_errors=True)
        if not plugin.is_dir():
            raise
    return plugin


def describe(result: ResultMessage) -> str:
    """Why a run that ended in error failed, in the runtime's own words where it gave any."""
    return "; ".join(result.errors or []) or result.result or f"The run ended {result.subtype}."


def tool_result_text(content: str | list[dict[str, Any]] | None) -> str:
    if isinstance(content, str):
        return content
    if content is None:
        return ""
    return "\n".join(part["text"] for part in content if isinstance(part.get("text"), str))


def account_sign_in(account: dict[str, Any]) -> str | None:
    """How the account Claude Code resolved at startup makes requests, or None when it cannot.

    Only how: the account's email and organization are left out.
    """
    # A cloud provider authenticates with that cloud's credentials and reports no Anthropic key or token.
    provider = account.get("apiProvider", "firstParty")
    if provider != "firstParty":
        return f"Cloud provider {provider}"
    # A Claude account signed in through Claude Code itself reports neither a key nor a token source.
    if account.get("subscriptionType"):
        return "Claude account"
    source = account.get("apiKeySource")
    if source == CONSOLE_KEY_SOURCE:
        return "Anthropic Console account"
    if source:
        return f"API key from {source}"
    token = account.get("tokenSource", "none")
    return None if token == "none" else f"Token from {token}"


def scratch_directory() -> Path:
    """Where Claude Code is asked about itself, and where the skills it loads are kept, apart from any workspace."""
    return state_directory("claude")


def _tool(name: str) -> dict[str, str]:
    """A tool as the events name it: an MCP server's by the server and the tool's own name, any other as it is."""
    server, separator, tool = name.removeprefix(MCP_TOOL_PREFIX).partition("__")
    if name.startswith(MCP_TOOL_PREFIX) and separator:
        return {"tool_name": tool, "server": server}
    return {"tool_name": name}


def _agent(parent_tool_use_id: str | None) -> dict[str, Any]:
    return {} if parent_tool_use_id is None else {"agent_id": parent_tool_use_id}


def _unavailable(error: Exception) -> AudioProductionError:
    return AudioProductionError(
        f"The Claude Code runtime did not start: {type(error).__name__}: {error} Check that ~/.claude/settings.json "
        "is valid, and reinstall audio-production with the [claude] extra, which brings the runtime."
    )


async def _one(message: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
    yield message


async def _account() -> dict[str, Any]:
    directory = scratch_directory()
    directory.mkdir(parents=True, exist_ok=True)
    options = ClaudeAgentOptions(cwd=directory, tools=[], env=dict(TELEMETRY_OFF))
    async with ClaudeSDKClient(options=options) as client:
        info = await client.get_server_info()
    return (info or {}).get("account") or {}


def _only(server: McpServer) -> ClaudeAgentOptions:
    """Options for a Claude Code process that is only asked about, or for, the MCP server."""
    directory = scratch_directory()
    directory.mkdir(parents=True, exist_ok=True)
    return ClaudeAgentOptions(
        cwd=directory,
        tools=[],
        env=dict(TELEMETRY_OFF),
        max_buffer_size=MAX_MESSAGE_BYTES,
        mcp_servers={server.name: mcp_config(server)},
        # Only this server, so the person's own are not started to answer.
        strict_mcp_config=True,
    )


async def _server_status(server: McpServer) -> str:
    status = "pending"
    async with ClaudeSDKClient(options=_only(server)) as client, asyncio.timeout(MCP_STARTUP_SECONDS):
        while status == "pending":
            await asyncio.sleep(MCP_POLL_SECONDS)
            statuses = (await client.get_mcp_status())["mcpServers"]
            status = next((each["status"] for each in statuses if each["name"] == server.name), "pending")
    return status
