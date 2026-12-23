"""What the app remembers: the person's settings, the same in every workspace, and what they picked in each one."""

from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel

from audio_production.schemas import AppSettings, AppState, AudioProductionError
from audio_production.shared.audio.store import make_data_directory
from audio_production.shared.config import config_directory
from audio_production.shared.files import locked, read_atomically, write_atomically

SETTINGS = "app-settings.json"
STATE_FOLDER = "app"
STATE = "app.json"


def settings_path() -> Path:
    """Where the app's settings are kept: in the platform's per-user config location."""
    return config_directory() / SETTINGS


def state_path(data: Path) -> Path:
    """Where the app keeps what was picked for the audio of one data directory."""
    return data / STATE_FOLDER / STATE


def read_app_settings(path: Path) -> AppSettings:
    """The settings kept at `path`; the defaults when there are none yet, or they cannot be read."""
    return _read(path, AppSettings)


def save_app_settings(settings: AppSettings, path: Path) -> AppSettings:
    """Keep `settings` at `path`, replacing what was there; the last of several apps to save wins."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomically(path, settings.model_dump_json(indent=2))
    except OSError as error:
        raise AudioProductionError(
            f"Could not save the app's settings to {path}: {error}. Check that the folder can be written."
        ) from None
    return settings


def read_app_state(data: Path) -> AppState:
    """What was picked in the app for the audio of `data`; the defaults when nothing was, or it cannot be read."""
    return _read(state_path(data), AppState)


def save_app_state(state: AppState, data: Path) -> AppState:
    """Keep `state` for the audio of `data`, replacing what was there, and return it as kept, at its next revision.

    Refused when what is kept changed since `state` was read, as when a tab was opened from outside the view.
    """

    def replace(kept: AppState) -> tuple[AppState, None]:
        if state.revision != kept.revision:
            raise AudioProductionError(
                f"What the app keeps in {state_path(data)} changed since this was read, at revision "
                f"{state.revision}, so it was not saved. Read `read_app_state`, and change what it returns.",
                "state-changed",
            )
        return state, None

    return change_app_state(replace, data)[0]


def change_app_state[Result](
    change: Callable[[AppState], tuple[AppState, Result]], data: Path
) -> tuple[AppState, Result]:
    """Keep what `change` makes of what is kept for the audio of `data`, at its next revision, and return it with what
    else `change` returns. One process at a time changes it, so no change is made of a state another replaced."""
    path = state_path(data)
    if not path.parent.is_dir():
        # A change that is refused, as one naming a tab that is not open, makes nothing in the workspace.
        change(AppState())
    try:
        # The data directory's .gitignore leaves this folder out of a project's commits.
        make_data_directory(data)
        path.parent.mkdir(exist_ok=True)
        with locked(path):
            kept = read_app_state(data)
            changed, result = change(kept)
            changed = changed.model_copy(update={"revision": kept.revision + 1})
            write_atomically(path, changed.model_dump_json(indent=2))
    except OSError as error:
        raise AudioProductionError(
            f"Could not save the app's state to {path}: {error}. Check that the folder can be written."
        ) from None
    return changed, result


def _read[Model: BaseModel](path: Path, model: type[Model]) -> Model:
    try:
        # Read as another app replaces it, or the view would get the defaults and then save them over what was kept.
        return model.model_validate_json(read_atomically(path))
    except (OSError, ValueError):
        return model()
