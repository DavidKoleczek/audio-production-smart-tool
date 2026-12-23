"""What was renamed, moved, and deleted in a workspace's audio, kept in moves.json in its data directory, so whoever
knows a file by the name it had can be told the one it has."""

from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from audio_production.shared.audio.names import moved_path, within
from audio_production.shared.files import locked, read_atomically, write_atomically

MOVES = "moves.json"
# How many are kept, the latest, so the file stays small however long a workspace is worked in.
KEPT = 500


class Move(BaseModel):
    time: datetime
    name: str = Field(description="The path the audio file or the folder had")
    new_name: str | None = Field(description="The path it then had; None for one that was deleted")


class Moves(BaseModel):
    """moves.json, oldest first."""

    moves: list[Move] = Field(default_factory=list)


def note(data: Path, name: str, new_name: str | None) -> None:
    """Keep that what was at `name` went to `new_name`, or was deleted when that is None."""
    path = data / MOVES
    with locked(path):
        moves = [*_load(data), Move(time=datetime.now(UTC), name=name, new_name=new_name)]
        write_atomically(path, Moves(moves=moves[-KEPT:]).model_dump_json(indent=2))


def since(data: Path, time: datetime) -> list[tuple[str, str | None]]:
    """Each name that something had at `time` and has no more, with the one it has now, None for what was deleted."""
    changed: list[tuple[str, str | None]] = []
    for move in _load(data):
        if move.time <= time:
            continue
        known = any(now is not None and now.casefold() == move.name.casefold() for _, now in changed)
        changed = [(name, _after(now, move)) for name, now in changed]
        if not known:
            changed.append((move.name, move.new_name))
    return [(name, now) for name, now in dict.fromkeys(changed) if name != now]


def name_now(data: Path, name: str, names: list[str]) -> str | None:
    """The one of `names`, the audio there is, that was last named `name` before; None when none was."""
    moves = _load(data)
    # The latest first. One can be of a folder the file had left by then, which leads to no file.
    for at in reversed(range(len(moves))):
        now: str | None = name
        for move in moves[at:] if within(name, moves[at].name) else []:
            now = _after(now, move)
        if now != name and now in names:
            return now
    return None


def _after(name: str | None, move: Move) -> str | None:
    if name is None or not within(name, move.name):
        return name
    return None if move.new_name is None else moved_path(name, move.name, move.new_name)


def _load(data: Path) -> list[Move]:
    try:
        return Moves.model_validate_json(read_atomically(data / MOVES)).moves
    except (OSError, ValueError):
        return []
