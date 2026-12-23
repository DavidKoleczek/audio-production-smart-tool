"""Agents' runs on disk: their records in runs.json, and a folder for each with its events. They are kept in a folder
of a workspace's data directory, and any number go on at once."""

from collections.abc import Generator
import contextlib
from datetime import UTC, datetime
import os
from pathlib import Path
import secrets
import sys

from pydantic import BaseModel, Field, ValidationError

from audio_production.schemas import AudioProductionError, RunEvent, RunRecord
from audio_production.shared.files import locked, read_atomically, write_atomically

RUNS = "runs.json"
RUN_FOLDERS = "runs"
EVENTS = "events.jsonl"
PROCESS_LOG = "process.log"
SESSIONS = "sessions"
CANCEL = "cancel"
CRASHED = "The process running the request ended before the request did."


class Runs(BaseModel):
    """runs.json: every request to the agent, oldest first. It changes with every event and names processes."""

    runs: list[RunRecord] = Field(default_factory=list)


def new_run_id() -> str:
    return f"{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"


def run_folder(folder: Path, run_id: str) -> Path:
    return folder / RUN_FOLDERS / run_id


@contextlib.contextmanager
def beginning(folder: Path) -> Generator[list[RunRecord]]:
    """Holds the folder's runs while the block adds a run to them, and keeps them as the block leaves them. No other
    run begins in between, so the block can refuse a run that one going rules out, by raising."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / RUNS
    with locked(path):
        runs = [as_it_is(run) for run in load_runs(folder)]
        yield runs
        write_atomically(path, Runs(runs=runs).model_dump_json(indent=2))


def load_runs(folder: Path) -> list[RunRecord]:
    path = folder / RUNS
    if not path.is_file():
        return []
    try:
        return Runs.model_validate_json(read_atomically(path)).runs
    except ValidationError as error:
        raise AudioProductionError(
            f"{path} is not an audio-production runs file: {error.errors()[0]['msg']}. Fix or remove it."
        ) from None


def save_run(folder: Path, run: RunRecord) -> None:
    """Keep the run's record as it is now: in place of the one it has, or after the others when it is new."""
    path = folder / RUNS
    with locked(path):
        runs = load_runs(folder)
        at = next((index for index, each in enumerate(runs) if each.id == run.id), None)
        if at is None:
            runs.append(run)
        else:
            runs[at] = run
        write_atomically(path, Runs(runs=runs).model_dump_json(indent=2))


def going(runs: list[RunRecord]) -> list[RunRecord]:
    """The runs among `runs` that are going now."""
    return [run for run in runs if run.status == "running" and alive(run.pid)]


def as_it_is(run: RunRecord) -> RunRecord:
    """The run, failed when the process running it ended without ending it."""
    if run.status == "running" and not alive(run.pid):
        return run.model_copy(update={"status": "failed", "error": CRASHED})
    return run


def read_events(path: Path, offset: int = 0) -> tuple[list[RunEvent], int]:
    """The events in a run's events.jsonl past `offset`, and the offset to read on from.

    Only whole lines are read, so a line its run is still writing waits for the next read.
    """
    try:
        with path.open("rb") as events:
            events.seek(offset)
            content = events.read()
    except FileNotFoundError:
        return [], offset
    end = content.rfind(b"\n") + 1
    try:
        read = [RunEvent.model_validate_json(line) for line in content[:end].splitlines() if line.strip()]
    except ValidationError as error:
        raise AudioProductionError(
            f"{path} holds a line that is not an audio-production event: {error.errors()[0]['msg']}. Remove that line."
        ) from None
    return read, offset + end


def alive(pid: int) -> bool:
    """Whether a process with this id is running."""
    if sys.platform == "win32":
        import ctypes

        # os.kill on Windows terminates the process rather than probing it, so ask the kernel instead.
        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
