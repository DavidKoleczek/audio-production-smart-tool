"""Agents run through the Claude Agent SDK: each one's messages, steering, and events."""

import asyncio
from collections.abc import AsyncIterator
import contextlib
from importlib.metadata import version
import json
from typing import Any
import uuid

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeSDKClient,
    Message,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from audio_production.intelligence.claude.connections import (
    MCP_TOOL_PREFIX,
    connected,
    signed_in_with,
    tool_result_text,
    unavailable,
)
from audio_production.intelligence.claude.setup import claude_options
from audio_production.intelligence.events import EventLog
from audio_production.intelligence.schemas import AgentEvent, AgentEventKind, AgentRequest, AgentResult, Steering
from audio_production.schemas import AudioProductionError

# How long a stopping run waits for Claude Code to abort its tools before ending the process anyway.
INTERRUPT_SECONDS = 5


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
                if _starts_reasoning(system):
                    self._emit("reasoning_started", "", {})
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
                case ThinkingBlock(thinking=thinking):
                    self._emit("reasoning", thinking.strip(), agent)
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
    """Claude Code for the request, with each of its MCP servers connected."""
    client = ClaudeSDKClient(options=claude_options(request))
    try:
        await client.connect()
        await connected(client, request.mcp_servers)
        return client
    except Exception as error:
        with contextlib.suppress(Exception):
            await client.disconnect()
        if isinstance(error, AudioProductionError):
            raise
        raise unavailable(error) from error


def describe(result: ResultMessage) -> str:
    """Why a run that ended in error failed, in the runtime's own words where it gave any."""
    return "; ".join(result.errors or []) or result.result or f"The run ended {result.subtype}."


def _starts_reasoning(message: SystemMessage) -> bool:
    """Whether the message is the first count of a stretch of reasoning, which Claude Code counts up from nothing."""
    count = message.data.get("estimated_tokens")
    return (
        message.subtype == "thinking_tokens"
        and count is not None
        and count == message.data.get("estimated_tokens_delta")
    )


def _tool(name: str) -> dict[str, str]:
    """A tool as the events name it: an MCP server's by the server and the tool's own name, any other as it is."""
    server, separator, tool = name.removeprefix(MCP_TOOL_PREFIX).partition("__")
    if name.startswith(MCP_TOOL_PREFIX) and separator:
        return {"tool_name": tool, "server": server}
    return {"tool_name": name}


def _agent(parent_tool_use_id: str | None) -> dict[str, Any]:
    return {} if parent_tool_use_id is None else {"agent_id": parent_tool_use_id}


async def _one(message: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
    yield message
