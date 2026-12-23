"""The chats with the agents that make a workspace's sound effects. A chat is a request and those that went on from it,
in one session or more, and is known by the id of its first run. The names given to them are kept in chats.json."""

import os
from pathlib import Path

from pydantic import BaseModel, Field

from audio_production.capabilities.produce_sfx.creating import RUN_VARIABLE
from audio_production.capabilities.produce_sfx.store import Located, located
from audio_production.schemas import AudioProductionError, RunRecord
from audio_production.shared.files import locked, read_atomically, write_atomically
from audio_production.shared.runs import store
from audio_production.shared.runs.requests import invalid

CHATS = "chats.json"


class Chats(BaseModel):
    """chats.json. The names are not in runs.json, since a run at work writes its whole record there again and again."""

    names: dict[str, str] = Field(default_factory=dict, description="By the id of the chat's first run")


def rename_chat(name: str, run_id: str | None = None, workspace: Path | None = None) -> str:
    """Give the chat the run is in another name, and return the name it goes by. With no run, in a command an agent
    runs, the chat is the agent's own, and is named only when it has no name yet."""
    own = run_id is None
    if own:
        run_id = os.environ.get(RUN_VARIABLE)
    if run_id is None:
        raise invalid("Name any run in the chat with run_id (--run). read_sfx_activity lists the runs.")
    # A chat shows its name on one line.
    given = " ".join(name.split())
    if not given:
        raise invalid("The name is empty. Say what to call the chat.")
    place = located(workspace)
    chat = chat_of(place, store.load_runs(place.folder), run_id)
    path = place.folder / CHATS
    with locked(path):
        kept = names(place.folder)
        # Not a failure, since an agent provider may stop the other commands an agent runs beside one that fails.
        if own and chat in kept:
            return kept[chat]
        write_atomically(path, Chats(names={**kept, chat: given}).model_dump_json(indent=2))
    return given


def chat_of(place: Located, runs: list[RunRecord], run_id: str) -> str:
    """The chat the run is in, by the id of its first run."""
    run = next((each for each in runs if each.id == run_id), None)
    if run is None:
        raise AudioProductionError(
            f"There is no run {run_id!r} in {place.workspace}. read_sfx_activity lists the runs there.", "no-such-run"
        )
    return run.chat


def names(folder: Path) -> dict[str, str]:
    """The name of each chat that was given one, by the id of its first run."""
    try:
        return Chats.model_validate_json(read_atomically(folder / CHATS)).names
    except (OSError, ValueError):
        return {}
