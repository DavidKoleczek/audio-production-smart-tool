"""An agent's run: its work done by this process, or a detached run followed through the files its process writes."""

import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine, Generator
import contextlib
from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import signal
from types import FrameType
from typing import Any, Protocol

from audio_production.schemas import (
    AudioProductionError,
    RunEvent,
    RunEventKind,
    RunRecord,
    RunResult,
    RunStatus,
    RunUsage,
)
from audio_production.shared.runs import steering
from audio_production.shared.runs.store import (
    CANCEL,
    EVENTS,
    PROCESS_LOG,
    alive,
    load_runs,
    read_events,
    run_folder,
    save_run,
)

# How often a run looks for a cancel or a message from another process, and a detached run's handle for new events.
POLL_SECONDS = 1.0
# Every signal that ends the process stops a run first, so nothing it started outlives it. SIGHUP is the console closing
# on Linux and macOS, and SIGBREAK is Windows' Ctrl+Break and console closing, which reaches a process group of its own.
STOPPING_SIGNALS = ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK")


class Run(Protocol):
    """An agent at work on a request: what happens as it happens, a way to talk to it and to stop it, and how it
    ended."""

    run_id: str
    workspace: Path
    folder: Path
    """Where the agent's runs are kept, this one's files under `runs/<run_id>`."""

    @property
    def session_id(self) -> str | None:
        """The agent's session, which a later run can resume; None until the agent provider has made it."""
        ...

    def events(self) -> AsyncIterator[RunEvent]:
        """Every event from the start, then live ones until the run ends with `finished` or `failed`."""
        ...

    async def steer(self, message: str, origin: str | None = None, references: list[Path] | None = None) -> None:
        """Send the agent a message while it works, with files for it to work from."""
        ...

    async def cancel(self) -> None:
        """Stop the run at once and wait for it to end."""
        ...

    async def result(self) -> RunResult:
        """Wait for the run to end."""
        ...


@dataclass(frozen=True)
class RunOutput:
    """Where a run's work sends what its agent does, as it does it."""

    used: Callable[[RunUsage], None]
    event: Callable[[RunEventKind, str, dict[str, Any]], None]


# Returns what the agent said last.
Work = Callable[[RunOutput], Coroutine[Any, Any, str]]


class InProcessRun:
    """An agent's run whose work this process does.

    `title` is what its `started` event says.
    """

    def __init__(
        self,
        folder: Path,
        workspace: Path,
        run: RunRecord,
        work: Work,
        timeout_seconds: float | None,
        title: str,
    ) -> None:
        self.run_id = run.id
        self.workspace = workspace
        self.folder = folder
        self._run = run
        self._timeout_seconds = timeout_seconds
        self._message = ""
        self._events: list[RunEvent] = []
        # Replaced on every append, so a reader waits on the one current when it ran out of events.
        self._appended = asyncio.Event()
        self._emit("started", title, {"origin": run.origin, "prompt": run.prompt, **run.request})
        output = RunOutput(self._used, self._emit)
        self._working = asyncio.create_task(work(output))
        self._task = asyncio.create_task(self._drive())

    @property
    def session_id(self) -> str | None:
        return self._run.session_id

    def events(self) -> AsyncIterator[RunEvent]:
        """Every event from the start, then live ones until the run ends with `finished` or `failed`."""
        return self._replay()

    async def steer(self, message: str, origin: str | None = None, references: list[Path] | None = None) -> None:
        """Send the agent a message while it works, with files for it to work from."""
        if self._task.done():
            raise ended()
        await asyncio.to_thread(steering.send, self._folder, message, origin, references or [], self.workspace)

    async def cancel(self) -> None:
        """Stop the run at once and wait for it to end."""
        self._working.cancel()
        await asyncio.wait([self._task])

    async def result(self) -> RunResult:
        """Wait for the run to end."""
        return await asyncio.shield(self._task)

    @property
    def _folder(self) -> Path:
        return run_folder(self.folder, self.run_id)

    async def _replay(self) -> AsyncIterator[RunEvent]:
        index = 0
        while True:
            appended = self._appended
            while index < len(self._events):
                event = self._events[index]
                index += 1
                yield event
                if event.kind in ("finished", "failed"):
                    return
            if self._task.done():
                return
            await appended.wait()

    async def _drive(self) -> RunResult:
        watcher = asyncio.create_task(self._watch())
        timed_out = False
        try:
            _, pending = await asyncio.wait([self._working], timeout=self._timeout_seconds)
            if pending:
                timed_out = True
                self._working.cancel()
                await asyncio.wait([self._working])
        except asyncio.CancelledError:
            # The caller's loop is ending with the run in it, so the run ends with it.
            self._working.cancel()
            self._end("cancelled", "The process running the request stopped before the request ended.")
            save_run(self.folder, self._run)
            raise
        finally:
            watcher.cancel()
            # Set for good, so readers waiting on it see the run end.
            self._appended.set()
        status: RunStatus
        error: str | None = None
        if timed_out:
            status = "timed-out"
            error = (
                f"The request did not finish within {self._timeout_seconds:g} seconds and was stopped. Give it more "
                "time with timeout_seconds (--timeout-seconds)."
            )
        elif self._working.cancelled():
            status = "cancelled"
        elif (failure := self._working.exception()) is not None:
            status = "failed"
            error = (
                str(failure) if isinstance(failure, AudioProductionError) else f"{type(failure).__name__}: {failure}"
            )
        else:
            status = "done"
            self._message = self._working.result()
        self._end(status, error)
        result = RunResult(
            run_id=self.run_id,
            workspace=self.workspace,
            status=status,
            message=self._message,
            session_id=self._run.session_id,
            usage=self._run.usage,
            error=error,
        )
        try:
            # Its last event is written before its record says it ended, so whoever reads that it ended, such as the
            # next run of its session, finds every event of it there.
            if status in ("done", "cancelled"):
                self._emit("finished", _ending(result), result.model_dump(mode="json"))
            else:
                self._emit("failed", error or "", result.model_dump(mode="json"))
        except BaseException:
            save_run(self.folder, self._run)
            raise
        return result

    async def _watch(self) -> None:
        """Act on a cancel another process asked for."""
        while True:
            if (self._folder / CANCEL).exists():
                self._working.cancel()
                return
            await asyncio.sleep(POLL_SECONDS)

    def _used(self, usage: RunUsage) -> None:
        self._run.usage = usage
        save_run(self.folder, self._run)

    def _end(self, status: RunStatus, error: str | None) -> None:
        self._run.status = status
        self._run.error = error
        self._run.finished = datetime.now(UTC)

    def _emit(self, kind: RunEventKind, text: str = "", data: dict[str, Any] | None = None) -> None:
        event = RunEvent(run_id=self.run_id, kind=kind, text=text, data=data or {})
        self._folder.mkdir(parents=True, exist_ok=True)
        with (self._folder / EVENTS).open("a", encoding="utf-8") as events:
            events.write(json.dumps(event.model_dump(mode="json")) + "\n")
        self._run.last_event = event.time
        save_run(self.folder, self._run)
        self._events.append(event)
        self._appended.set()
        self._appended = asyncio.Event()


