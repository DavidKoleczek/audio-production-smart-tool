"""What the calls to Windows' audio interfaces share. Nothing wraps those a recording needs for Python, so they are
called through ctypes, with each interface's methods by their place in its table."""

from collections.abc import Callable
import ctypes
from ctypes import wintypes
import functools
import sys
from typing import Any
import uuid

assert sys.platform == "win32"

CLSCTX_ALL = 23
S_OK = 0
E_NOINTERFACE = -2147467262


class Guid(ctypes.Structure):
    _fields_ = (("bytes", ctypes.c_ubyte * 16),)


def guid(text: str) -> Guid:
    return Guid.from_buffer_copy(uuid.UUID(text).bytes_le)


IUNKNOWN = guid("00000000-0000-0000-c000-000000000046")
IAGILE_OBJECT = guid("94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90")
DEVICE_ENUMERATOR = guid("bcde0395-e52f-467c-8e3d-c4579291692e")
IDEVICE_ENUMERATOR = guid("a95664d2-9614-4f35-a746-de8db63617e6")

_QueryInterface = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(Guid), ctypes.POINTER(ctypes.c_void_p)
)
_CountReference = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)
_Called = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)


class _Table(ctypes.Structure):
    _fields_ = (
        ("query_interface", _QueryInterface),
        ("add_reference", _CountReference),
        ("release", _CountReference),
        ("called", _Called),
    )


class Listener(ctypes.Structure):
    """An object of an interface with one method, which takes one argument, for Windows to call `then` through. It lives
    as long as whoever made it holds it, so it counts no references."""

    _fields_ = (("table", ctypes.POINTER(_Table)),)

    def __init__(self, interface: Guid, then: Callable[[], object]) -> None:
        def query_interface(this: int, wanted: Any, found: Any) -> int:
            # IAgileObject says that Windows may call this from any thread, without which it refuses it.
            known = any(bytes(wanted.contents) == bytes(each) for each in (IUNKNOWN, IAGILE_OBJECT, interface))
            found[0] = this if known else None
            return S_OK if known else E_NOINTERFACE

        def called(_this: int, _argument: int) -> int:
            then()
            return S_OK

        table = _Table(
            _QueryInterface(query_interface),
            _CountReference(lambda _this: 1),
            _CountReference(lambda _this: 1),
            _Called(called),
        )
        super().__init__(ctypes.pointer(table))


@functools.cache
def _ole32() -> ctypes.OleDLL:
    ole32 = ctypes.OleDLL("ole32")
    ole32.PropVariantClear.argtypes = (ctypes.c_void_p,)
    return ole32


@functools.cache
def _ole32_raw() -> ctypes.WinDLL:
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
    ole32.CoTaskMemFree.restype = None
    return ole32


def start_com() -> ctypes.OleDLL:
    """Start COM for every thread, and return the library it is in."""
    ole32 = _ole32()
    ole32.CoIncrementMTAUsage(ctypes.byref(ctypes.c_void_p()))
    return ole32


def free_com_memory(pointer: ctypes.c_void_p) -> None:
    """Release memory allocated by COM, such as an endpoint id string."""
    _ole32_raw().CoTaskMemFree(pointer)


def clear_prop_variant(variant: ctypes.Structure) -> None:
    """Release any memory held by a PROPVARIANT."""
    _ole32().PropVariantClear(ctypes.byref(variant))


def device_enumerator() -> ctypes.c_void_p:
    """An IMMDeviceEnumerator, once COM is started."""
    enumerator = ctypes.c_void_p()
    _ole32().CoCreateInstance(
        ctypes.byref(DEVICE_ENUMERATOR), None, CLSCTX_ALL, ctypes.byref(IDEVICE_ENUMERATOR), ctypes.byref(enumerator)
    )
    return enumerator


def method(interface: ctypes.c_void_p, index: int, *types: Any) -> Callable[..., int]:
    """The method at `index` in a COM interface's table, taking arguments of `types`. A call that fails raises
    OSError."""
    table = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    called = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[index])
    return lambda *arguments: called(interface, *arguments)


def release(*interfaces: ctypes.c_void_p) -> None:
    """Let go of COM interfaces, and of those among them that were never given."""
    for interface in interfaces:
        if interface:
            table = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            _CountReference(table[2])(interface)
