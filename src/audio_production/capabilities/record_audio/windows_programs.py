"""The programs that play audio on Windows: the processes with an audio session, and the name each program goes by."""

from collections.abc import Iterator
import contextlib
import ctypes
from ctypes import wintypes
import functools
from pathlib import PureWindowsPath
import sys
import threading

from audio_production.capabilities.record_audio.windows_com import (
    CLSCTX_ALL,
    Listener,
    device_enumerator,
    free_com_memory,
    guid,
    method,
    release,
)

assert sys.platform == "win32"

RENDER = 0
ACTIVE = 1
ISESSION_MANAGER = guid("77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f")
ISESSION_CONTROL = guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d")
ISESSION_NOTIFICATION = guid("641dd20b-4d41-49cc-aba3-174b9477bb08")

EVERY_PROCESS = 0x2
QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259
ERROR_ACCESS_DENIED = 5
LONGEST_PATH = 32768
# What programs show web pages with. It plays their audio, so its own name says nothing of them.
WEB_VIEW = "msedgewebview2.exe"


class _ProcessEntry(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("id", wintypes.DWORD),
        ("heap", ctypes.c_void_p),
        ("module", wintypes.DWORD),
        ("threads", wintypes.DWORD),
        ("parent", wintypes.DWORD),
        ("priority", wintypes.LONG),
        ("flags", wintypes.DWORD),
        ("file", wintypes.WCHAR * 260),
    )


@functools.cache
def _kernel32() -> ctypes.WinDLL:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    for call in (kernel32.Process32FirstW, kernel32.Process32NextW):
        call.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ProcessEntry))
        call.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    return kernel32


@functools.cache
def _version() -> ctypes.WinDLL:
    version = ctypes.WinDLL("version")
    version.GetFileVersionInfoSizeW.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD))
    version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version.GetFileVersionInfoW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p)
    version.GetFileVersionInfoW.restype = wintypes.BOOL
    version.VerQueryValueW.argtypes = (
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.UINT),
    )
    version.VerQueryValueW.restype = wintypes.BOOL
    return version


