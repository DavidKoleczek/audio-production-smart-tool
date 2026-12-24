"""OpenAI Codex SDK implementation of the intelligence interface."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from concurrent.futures import ThreadPoolExecutor
import contextlib
from datetime import UTC, datetime
from importlib.metadata import version
import json
import shutil
import subprocess
from typing import Any

from codex_cli_bin import bundled_codex_path
from openai_codex import (
    ApprovalMode,
    AsyncCodex,
    AsyncThread,
    AsyncTurnHandle,
    CodexConfig,
    InvalidRequestError,
    Sandbox,
)
from openai_codex.generated.v2_all import (
    ListMcpServerStatusResponse,
    McpAuthStatus,
    McpServerConnectionStatus,
    McpServerStatus,
    McpServerToolCallResponse,
    SkillsExtraRootsSetResponse,
)
from openai_codex.models import Notification, UnknownNotification
from openai_codex.types import (
    GetAccountResponse,
    ReasoningEffort,
    ReasoningSummary,
    TurnCompletedNotification,
    TurnStatus,
)

from audio_production.intelligence.events import EventLog, fresh_input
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

SIGN_IN_DOCUMENTATION = "https://developers.openai.com/codex/auth"
# How each kind of account Codex reports makes requests; a ChatGPT account's email is left out.
ACCOUNT_KINDS = {"chatgpt": "ChatGPT", "apiKey": "API key", "amazonBedrock": "Amazon Bedrock", "gcp": "Google Cloud"}
TELEMETRY_OFF = ("analytics.enabled=false", 'otel.metrics_exporter="none"', "feedback.enabled=false")
THREAD_CONFIG: dict[str, Any] = {
    # Without it the runtime leaves reasoning summaries out, and they are what the activity shows of reasoning.
    "model_reasoning_summary": "detailed",
    # Nobody answers a question while a run works, so its agent is not offered the tool for asking one. Codex only
    # takes it in Plan mode, but still lists it in the Default mode runs use.
    "tools.experimental_request_user_input.enabled": False,
}
# How long a stopping run waits for Codex to end its turn, and then for the turn's last notifications.
DRAIN_SECONDS = 30
SUMMARY = ReasoningSummary.model_validate("detailed")
SKILL_ROOTS_METHOD = "skills/extraRoots/set"
# A run given skills of its own goes without the ones bundled with Codex, which point at tools the run is not about.
NO_BUNDLED_SKILLS = ("skills.bundled.enabled=false",)
MCP_STATUS_METHOD = "mcpServerStatus/list"
MCP_CALL_METHOD = "mcpServer/tool/call"
MCP_CALL_SECONDS = 60
# How long a run waits for its MCP servers to connect before its first turn, and how often it asks. A remote server
# connects in two or three seconds.
MCP_STARTUP_SECONDS = 60
MCP_POLL_SECONDS = 0.25
MCP_WAITING = (None, McpServerConnectionStatus.not_started, McpServerConnectionStatus.starting)
# The items that are a call to a tool, rather than words, reasoning, or the turn's own bookkeeping.
TOOL_ITEMS = frozenset(
    {
        "commandExecution",
        "fileChange",
        "imageView",
        "webSearch",
        "mcpToolCall",
        "dynamicToolCall",
        "collabAgentToolCall",
        "imageGeneration",
    }
)
# The items whose tool is named by the call rather than by the item.
NAMED_BY_TOOL = frozenset({"mcpToolCall", "dynamicToolCall", "collabAgentToolCall"})
# What a call's item carries beside what the agent called it with.
CALL_RESULT_FIELDS = frozenset(
    {
        "id",
        "type",
        "status",
        "aggregatedOutput",
        "exitCode",
        "durationMs",
        "processId",
        "source",
        "result",
        "results",
        "error",
        "contentItems",
        "success",
        "agentsStates",
    }
)
FAILED_STATUSES = ("failed", "declined")


class CodexRun:
    """One agent in its own Codex runtime, driven in a background task from construction until its last turn ends."""

    def __init__(self, request: AgentRequest) -> None:
        self._request = request
        self._log = EventLog()
        self._session_id: str | None = request.resume
        self._thread: AsyncThread | None = None
        self._turn: AsyncTurnHandle | None = None
        # Steering that arrived as a turn ended, which goes on in a turn of its own.
        self._pending: list[str] = []
        self._text = ""
        self._total_tokens: int | None = None
        self._answered = False
        self._halting = False
        self._began = asyncio.Event()
        self._stopping = asyncio.Event()
        self.unavailable: AudioProductionError | None = None
        self._task = asyncio.create_task(self._drive())

    @property
    def session_id(self) -> str | None:
        return self._session_id

    async def running(self) -> None:
        """Return once the first turn is sent, or once the run ended trying."""
        await self._began.wait()

    def events(self) -> AsyncIterator[AgentEvent]:
        return self._log.replay()

    async def steer(self, message: str) -> None:
        if self._answered or self._task.done() or self._turn is None:
            raise self._ended()
        try:
            await self._turn.steer(message)
        except InvalidRequestError:
            # The turn ended as the message went out; unless the run did too, it goes on in a turn of its own.
            if self._answered or self._task.done():
                raise self._ended() from None
            self._pending.append(message)
        except Exception as error:
            raise AudioProductionError(
                f"The steering message was not delivered: {type(error).__name__}: {error} Send it again, or cancel "
                "the run and resume its session with the message as the prompt."
            ) from error

    async def cancel(self) -> None:
        self._stopping.set()
        await asyncio.wait([self._task])

    async def result(self) -> AgentResult:
        return await asyncio.shield(self._task)

    async def _drive(self) -> AgentResult:
        result: AgentResult | None = None
        try:
            # Opened and closed in this one task, since closing the runtime ends what its turns started.
            async with AsyncCodex(codex_config(self._request)) as codex:
                result = await self._run(codex)
        except Exception as error:
            if result is None:
                self.unavailable = error if isinstance(error, AudioProductionError) else _unavailable(error)
                result = AgentResult(error=str(self.unavailable), session_id=self._session_id)
        finally:
            self._began.set()
        self._emit("terminal", result.error or result.text, result.model_dump(mode="json"))
        return result

    async def _run(self, codex: AsyncCodex) -> AgentResult:
        timeout = self._request.timeout_seconds
        stopping = asyncio.create_task(self._stopping.wait())
        reading: asyncio.Task[AgentResult] | None = None
        try:
            async with asyncio.timeout(timeout):
                await self._open(codex)
                self._began.set()
                reading = asyncio.create_task(self._turns())
                await asyncio.wait([reading, stopping], return_when=asyncio.FIRST_COMPLETED)
            if self._stopping.is_set():
                await self._halt(reading)
                return AgentResult(text=self._text, cancelled=True, session_id=self._session_id)
            return reading.result()
        except TimeoutError:
            await self._halt(reading)
            return AgentResult(
                text=self._text,
                error=f"The agent did not finish within {timeout} seconds; resume session {self._session_id} to go on.",
                session_id=self._session_id,
            )
        except AudioProductionError:
            # What keeps the first turn from starting, such as an MCP server that is not signed in, fails the start.
            raise
        except Exception as error:  # an SDK or runtime failure is the caller's data, not a crash
            return AgentResult(text=self._text, error=f"{type(error).__name__}: {error}", session_id=self._session_id)
        finally:
            stopping.cancel()
            if reading is not None and not reading.done():
                reading.cancel()

    async def _open(self, codex: AsyncCodex) -> None:
        request = self._request
        cwd = request.workspace.resolve()
        options: dict[str, Any] = {
            "cwd": str(cwd),
            "model": request.model,
            # The shell and file tools are not sandboxed to the workspace; the caller's prompt bounds the agent and
            # the caller validates before anything the agent wrote is kept. Nothing asks for approval, as no one is
            # there to give it.
            "sandbox": Sandbox.full_access,
            "approval_mode": ApprovalMode.deny_all,
            # Otherwise a thread in an untrusted project records it as trusted in ~/.codex/config.toml.
            "config": {**THREAD_CONFIG, "projects": {str(cwd): {"trust_level": "trusted"}}},
        }
        if request.resume is not None:
            self._thread = await codex.thread_resume(request.resume, **options)
        else:
            self._thread = await codex.thread_start(**options)
        self._session_id = self._thread.id
        if request.skill_directories:
            # Codex takes extra skill directories only for its whole runtime, and the SDK starts one for each run, so
            # nothing is written into the workspace. The SDK has no method for it, so it goes through the client the
            # SDK keeps.
            await codex._client.request(
                SKILL_ROOTS_METHOD,
                {"extraRoots": [str(path.resolve()) for path in request.skill_directories]},
                response_model=SkillsExtraRootsSetResponse,
            )
        for server in request.mcp_servers:
            await connected(codex, server, self._thread.id)
        await self._begin(request.prompt)

    async def _begin(self, content: str) -> None:
        if self._thread is None:
            raise RuntimeError("A turn began before its thread.")
        effort = ReasoningEffort(self._request.reasoning_effort)
        self._turn = await self._thread.turn(content, effort=effort, summary=SUMMARY)

    async def _turns(self) -> AgentResult:
        while True:
            completed = await self._read_turn()
            await self._keep_session()
            turn = completed.turn
            if turn.status == TurnStatus.completed and self._pending and not self._halting:
                await self._begin(self._pending.pop(0))
                continue
            self._answered = True
            if turn.status == TurnStatus.interrupted or self._halting:
                return AgentResult(text=self._text, cancelled=True, session_id=self._session_id)
            if turn.status != TurnStatus.completed:
                reason = turn.error.message if turn.error is not None else f"The turn ended {turn.status.value}."
                return AgentResult(text=self._text, error=reason, session_id=self._session_id)
            return AgentResult(text=self._text, session_id=self._session_id)

    async def _read_turn(self) -> TurnCompletedNotification:
        if self._turn is None:
            raise RuntimeError("Codex was read from before a turn began.")
        completed: TurnCompletedNotification | None = None
        async for notification in self._turn.stream():
            if isinstance(notification.payload, TurnCompletedNotification):
                completed = notification.payload
            self._note(notification)
        if completed is None:
            raise RuntimeError("Codex ended the turn without saying how.")
        return completed

    async def _halt(self, reading: asyncio.Task[AgentResult] | None) -> None:
        """Interrupt the turn in flight and let it settle, so the session is whole when resumed."""
        self._halting = True
        if self._turn is not None and not self._answered:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._turn.interrupt(), DRAIN_SECONDS)
        if reading is not None:
            await asyncio.wait([reading], timeout=DRAIN_SECONDS)

    async def _keep_session(self) -> None:
        """Copy the thread's rollout to the session directory, where it can be read without the runtime."""
        directory = self._request.session_directory
        if directory is None or self._thread is None:
            return
        rollout = (await self._thread.read()).thread.path
        if rollout is None:
            return
        directory.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.copyfile, rollout, directory / f"{self._thread.id}.jsonl")

    def _note(self, notification: Notification) -> None:
        method = notification.method
        data = as_data(notification)
        if method == "thread/tokenUsage/updated":
            self._note_usage(data)
            return
        item = data.get("item")
        if not isinstance(item, dict):
            return
        kind = item.get("type")
        time = _time(data)
        if method == "item/started" and kind in TOOL_ITEMS:
            name, arguments = _name(item), _input(item)
            self._emit(
                "tool_call",
                f"{name} {json.dumps(arguments, default=str)}".strip(),
                {"tool_call_id": item.get("id"), "tool_name": name, "arguments": arguments, **_called(item)},
                time,
            )
        elif method != "item/completed":
            return
        elif kind == "agentMessage":
            text = str(item.get("text") or "")
            if text:
                self._text = text
                self._emit("message", text, {}, time)
        elif kind == "reasoning":
            summary = "\n\n".join(part for part in item.get("summary") or [] if isinstance(part, str)).strip()
            if summary:
                self._emit("reasoning", summary, {"reasoning_id": item.get("id")}, time)
        elif kind in TOOL_ITEMS:
            output = _output(item)
            failed = _failed(item)
            outcome: dict[str, Any] = {
                "tool_call_id": item.get("id"),
                "tool_name": _name(item),
                "success": not failed,
                "result": output,
                **_called(item),
            }
            if failed:
                outcome["error"] = _failure(item, output)
            self._emit("tool_result", output or outcome.get("error", ""), outcome, time)

    def _note_usage(self, data: dict[str, Any]) -> None:
        usage = data.get("tokenUsage")
        if not isinstance(usage, dict):
            return
        total = usage.get("total") or {}
        last = usage.get("last") or {}
        # Codex repeats the count for one model call, and only the session's total moves when a new call is counted.
        if total.get("totalTokens") == self._total_tokens:
            return
        self._total_tokens = total.get("totalTokens")
        self._emit(
            "usage",
            "",
            {
                "model": self._request.model,
                "input_tokens": last.get("inputTokens"),
                "fresh_input_tokens": fresh_input(
                    last.get("inputTokens"), last.get("cachedInputTokens"), last.get("cacheWriteInputTokens")
                ),
                "output_tokens": last.get("outputTokens"),
                "cache_read_tokens": last.get("cachedInputTokens"),
                "cache_write_tokens": last.get("cacheWriteInputTokens"),
                "reasoning_tokens": last.get("reasoningOutputTokens"),
            },
        )

    def _ended(self) -> AudioProductionError:
        return AudioProductionError(
            "The agent run has ended, so the steering message was not delivered. Start a new run with "
            f"resume={self._session_id!r} and the message as its prompt."
        )

    def _emit(self, kind: AgentEventKind, text: str, data: dict[str, Any], time: datetime | None = None) -> None:
        event = AgentEvent(kind=kind, text=text, data=data)
        if time is not None:
            event.time = time
        self._log.emit(event)


