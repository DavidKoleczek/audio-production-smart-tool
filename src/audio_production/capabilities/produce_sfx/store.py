"""Where a workspace keeps what its sound effects agent does: the `sfx` folder of its data directory."""

from pathlib import Path
from typing import NamedTuple

from audio_production.shared.audio.store import directories, resolve_workspace

FOLDER = "sfx"


class Located(NamedTuple):
    """A workspace, as the agent that makes its sound effects works in it."""

    workspace: Path
    root: Path  # its audio directory
    data: Path  # its data directory
    folder: Path  # where the agent's runs, calls, flows, and records are kept


def located(workspace: Path | None) -> Located:
    resolved = resolve_workspace(workspace)
    root, data = directories(resolved)
    return Located(resolved, root, data, data / FOLDER)
