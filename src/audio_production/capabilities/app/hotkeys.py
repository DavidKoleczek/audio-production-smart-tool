"""The keys that start and stop recordings while an app runs, whatever program is in front, as the person set them.

A key taken here reaches no other program, so a combination that programs commonly use for themselves is refused: it
takes a function key, or two modifiers.
"""

from collections.abc import Callable
from pathlib import Path
import sys
import threading
from typing import NamedTuple, Protocol

from audio_production.capabilities.app.settings import read_app_settings
from audio_production.schemas import HOTKEY_ACTIONS, AppHotkeys, HotkeyAction, HotkeyProblem, HotkeyProblems, Hotkeys

# As Windows numbers them, in RegisterHotKey's modifiers and in its virtual-key codes.
MODIFIERS = {"Alt": 0x1, "Ctrl": 0x2, "Shift": 0x4}
# Windows keeps F12 for debuggers.
FUNCTION_KEYS = {f"F{number}": 0x6F + number for number in range(1, 25) if number != 12}
KEYS = {
    **{chr(code): code for code in (*range(ord("0"), ord("9") + 1), *range(ord("A"), ord("Z") + 1))},
    **FUNCTION_KEYS,
    "Pause": 0x13,
    "PageUp": 0x21,
    "PageDown": 0x22,
    "End": 0x23,
    "Home": 0x24,
    "Insert": 0x2D,
}
# How long the keys are let go of each time they are held off, so they come back when the view that asked is gone.
HOLD_SECONDS = 2


class Keys(NamedTuple):
    modifiers: int
    key: int


class Listening(Protocol):
    """Keys taken from the system, until they are let go of."""

    @property
    def refused(self) -> set[HotkeyAction]:
        """Those the system did not give, since another program has them."""
        ...

    def close(self) -> None:
        """Let go of the keys, once what a press of one started is done."""
        ...


def supported() -> bool:
    """Whether the keys can be taken on this system, which is on Windows."""
    return sys.platform == "win32"


def listen(keys: dict[HotkeyAction, Keys], press: Callable[[HotkeyAction], None]) -> Listening:
    """Take `keys` from the system, and call `press` for each press of one, one at a time."""
    assert sys.platform == "win32"
    from audio_production.capabilities.app.windows_hotkeys import WindowsListening

    return WindowsListening(keys, press)


def parsed(text: str) -> Keys | None:
    """The keys `text` names, such as Ctrl+Alt+F9; None when it is not a combination that can be a hotkey."""
    *modifiers, key = text.split("+")
    known = key in KEYS and len(set(modifiers)) == len(modifiers) and all(each in MODIFIERS for each in modifiers)
    if not known or (key not in FUNCTION_KEYS and len(modifiers) < 2):
        return None
    return Keys(sum(MODIFIERS[each] for each in modifiers), KEYS[key])


class RecordingHotkeys:
    """The keys in the settings at `settings_path`, taken from the system between `start` and `close`."""

    def __init__(self, press: Callable[[HotkeyAction], None], settings_path: Path) -> None:
        self._press = press
        self._settings_path = settings_path
        self._lock = threading.Lock()
        self._started = False
        self._listening: Listening | None = None
        self._taken: Hotkeys | None = None
        self._problems: dict[HotkeyAction, HotkeyProblem] = {}
        self._held: threading.Timer | None = None

    def start(self) -> None:
        with self._lock:
            self._started = True
            self._take()

    def close(self) -> None:
        with self._lock:
            self._started = False
            self._let_go()

    def follow_settings(self) -> None:
        """Take the keys the settings now have, when they are others than those taken."""
        with self._lock:
            if self._held is None:
                self._take()

    def read(self, hold: bool) -> AppHotkeys:
        """Why each key that does not work does not. With `hold`, they are all let go of for `HOLD_SECONDS`, so the
        person can type one in the app that is taken now."""
        with self._lock:
            if hold and self._started:
                self._let_go()
                self._held = threading.Timer(HOLD_SECONDS, self._end_hold)
                self._held.daemon = True
                self._held.start()
            else:
                self._take()
            return AppHotkeys(supported=supported(), problems=HotkeyProblems(**self._problems))

    def _end_hold(self) -> None:
        with self._lock:
            # Another hold may have begun as this one ended.
            if self._held is threading.current_thread():
                self._take()

    def _take(self) -> None:
        if not self._started or not supported():
            return
        wanted = read_app_settings(self._settings_path).hotkeys
        # One that another program had is tried again, since that program may have closed.
        if self._listening is not None and wanted == self._taken and "taken" not in self._problems.values():
            return
        self._let_go()
        keys: dict[HotkeyAction, Keys] = {}
        problems: dict[HotkeyAction, HotkeyProblem] = {}
        for action in HOTKEY_ACTIONS:
            text = getattr(wanted, action)
            if text is None:
                continue
            combination = parsed(text)
            if combination is None:
                problems[action] = "not-a-hotkey"
            elif combination in keys.values():
                problems[action] = "used-twice"
            else:
                keys[action] = combination
        self._listening = listen(keys, self._press)
        self._taken = wanted
        for action in self._listening.refused:
            problems[action] = "taken"
        self._problems = problems

    def _let_go(self) -> None:
        if self._held is not None:
            self._held.cancel()
            self._held = None
        if self._listening is not None:
            self._listening.close()
            self._listening = None