def process_alive(pid: int) -> bool:
    """Whether `pid` is still running, without snapshotting every process on the machine."""
    kernel32 = _kernel32()
    handle = kernel32.OpenProcess(QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        # Protected or elevated processes refuse even limited queries while running.
        return ctypes.get_last_error() == ERROR_ACCESS_DENIED
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


class Processes:
    """The processes running now, each with its file and the one that started it."""

    def __init__(self) -> None:
        kernel32 = _kernel32()
        self._files: dict[int, str] = {}
        self._parents: dict[int, int] = {}
        snapshot = kernel32.CreateToolhelp32Snapshot(EVERY_PROCESS, 0)
        entry = _ProcessEntry(size=ctypes.sizeof(_ProcessEntry))
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            self._files[entry.id] = entry.file
            self._parents[entry.id] = entry.parent
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        kernel32.CloseHandle(snapshot)

    def __contains__(self, pid: int) -> bool:
        return pid in self._files

    def started_by(self, pid: int) -> list[int]:
        """The processes that started this one, the nearest first. A process that has ended can have given its id to
        another since, which then shows in its place."""
        found: list[int] = []
        while (pid := self._parents.get(pid, 0)) in self._files and pid not in found and pid:
            found.append(pid)
        return found

    def program(self, pid: int) -> str:
        """The name of the program a process is of, as its file describes it."""
        web_view = self._files.get(pid, "").casefold() == WEB_VIEW
        of = pid
        if web_view:
            others = (each for each in self.started_by(pid) if self._files[each].casefold() != WEB_VIEW)
            of = next(others, pid)
        path = _path(of)
        return (_described(path) if path else None) or PureWindowsPath(self._files.get(of, f"Process {of}")).stem


class Sessions:
    """The audio sessions on every output. A process has one from when it first gets ready to play."""

    def __init__(self) -> None:
        self.started = threading.Event()
        """Set as a session starts on an output seen by `processes`."""
        self._listener = Listener(ISESSION_NOTIFICATION, self.started.set)
        self._enumerator = device_enumerator()
        self._managers: dict[str, ctypes.c_void_p] = {}

    def processes(self) -> set[int]:
        """The processes that have a session. Those of the sounds Windows itself plays do not say which they are."""
        self.started.clear()
        found: set[int] = set()
        active: set[str] = set()
        # An output can be disconnected at any point, and is not there the next time.
        for name, device in _outputs(self._enumerator):
            active.add(name)
            with contextlib.suppress(OSError):
                if name not in self._managers:
                    self._managers[name] = self._followed(device)
                found |= _session_processes(self._managers[name])
        for name in list(self._managers):
            if name not in active:
                self._release_manager(self._managers.pop(name))
        return found

    def close(self) -> None:
        for manager in self._managers.values():
            self._release_manager(manager)
        self._managers.clear()
        release(self._enumerator)

    def _release_manager(self, manager: ctypes.c_void_p) -> None:
        with contextlib.suppress(OSError):
            # IAudioSessionManager2's UnregisterSessionNotification.
            method(manager, 7, ctypes.c_void_p)(ctypes.byref(self._listener))
        release(manager)

    def _followed(self, device: ctypes.c_void_p) -> ctypes.c_void_p:
        manager = ctypes.c_void_p()
        # IMMDevice's Activate, and IAudioSessionManager2's RegisterSessionNotification.
        method(device, 3, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)(
            ctypes.byref(ISESSION_MANAGER), CLSCTX_ALL, None, ctypes.byref(manager)
        )
        method(manager, 6, ctypes.c_void_p)(ctypes.byref(self._listener))
        return manager


def _outputs(enumerator: ctypes.c_void_p) -> Iterator[tuple[str, ctypes.c_void_p]]:
    """The outputs connected, each with its id."""
    devices, count = ctypes.c_void_p(), wintypes.UINT()
    # IMMDeviceEnumerator's EnumAudioEndpoints, IMMDeviceCollection's GetCount and Item, and IMMDevice's GetId.
    method(enumerator, 3, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p)(RENDER, ACTIVE, ctypes.byref(devices))
    method(devices, 3, ctypes.c_void_p)(ctypes.byref(count))
    for index in range(count.value):
        device, id = ctypes.c_void_p(), ctypes.c_void_p()
        with contextlib.suppress(OSError):
            method(devices, 4, wintypes.UINT, ctypes.c_void_p)(index, ctypes.byref(device))
            method(device, 5, ctypes.c_void_p)(ctypes.byref(id))
            assert id.value is not None
            name = ctypes.wstring_at(id.value)
            free_com_memory(id)
            yield name, device
        release(device)
    release(devices)


def _session_processes(manager: ctypes.c_void_p) -> set[int]:
    sessions, count = ctypes.c_void_p(), ctypes.c_int()
    # IAudioSessionManager2's GetSessionEnumerator, and IAudioSessionEnumerator's GetCount and GetSession.
    method(manager, 5, ctypes.c_void_p)(ctypes.byref(sessions))
    method(sessions, 3, ctypes.c_void_p)(ctypes.byref(count))
    found: set[int] = set()
    for index in range(count.value):
        session, control, pid = ctypes.c_void_p(), ctypes.c_void_p(), wintypes.DWORD()
        with contextlib.suppress(OSError):
            method(sessions, 4, ctypes.c_int, ctypes.c_void_p)(index, ctypes.byref(session))
            # IUnknown's QueryInterface, and IAudioSessionControl2's GetProcessId.
            method(session, 0, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(ISESSION_CONTROL), ctypes.byref(control))
            method(control, 14, ctypes.c_void_p)(ctypes.byref(pid))
        if pid.value:
            found.add(pid.value)
        release(control, session)
    release(sessions)
    return found


def _path(pid: int) -> str | None:
    """The file a process runs; None for one Windows does not let this one ask about."""
    kernel32 = _kernel32()
    process = kernel32.OpenProcess(QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        return None
    try:
        path, length = ctypes.create_unicode_buffer(LONGEST_PATH), wintypes.DWORD(LONGEST_PATH)
        known = kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(length))
        return path.value if known else None
    finally:
        kernel32.CloseHandle(process)


@functools.lru_cache(maxsize=256)
def _described(path: str) -> str | None:
    """What a program's file says it is, such as Microsoft Edge for msedge.exe; None when it does not say."""
    version = _version()
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return None
    information = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, information):
        return None

    def value(name: str) -> tuple[ctypes.c_void_p, int]:
        found, length = ctypes.c_void_p(), wintypes.UINT()
        version.VerQueryValueW(information, name, ctypes.byref(found), ctypes.byref(length))
        return found, length.value

    languages, length = value("\\VarFileInfo\\Translation")
    if not languages.value or length < ctypes.sizeof(wintypes.DWORD):
        return None
    language, code_page = (wintypes.WORD * 2).from_address(languages.value)
    description, length = value(f"\\StringFileInfo\\{language:04x}{code_page:04x}\\FileDescription")
    return (ctypes.wstring_at(description.value).strip() or None) if description.value and length else None