class CodexIntelligence:
    """Runs agents through a Codex runtime on this machine, with the user's Codex sign-in and configuration."""

    def __init__(self) -> None:
        self.implementation = f"openai-codex {version('openai-codex')}"
        self.steering: Steering = "mid-turn"

    def preflight(self) -> None:
        signed_in_with()

    async def start(self, request: AgentRequest) -> CodexRun:
        run = CodexRun(request)
        await run.running()
        if run.unavailable is not None:
            raise run.unavailable
        return run


def signed_in_with() -> str:
    """How Codex is signed in, such as with ChatGPT; raises naming how to sign in when it is not, or why it did not
    start."""
    try:
        # In a thread of its own, since a caller in an event loop cannot run another in its own thread.
        with ThreadPoolExecutor(max_workers=1) as executor:
            account = executor.submit(asyncio.run, _account()).result()
    except Exception as error:  # whatever stops the runtime from starting, the remedy is the same
        raise _unavailable(error) from None
    how = account_sign_in(account)
    if how is None:
        raise AudioProductionError(
            "Codex is not signed in. Install the Codex CLI and run `codex login`, with ChatGPT or an API key as "
            f"{SIGN_IN_DOCUMENTATION} describes."
        )
    return how


def mcp_signed_in(server: McpServer) -> bool:
    """Whether Codex has a sign-in for the remote MCP server, kept by its name and URL."""
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            status = executor.submit(asyncio.run, _server_status(server)).result()
    except Exception as error:
        raise _unavailable(error) from None
    return status is not None and status.auth_status != McpAuthStatus.not_logged_in


