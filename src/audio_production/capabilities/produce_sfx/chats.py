"""The chats with the agents that make a workspace's sound effects: name one, and talk to its agent while it works or stop
it, from any process.

A chat is a request and those that went on from it, in one session or more, and is known by the id of its first run. The
names given to them are kept in chats.json.
"""

import os
from pathlib import Path

from pydantic import BaseModel, Field

from audio_production.capabilities.produce_sfx.storage.calls import RUN_VARIABLE
from audio_production.capabilities.produce_sfx.storage.files import Located, located
from audio_production.schemas import AudioProductionError, RunRecord
from audio_production.shared.files import locked, read_atomically, write_atomically
from audio_production.shared.runs import steering, store
from audio_production.shared.runs.requests import invalid

CHATS = "chats.json"


class Chats(BaseModel):
    """chats.json. The names are not in runs.json, since a run at work writes its whole record there again and again."""

    names: dict[str, str] = Field(default_factory=dict, description="By the id of the chat's first run")


def steer_sfx(
    message: str,
    workspace: Path | None = None,
    origin: str | None = None,
    run_id: str | None = None,
    references: list[Path] | None = None,
) -> None:
    """Leave a message for an agent at work in the workspace, with files for it to work from, which the process running
    it delivers."""
    place = located(workspace)
    run = _going(place, run_id, "steer")
    steering.send(store.run_folder(place.folder, run.id), message, origin, references or [], place.workspace)


def cancel_sfx(workspace: Path | None = None, run_id: str | None = None) -> None:
    """Ask the process running an agent at work in the workspace to stop it."""
    place = located(workspace)
    run = _going(place, run_id, "cancel")
    (store.run_folder(place.folder, run.id) / store.CANCEL).touch()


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


def _going(place: Located, run_id: str | None, doing: str) -> RunRecord:
    """The run to `doing`: the one named, or the only one going when none is."""
    going = store.going(store.load_runs(place.folder))
    if run_id is not None:
        run = next((each for each in going if each.id == run_id), None)
        if run is None:
            raise AudioProductionError(
                f"Run {run_id} is not going in {place.workspace}, so there is nothing to {doing}. "
                + (f"The runs going: {_named(going)}." if going else "No run is going there."),
                "not-running",
            )
        return run
    if not going:
        raise AudioProductionError(
            f"No agent is making sound effects in {place.workspace}, so there is none to {doing}. produce_sfx starts "
            "one.",
            "not-running",
        )
    if len(going) > 1:
        raise invalid(
            f"{len(going)} agents are making sound effects in {place.workspace}. Name the run to {doing} with run_id "
            f"(--run): {_named(going)}."
        )
    return going[0]


def _named(runs: list[RunRecord]) -> str:
    return ", ".join(f"{run.id} ({run.prompt[:40]!r})" for run in runs)
