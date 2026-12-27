from collections.abc import Callable, Iterator
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import imageio_ffmpeg
import keyring
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError
import pytest

from audio_production.capabilities.app import hotkeys
from audio_production.schemas import HotkeyAction
from audio_production.shared import trash


@pytest.fixture(autouse=True)
def config_directory(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The per-user config location every test sees, so none reads or writes the app settings of whoever runs it."""
    config = tmp_path_factory.mktemp("config")
    monkeypatch.setenv("APPDATA", str(config))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    if sys.platform == "darwin":
        monkeypatch.setenv("HOME", str(config))
    return config


@pytest.fixture(autouse=True)
def state_directory(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The per-user state location every test sees, so none reads or writes what an agent provider keeps for whoever
    runs it. On macOS it is the config location's."""
    state = tmp_path_factory.mktemp("state")
    monkeypatch.setenv("LOCALAPPDATA", str(state))
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    return state


@pytest.fixture(autouse=True)
def trashed(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The trash every test sees, a folder with what was deleted in it, so none fills that of whoever runs it."""
    folder = tmp_path_factory.mktemp("trash")

    def send(path: Path) -> None:
        shutil.move(path, folder / path.name)

    monkeypatch.setattr(trash, "send", send)
    return folder


class MemoryKeyring(KeyringBackend):
    """A credential store that lasts as long as a test."""

    priority = 1

    def __init__(self) -> None:
        super().__init__()
        self.kept: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.kept.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.kept[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.kept:
            raise PasswordDeleteError(username)
        del self.kept[(service, username)]


@pytest.fixture(autouse=True)
def no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test, and no process a test starts, has the ElevenLabs API key of whoever runs it, or reads or writes their
    credential store."""
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")


@pytest.fixture
def credential_store() -> Iterator[MemoryKeyring]:
    """A credential store of the test's own, in place of the one that keeps nothing."""
    before = keyring.get_keyring()
    store = MemoryKeyring()
    keyring.set_keyring(store)
    yield store
    keyring.set_keyring(before)


class SystemHotkeys:
    """The system's hotkeys, each given to the first that asks: an app, or one of the `others` running."""

    def __init__(self) -> None:
        self.others: set[str] = set()
        self._taken: dict[hotkeys.Keys, Callable[[], None]] = {}

    def listen(self, keys: dict[HotkeyAction, hotkeys.Keys], press: Callable[[HotkeyAction], None]) -> SimpleNamespace:
        held = {*self._taken, *(hotkeys.parsed(each) for each in self.others)}
        given = {combination: action for action, combination in keys.items() if combination not in held}
        for combination, action in given.items():
            self._taken[combination] = lambda action=action: press(action)

        def close() -> None:
            for combination in given:
                del self._taken[combination]

        return SimpleNamespace(refused=set(keys) - set(given.values()), close=close)

    def press(self, text: str) -> bool:
        """Press the keys `text` names, and return whether an app had them."""
        keys = hotkeys.parsed(text)
        pressed = self._taken.get(keys) if keys else None
        if pressed is not None:
            pressed()
        return pressed is not None


@pytest.fixture(autouse=True)
def system_hotkeys(monkeypatch: pytest.MonkeyPatch) -> SystemHotkeys:
    """The hotkeys every test sees, so none takes any from whoever runs it."""
    system = SystemHotkeys()
    monkeypatch.setattr(hotkeys, "supported", lambda: True)
    monkeypatch.setattr(hotkeys, "listen", system.listen)
    return system


def tone(path: Path, seconds: float = 1, silence: float = 0) -> Path:
    """Make an audio file at `path`, in the format its name ends in: a tone that peaks at 1/8 of full scale, then
    silence."""
    path.parent.mkdir(parents=True, exist_ok=True)
    source = f"sine=frequency=440:duration={seconds}"
    padded = ["-af", f"apad=pad_dur={silence}"] if silence else []
    # ffmpeg reads commands from its stdin unless it is given none, and a detached run's process is sent its request
    # there.
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i", source, *padded, str(path)],
        stdin=subprocess.DEVNULL,
        check=True,
    )
    return path