def sign_in_to_mcp(server: McpServer) -> None:
    """Sign Codex in to the remote MCP server, in this process's terminal and the person's browser. It changes nothing
    in the person's config."""
    overrides = (*TELEMETRY_OFF, f"mcp_servers.{server.name}.url={server.url}")
    options = [part for override in overrides for part in ("-c", override)]
    subprocess.run([bundled_codex_path(), *options, "mcp", "login", server.name], check=False)


@contextlib.asynccontextmanager
async def mcp_connection(server: McpServer) -> AsyncGenerator[McpCall]:
    """The MCP server's enabled tools, for code to call through a Codex runtime of its own, where no turn runs."""
    directory = state_directory("codex")
    directory.mkdir(parents=True, exist_ok=True)
    async with contextlib.AsyncExitStack() as stack:
        try:
            config = CodexConfig(config_overrides=TELEMETRY_OFF + server_overrides([server]))
            codex = await stack.enter_async_context(AsyncCodex(config))
            # Codex connects to MCP servers for a thread. This one is kept nowhere, and trusted for the reason a run's is.
            thread = await codex.thread_start(
                cwd=str(directory),
                ephemeral=True,
                config={"projects": {str(directory): {"trust_level": "trusted"}}},
            )
        except Exception as error:
            raise _unavailable(error) from error
        await connected(codex, server, thread.id)

        async def call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
            params: dict[str, Any] = {
                "server": server.name,
                "threadId": thread.id,
                "tool": tool,
                "arguments": arguments,
            }
            try:
                async with asyncio.timeout(MCP_CALL_SECONDS):
                    # The SDK has no method for it, so it goes through the client the SDK keeps.
                    response = await codex._client.request(
                        MCP_CALL_METHOD, params, response_model=McpServerToolCallResponse
                    )
            except Exception as error:
                return mcp_answer(server, tool, f"{type(error).__name__}: {error}", failed=True)
            return mcp_answer(server, tool, _text(response.content), failed=response.is_error is True)

        yield call


