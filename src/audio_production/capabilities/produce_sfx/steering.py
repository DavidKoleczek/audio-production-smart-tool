"""Talk to an agent making a workspace's sound effects while it works, or stop it, from any process."""

from pathlib import Path

from audio_production.capabilities.produce_sfx.store import Located, located
from audio_production.schemas import AudioProductionError, RunRecord
from audio_production.shared.runs import steering, store
from audio_production.shared.runs.requests import invalid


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
