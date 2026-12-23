"""Steering an agent's run while it works, from any process: each message is a file in its run's folder.

The process running the agent looks for new ones as it looks for a cancel, delivers each to the agent, and moves it to
the run's delivered messages.
"""

import contextlib
from datetime import UTC, datetime
from pathlib import Path
import secrets

from pydantic import BaseModel, Field

from audio_production.shared.runs import references as run_references
from audio_production.shared.runs.requests import invalid

STEER = "steer"
STEERED = "steered"


class Steering(BaseModel):
    """One message for the agent, as its file keeps it."""

    message: str
    origin: str | None = None
    references: list[str] = Field(
        default_factory=list, description="The files that came with it, each by what the run keeps it by"
    )


def send(run_folder: Path, message: str, origin: str | None, references: list[Path], workspace: Path) -> None:
    """Leave the message in the folder of a run in `workspace` with the files that come with it, written aside and renamed
    so the run never reads half of one."""
    if not message.strip():
        raise invalid("The message is empty. Say what the agent should do.")
    given = run_references.given(references, run_folder, workspace)
    steering = Steering(message=message, origin=origin, references=given)
    folder = run_folder / STEER
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{datetime.now(UTC):%Y%m%d-%H%M%S-%f}-{secrets.token_hex(3)}.json"
    partial = folder / f".{name}.tmp"
    partial.write_text(steering.model_dump_json(indent=2), encoding="utf-8")
    partial.rename(folder / name)


def pending(run_folder: Path) -> list[Path]:
    """The messages not yet delivered, oldest first."""
    folder = run_folder / STEER
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.is_file() and not path.name.startswith("."))


def sent(run_folder: Path) -> list[Steering]:
    """Every message left for the run, delivered or not, oldest first."""
    # In this order, so one delivered meanwhile is found in at least one of them.
    left = [*(run_folder / STEER).glob("*.json"), *(run_folder / STEERED).glob("*.json")]
    messages: list[Steering] = []
    for message in sorted(left, key=lambda path: path.name):
        with contextlib.suppress(FileNotFoundError):
            messages.append(Steering.model_validate_json(message.read_text(encoding="utf-8")))
    return messages


def delivered(message: Path, run_folder: Path) -> Steering:
    """Read a message and move it to the run's delivered messages."""
    steering = Steering.model_validate_json(message.read_text(encoding="utf-8"))
    target = run_folder / STEERED / message.name
    target.parent.mkdir(parents=True, exist_ok=True)
    message.rename(target)
    return steering