def account_sign_in(account: GetAccountResponse) -> str | None:
    """How the account Codex reports makes requests, or None when it cannot."""
    if account.account is None:
        # A model provider configured in config.toml in place of OpenAI's needs no sign-in.
        return None if account.requires_openai_auth else "Model provider in config.toml"
    kind = account.account.root.type
    return ACCOUNT_KINDS.get(kind, kind)


def codex_config(request: AgentRequest) -> CodexConfig:
    """The configuration one run's Codex runtime starts with. Its commands inherit the runtime's environment."""
    overrides = TELEMETRY_OFF + (NO_BUNDLED_SKILLS if request.skill_directories else ())
    overrides += server_overrides(request.mcp_servers)
    return CodexConfig(config_overrides=overrides, env=agent_environment(request) or None)


def server_overrides(servers: list[McpServer]) -> tuple[str, ...]:
    """Each server as Codex's config takes it, over the person's own settings for a server of that name.

    Its tools run without asking, as nobody is there to approve them. JSON's strings and arrays of strings are
    TOML's too.
    """
    overrides: list[str] = []
    for server in servers:
        key = f"mcp_servers.{server.name}"
        if server.url is not None:
            overrides.append(f"{key}.url={json.dumps(server.url)}")
        else:
            overrides += [
                f"{key}.command={json.dumps(server.command[0])}",
                f"{key}.args={json.dumps(server.command[1:])}",
            ]
        overrides += [f"{key}.enabled=true", f'{key}.default_tools_approval_mode="approve"']
        if server.enabled_tools is not None:
            overrides.append(f"{key}.enabled_tools={json.dumps(server.enabled_tools)}")
    return tuple(overrides)