class DetachedRun:
    """An agent's run in a process of its own, followed through the files that process writes."""

    def __init__(self, workspace: Path, folder: Path, run_id: str) -> None:
        self.run_id = run_id
        self.workspace = workspace
        self.folder = folder

    @property
    def session_id(self) -> str | None:
        return self._record().session_id

    def events(self) -> AsyncIterator[RunEvent]:
        """Every event from the start, then each as the run's process writes it, until the run ends."""
        return self._follow()

    async def steer(self, message: str, origin: str | None = None, references: list[Path] | None = None) -> None:
        """Send the agent a message while it works, with files for it to work from."""
        if not await asyncio.to_thread(self._running):
            raise ended()
        await asyncio.to_thread(steering.send, self._folder, message, origin, references or [], self.workspace)

    async def cancel(self) -> None:
        """Stop the run at once and wait for it to end."""
        if await asyncio.to_thread(self._running):
            (self._folder / CANCEL).touch()
        await self.result()

    async def result(self) -> RunResult:
        """Wait for the run to end."""
        last: RunEvent | None = None
        async for event in self._follow():
            last = event
        if last is not None and last.kind in ("finished", "failed"):
            return RunResult.model_validate(last.data)
        run = self._record()
        return RunResult(
            run_id=self.run_id,
            workspace=self.workspace,
            status="failed",
            session_id=run.session_id,
            usage=run.usage,
            error=f"The process running the request, {run.pid}, ended before the request did. What it printed is in "
            f"{self._folder / PROCESS_LOG}.",
        )

    @property
    def _folder(self) -> Path:
        return run_folder(self.folder, self.run_id)

    def _record(self) -> RunRecord:
        return next(run for run in load_runs(self.folder) if run.id == self.run_id)

    def _running(self) -> bool:
        run = self._record()
        return run.status == "running" and alive(run.pid)

    async def _follow(self) -> AsyncIterator[RunEvent]:
        path = self._folder / EVENTS
        offset = 0
        while True:
            # Looked at before reading, so every event of a run seen to have ended is read.
            over = not await asyncio.to_thread(self._running)
            events, offset = await asyncio.to_thread(read_events, path, offset)
            for event in events:
                yield event
                if event.kind in ("finished", "failed"):
                    return
            if over:
                return
            await asyncio.sleep(POLL_SECONDS)


def ended() -> AudioProductionError:
    return AudioProductionError(
        "The agent's run has ended, so the message was not delivered. Send it as the prompt of a new request, which "
        "goes on in the same session.",
        "not-running",
    )


@contextlib.contextmanager
def stopped_by_signals(run: Run) -> Generator[None]:
    """Stop the run on every signal that ends the process."""
    loop = asyncio.get_running_loop()
    stopping: set[asyncio.Task[None]] = set()

    def stop() -> None:
        task = asyncio.ensure_future(run.cancel())
        stopping.add(task)
        task.add_done_callback(stopping.discard)

    def handler(signum: int, frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(stop)

    previous: dict[signal.Signals, Any] = {}
    for name in STOPPING_SIGNALS:
        number = getattr(signal, name, None)
        if isinstance(number, signal.Signals):
            previous[number] = signal.signal(number, handler)
    try:
        yield
    finally:
        for number, original in previous.items():
            signal.signal(number, original)


def _ending(result: RunResult) -> str:
    if result.status == "cancelled":
        return "Cancelled the request."
    used = ""
    if result.usage is not None:
        used = f" Used {result.usage.output_tokens:,} output tokens"
        used += f", about ${result.usage.cost:.3f}." if result.usage.cost is not None else "."
    return f"Done.{used}"
