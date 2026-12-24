"""Agents run through the Codex SDK: each one's turns, steering, and events."""

import asyncio
from collections.abc import AsyncIterator
import contextlib
from datetime import datetime
from importlib.metadata import version
import json
import shutil
from typing import Any

from openai_codex import AsyncCodex, AsyncThread, AsyncTurnHandle, InvalidRequestError
from openai_codex.models import Notification
from openai_codex.types import TurnCompletedNotification, TurnStatus

from audio_production.intelligence.codex import items
from audio_production.intelligence.codex.connections import connected, signed_in_with, unavailable
from audio_production.intelligence.codex.setup import codex_config, give_skills, thread_options, turn_options
from audio_production.intelligence.events import EventLog, fresh_input
from audio_production.intelligence.schemas import AgentEvent, AgentEventKind, AgentRequest, AgentResult, Steering
from audio_production.schemas import AudioProductionError

# How long a stopping run waits for Codex to end its turn, and then for the turn's last notifications.
DRAIN_SECONDS = 30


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
                self.unavailable = error if isinstance(error, AudioProductionError) else unavailable(error)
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
        options = thread_options(request)
        if request.resume is not None:
            self._thread = await codex.thread_resume(request.resume, **options)
        else:
            self._thread = await codex.thread_start(**options)
        self._session_id = self._thread.id
        await give_skills(codex, request.skill_directories)
        for server in request.mcp_servers:
            await connected(codex, server, self._thread.id)
        await self._begin(request.prompt)

    async def _begin(self, content: str) -> None:
        if self._thread is None:
            raise RuntimeError("A turn began before its thread.")
        self._turn = await self._thread.turn(content, **turn_options(self._request))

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
        data = items.as_data(notification)
        if method == "thread/tokenUsage/updated":
            self._note_usage(data)
            return
        item = data.get("item")
        if not isinstance(item, dict):
            return
        kind = item.get("type")
        time = items.time_of(data)
        if method == "item/started" and kind == "reasoning":
            self._emit("reasoning_started", "", {"reasoning_id": item.get("id")}, time)
        elif method == "item/started" and kind in items.TOOL_ITEMS:
            name, arguments = items.tool_name(item), items.tool_input(item)
            self._emit(
                "tool_call",
                f"{name} {json.dumps(arguments, default=str)}".strip(),
                {"tool_call_id": item.get("id"), "tool_name": name, "arguments": arguments, **items.called(item)},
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
            self._emit("reasoning", summary, {"reasoning_id": item.get("id")}, time)
        elif kind in items.TOOL_ITEMS:
            output = items.tool_output(item)
            failed = items.has_failed(item)
            outcome: dict[str, Any] = {
                "tool_call_id": item.get("id"),
                "tool_name": items.tool_name(item),
                "success": not failed,
                "result": output,
                **items.called(item),
            }
            if failed:
                outcome["error"] = items.why_failed(item, output)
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