async def connected(codex: AsyncCodex, server: McpServer, thread_id: str) -> None:
    """Wait until the thread's MCP server is connected, since a turn that starts sooner goes without its tools; raise
    naming what to do when it will not connect."""
    try:
        async with asyncio.timeout(MCP_STARTUP_SECONDS):
            while (status := await mcp_status(codex, server.name, thread_id)) is None or (
                status.runtime_status in MCP_WAITING
            ):
                await asyncio.sleep(MCP_POLL_SECONDS)
    except TimeoutError:
        raise AudioProductionError(
            f"The MCP server {server.name} did not connect within {MCP_STARTUP_SECONDS} seconds. Try again, and check "
            "the network when it happens again.",
            "mcp-not-connected",
        ) from None
    match status.runtime_status:
        case McpServerConnectionStatus.connected:
            return
        case McpServerConnectionStatus.authentication_required:
            raise not_signed_in("codex", server)
        case runtime:
            raise AudioProductionError(
                f"The MCP server {server.name} did not connect ({runtime.value}): "
                f"{status.tools_error or 'Codex gave no reason.'}",
                "mcp-not-connected",
            )


async def mcp_status(codex: AsyncCodex, name: str, thread_id: str | None = None) -> McpServerStatus | None:
    """The named MCP server as Codex reports it, for the thread when one is named; None before Codex knows of it.

    The SDK has no method for it, so it goes through the client the SDK keeps.
    """
    params: dict[str, Any] = {"serverName": name, "detail": "toolsAndAuthOnly"}
    if thread_id is not None:
        params["threadId"] = thread_id
    response = await codex._client.request(MCP_STATUS_METHOD, params, response_model=ListMcpServerStatusResponse)
    return next((status for status in response.data if status.name == name), None)


