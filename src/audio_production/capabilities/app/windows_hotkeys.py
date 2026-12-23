"""Hotkeys on Windows, which gives each combination to the one program that registers it first."""

from collections.abc import Callable
import ctypes
from ctypes import wintypes
import sys
import threading

from audio_production.capabilities.app.hotkeys import Keys
from audio_production.schemas import HotkeyAction

assert sys.platform == "win32"

# So keys held down are one press.
MOD_NOREPEAT = 0x4000
WM_QUIT = 0x0012
WM_HOTKEY = 0x0312


class WindowsListening:
    """The keys registered by a thread of their own, which Windows sends each press to."""

    def __init__(self, keys: dict[HotkeyAction, Keys], press: Callable[[HotkeyAction], None]) -> None:
        self.refused: set[HotkeyAction] = set()
        self._keys = keys
        self._press = press
        self._user32 = ctypes.WinDLL("user32")
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._listen, daemon=True)
        self._thread.start()
        self._ready.wait()

    def close(self) -> None:
        self._user32.PostThreadMessageW(self._thread.native_id, WM_QUIT, 0, 0)
        self._thread.join()

    def _listen(self) -> None:
        message = wintypes.MSG()
        # The thread has a queue, which `close` posts to, only once it has looked for a message.
        self._user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
        registered: dict[int, HotkeyAction] = {}
        for id, (action, (modifiers, key)) in enumerate(self._keys.items(), 1):
            if self._user32.RegisterHotKey(None, id, modifiers | MOD_NOREPEAT, key):
                registered[id] = action
            else:
                self.refused.add(action)
        self._ready.set()
        while self._user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY and message.wParam in registered:
                self._press(registered[message.wParam])
        for id in registered:
            self._user32.UnregisterHotKey(None, id)