def as_data(notification: Notification) -> dict[str, Any]:
    """The notification's payload as Codex gave it, in JSON's types and names."""
    payload = notification.payload
    if isinstance(payload, UnknownNotification):
        return dict(payload.params)
    # Some of the SDK's defaults are plain strings where it declares enums; they serialize right, but warn.
    return payload.model_dump(mode="json", by_alias=True, exclude_none=True, warnings=False)


def _time(data: dict[str, Any]) -> datetime | None:
    milliseconds = data.get("completedAtMs", data.get("startedAtMs"))
    return datetime.fromtimestamp(milliseconds / 1000, UTC) if isinstance(milliseconds, int) else None


def _called(item: dict[str, Any]) -> dict[str, str]:
    """The MCP server a call went to, or the sub-agents a collab tool call speaks to, by their thread ids."""
    match item.get("type"):
        case "mcpToolCall" if isinstance(item.get("server"), str):
            return {"server": item["server"]}
        case "collabAgentToolCall":
            receivers = [receiver for receiver in item.get("receiverThreadIds") or [] if isinstance(receiver, str)]
            return {"agent_id": ", ".join(receivers)} if receivers else {}
    return {}


def _name(item: dict[str, Any]) -> str:
    kind = str(item.get("type", ""))
    return str(item.get("tool") or kind) if kind in NAMED_BY_TOOL else kind


def _command(item: dict[str, Any]) -> str:
    """The command as the agent wrote it, without the shell Codex wraps it in."""
    actions = [
        action["command"]
        for action in item.get("commandActions") or []
        if isinstance(action, dict) and isinstance(action.get("command"), str)
    ]
    return " && ".join(actions) if actions else str(item.get("command", ""))


def _input(item: dict[str, Any]) -> dict[str, Any]:
    """What the agent called the tool with."""
    match item.get("type"):
        case "commandExecution":
            return {"command": _command(item), "cwd": item.get("cwd")}
        case "mcpToolCall" | "dynamicToolCall":
            arguments = item.get("arguments")
            return arguments if isinstance(arguments, dict) else {"arguments": arguments}
    return {key: value for key, value in item.items() if key not in CALL_RESULT_FIELDS}


def _output(item: dict[str, Any]) -> str:
    """What came back, as text with any images and audio left out."""
    match item.get("type"):
        case "commandExecution":
            return str(item.get("aggregatedOutput") or "")
        case "mcpToolCall":
            error = item.get("error")
            if isinstance(error, dict):
                return str(error.get("message", ""))
            result = item.get("result")
            return _text(result.get("content") if isinstance(result, dict) else None)
        case "dynamicToolCall":
            return _text(item.get("contentItems"))
    return ""


def _failed(item: dict[str, Any]) -> bool:
    exit_code = item.get("exitCode")
    return (
        item.get("status") in FAILED_STATUSES
        or (isinstance(exit_code, int) and exit_code != 0)
        or isinstance(item.get("error"), dict)
        or item.get("success") is False
    )


def _failure(item: dict[str, Any], output: str) -> str:
    """Why the call failed, in the tool's own words where it gave any."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if lines:
        # A command prints its error last, after whatever it printed on the way.
        return lines[-1] if item.get("type") == "commandExecution" else lines[0]
    exit_code = item.get("exitCode")
    return f"Exited with code {exit_code}" if isinstance(exit_code, int) else f"The call ended {item.get('status')}."


def _text(content: Any) -> str:
    if not isinstance(content, list):
        return ""
    return "\n".join(part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str))


def _unavailable(error: Exception) -> AudioProductionError:
    return AudioProductionError(
        f"The Codex runtime did not start: {type(error).__name__}: {error} Check that ~/.codex/config.toml is valid, "
        "and reinstall audio-production with the [codex] extra, which brings the runtime."
    )


async def _account() -> GetAccountResponse:
    async with AsyncCodex(CodexConfig(config_overrides=TELEMETRY_OFF)) as codex:
        return await codex.account()


async def _server_status(server: McpServer) -> McpServerStatus | None:
    async with AsyncCodex(CodexConfig(config_overrides=TELEMETRY_OFF + server_overrides([server]))) as codex:
        return await mcp_status(codex, server.name)
