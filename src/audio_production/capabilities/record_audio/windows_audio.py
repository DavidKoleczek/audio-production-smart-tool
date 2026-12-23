"""Audio as Windows captures it: what one of its processes plays, what every one plays, and what a microphone hears.

What WASAPI and the libraries over it call loopback is of one output, and misses a program that plays on another. This
is its process loopback, which is of processes and not of an output:
https://learn.microsoft.com/windows/win32/api/audioclientactivationparams/ns-audioclientactivationparams-audioclient_process_loopback_params

A microphone is read the same way, and not through SoundCard, which refuses one whose format Windows gives as a plain
WAVEFORMATEX, as it does for some headsets.
"""

from collections.abc import Callable, Generator, Iterable
import contextlib
import ctypes
from ctypes import wintypes
import functools
import os
import sys
import threading
import time
from typing import NamedTuple

import numpy as np

from audio_production.capabilities.record_audio.splitting import CHANNELS, PACKET_FRAMES, Packet, silent_audio
from audio_production.capabilities.record_audio.windows_com import (
    CLSCTX_ALL,
    S_OK,
    Guid,
    Listener,
    clear_prop_variant,
    device_enumerator,
    guid,
    method,
    release,
    start_com,
)
from audio_production.schemas import AudioProductionError

assert sys.platform == "win32"

DEVICE = "VAD\\Process_Loopback"
FRAME_BYTES = CHANNELS * 4
ACTIVATE_SECONDS = 10
# How long to wait for audio before answering with none, so a reader told to stop can.
PACKET_MILLISECONDS = 100
# How many microphone frames to batch per read: 40 ms, matching SoundCard's block size and peak cadence.
MICROPHONE_BLOCK_FRAMES = PACKET_FRAMES * 4

VT_BLOB = 65
PROCESS_LOOPBACK = 1
INCLUDE_PROCESS_TREE = 0
EXCLUDE_PROCESS_TREE = 1
SHARED = 0
# AUDCLNT_STREAMFLAGS_LOOPBACK, EVENTCALLBACK, and AUTOCONVERTPCM with SRC_DEFAULT_QUALITY, which has Windows give a
# microphone's audio in the format asked for, whatever its own.
LOOPBACK = 0x00020000
EVENTS = 0x00040000
CONVERTED = 0x80000000 | 0x08000000
# How much of a microphone Windows holds for a reader that is late, in its units of 100 ns: 2 seconds.
MICROPHONE_HELD = 20_000_000
# How many of those units a second has, which the time of a packet is given in as well.
UNITS = 10_000_000
STGM_READ = 0
BUFFER_SILENT = 0x2
IEEE_FLOAT = 3


class _Blob(ctypes.Structure):
    _fields_ = (("size", wintypes.ULONG), ("data", ctypes.c_void_p))


class _PropVariant(ctypes.Structure):
    _fields_ = (("type", wintypes.USHORT), ("reserved", wintypes.USHORT * 3), ("blob", _Blob))


class _ActivationParams(ctypes.Structure):
    _fields_ = (("type", wintypes.DWORD), ("process", wintypes.DWORD), ("mode", wintypes.DWORD))


class _WaveFormat(ctypes.Structure):
    _pack_ = 1
    _fields_ = (
        ("tag", wintypes.WORD),
        ("channels", wintypes.WORD),
        ("rate", wintypes.DWORD),
        ("bytes_per_second", wintypes.DWORD),
        ("frame_bytes", wintypes.WORD),
        ("sample_bits", wintypes.WORD),
        ("extra_bytes", wintypes.WORD),
    )


class _PropertyKey(ctypes.Structure):
    _fields_ = (("group", Guid), ("id", wintypes.DWORD))


ICOMPLETION_HANDLER = guid("41d949ab-9862-444a-80f6-c261334da5eb")
IAUDIO_CLIENT = guid("1cb9ad4c-dbfa-4c32-b178-c2f568a703b2")
IAUDIO_CAPTURE_CLIENT = guid("c8adbd64-e71e-48a0-a4de-185c395cd317")
# PKEY_AudioEngine_DeviceFormat, the format of the device itself.
DEVICE_FORMAT = _PropertyKey(guid("f19f064d-082c-4e27-bc73-6882a1bb8e4c"), 0)


@functools.cache
def kernel() -> ctypes.WinDLL:
    """The library events are in."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.SetEvent.argtypes = (wintypes.HANDLE,)
    kernel32.SetEvent.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.WaitForMultipleObjects.argtypes = (wintypes.DWORD, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD)
    kernel32.WaitForMultipleObjects.restype = wintypes.DWORD
    return kernel32


@functools.cache
def _mmdevapi() -> ctypes.OleDLL:
    return ctypes.OleDLL("mmdevapi")


@functools.cache
def _avrt() -> ctypes.WinDLL:
    avrt = ctypes.WinDLL("avrt")
    avrt.AvSetMmThreadCharacteristicsW.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD))
    avrt.AvSetMmThreadCharacteristicsW.restype = wintypes.HANDLE
    avrt.AvRevertMmThreadCharacteristics.argtypes = (wintypes.HANDLE,)
    avrt.AvRevertMmThreadCharacteristics.restype = wintypes.BOOL
    return avrt


class Capture:
    """The audio an IAudioClient takes, in 32-bit float frames of `CHANNELS` samples at `rate`, from when it is made to
    when it is closed. `held` of it is kept for a reader that is late."""

    def __init__(self, client: ctypes.c_void_p, flags: int, held: int, rate: int) -> None:
        self._kernel = kernel()
        self._client, self._capture = client, ctypes.c_void_p()
        wave_format = _WaveFormat(IEEE_FLOAT, CHANNELS, rate, rate * FRAME_BYTES, FRAME_BYTES, 32, 0)
        # IAudioClient's Initialize, SetEventHandle, GetService, and Start.
        method(
            client, 3, ctypes.c_int, wintypes.DWORD, ctypes.c_int64, ctypes.c_int64, ctypes.c_void_p, ctypes.c_void_p
        )(SHARED, flags | EVENTS, held, 0, ctypes.byref(wave_format), None)
        self.arrived: int = self._kernel.CreateEventW(None, False, False, None)
        """The event Windows sets as each packet comes."""
        method(client, 13, wintypes.HANDLE)(self.arrived)
        method(client, 14, ctypes.c_void_p, ctypes.c_void_p)(
            ctypes.byref(IAUDIO_CAPTURE_CLIENT), ctypes.byref(self._capture)
        )
        # IAudioCaptureClient's GetBuffer, ReleaseBuffer, and GetNextPacketSize.
        self._get_buffer = method(self._capture, 3, *[ctypes.c_void_p] * 5)
        self._release_buffer = method(self._capture, 4, wintypes.UINT)
        self._next_packet_size = method(self._capture, 5, ctypes.c_void_p)
        # Preallocated out-parameters avoid per-packet ctypes allocations on the 10 ms capture loop.
        self._waiting = wintypes.UINT()
        self._data = ctypes.c_void_p()
        self._frames = wintypes.UINT()
        self._flags = wintypes.DWORD()
        self._time = ctypes.c_uint64()
        self._waiting_ref = ctypes.byref(self._waiting)
        self._data_ref = ctypes.byref(self._data)
        self._frames_ref = ctypes.byref(self._frames)
        self._flags_ref = ctypes.byref(self._flags)
        self._time_ref = ctypes.byref(self._time)
        method(client, 10)()

    def packets(self) -> list[Packet]:
        """What came since the last call, without waiting."""
        packets: list[Packet] = []
        waiting, data, frames, flags, timestamp = self._waiting, self._data, self._frames, self._flags, self._time
        while True:
            self._next_packet_size(self._waiting_ref)
            if not waiting.value:
                return packets
            self._get_buffer(self._data_ref, self._frames_ref, self._flags_ref, None, self._time_ref)
            frame_count = frames.value
            if flags.value & BUFFER_SILENT or data.value is None:
                self._release_buffer(frame_count)
                audio = silent_audio(frame_count)
            else:
                taken = ctypes.string_at(data.value, frame_count * FRAME_BYTES)
                self._release_buffer(frame_count)
                audio = np.frombuffer(taken, dtype=np.float32).reshape(-1, CHANNELS)
            packets.append(Packet(timestamp.value / UNITS, audio))

    def wait(self, milliseconds: int = PACKET_MILLISECONDS) -> bool:
        """Wait for a packet, or for `milliseconds`, returning whether one arrived."""
        return bool(self._kernel.WaitForSingleObject(self.arrived, milliseconds) == 0)

    def close(self) -> None:
        # IAudioClient's Stop, which fails for a device that is gone.
        with contextlib.suppress(OSError):
            method(self._client, 11)()
        release(self._capture, self._client)
        self._kernel.CloseHandle(self.arrived)


class _PendingLoopback(NamedTuple):
    completed: threading.Event
    # Held alive until `ActivateAudioInterfaceAsync` completes so ctypes does not free them mid-call.
    handler: Listener
    params: _ActivationParams
    activation: _PropVariant
    operation: ctypes.c_void_p


def everything(rate: int) -> Capture:
    """What every process but this one plays, silence included. Windows holds 10 ms of it, and drops what is not read by
    then without saying so."""
    return Capture(_loopback(os.getpid(), EXCLUDE_PROCESS_TREE), LOOPBACK, held=0, rate=rate)


def process(pid: int, rate: int) -> Capture:
    """What one process plays, as `everything` does. It can have what the processes it started play as well."""
    return Capture(_loopback(pid, INCLUDE_PROCESS_TREE), LOOPBACK, held=0, rate=rate)


def processes(pids: Iterable[int], rate: int) -> dict[int, Capture]:
    """Open process loopbacks for all `pids` in parallel, skipping any that ended or could not be opened."""
    pending: list[tuple[int, _PendingLoopback]] = []
    for pid in pids:
        with contextlib.suppress(OSError, AudioProductionError):
            pending.append((pid, _start_loopback(pid, INCLUDE_PROCESS_TREE)))
    deadline = time.monotonic() + ACTIVATE_SECONDS
    captures: dict[int, Capture] = {}
    for pid, started in pending:
        with contextlib.suppress(OSError, AudioProductionError):
            captures[pid] = Capture(_finish_loopback(started, deadline), LOOPBACK, held=0, rate=rate)
    return captures


@contextlib.contextmanager
def microphone_audio(device: str, rate: int) -> Generator[tuple[int, Callable[[], np.ndarray]]]:
    """Takes what the audio input with the id `device` hears while the block runs. Gives how many channels the input
    has, and what returns the audio that came since it was last called, none when nothing came for a while. An input
    with one channel has it in each of `CHANNELS`. Enter it and read it on one thread, which does little else."""
    start_com()
    enumerator, found, client = device_enumerator(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        # IMMDeviceEnumerator's GetDevice, and IMMDevice's Activate.
        method(enumerator, 5, wintypes.LPCWSTR, ctypes.c_void_p)(device, ctypes.byref(found))
        method(found, 3, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)(
            ctypes.byref(IAUDIO_CLIENT), CLSCTX_ALL, None, ctypes.byref(client)
        )
        channels = _channels(found)
    finally:
        release(found, enumerator)
    capture = Capture(client, CONVERTED, held=MICROPHONE_HELD, rate=rate)

    def read() -> np.ndarray:
        blocks: list[np.ndarray] = []
        frames = 0
        deadline = time.monotonic() + PACKET_MILLISECONDS / 1000
        while frames < MICROPHONE_BLOCK_FRAMES:
            timeout_ms = max(0, int((deadline - time.monotonic()) * 1000)) if frames else PACKET_MILLISECONDS
            if frames and not timeout_ms:
                break
            if not capture.wait(timeout_ms):
                break
            for packet in capture.packets():
                blocks.append(packet.audio)
                frames += len(packet.audio)
        if not blocks:
            return np.empty((0, CHANNELS), dtype=np.float32)
        return blocks[0] if len(blocks) == 1 else np.concatenate(blocks)

    with pro_audio_thread():
        try:
            yield channels, read
        finally:
            capture.close()


@contextlib.contextmanager
def pro_audio_thread() -> Generator[None]:
    """Have Windows wake this thread in time however busy the computer is, reverting when the block ends."""
    task = _avrt().AvSetMmThreadCharacteristicsW("Pro Audio", ctypes.byref(wintypes.DWORD()))
    try:
        yield
    finally:
        if task:
            _avrt().AvRevertMmThreadCharacteristics(task)


def _channels(device: ctypes.c_void_p) -> int:
    """How many channels an IMMDevice has, at most `CHANNELS`. What it is converted to does not say."""
    store, value = ctypes.c_void_p(), _PropVariant()
    try:
        # IMMDevice's OpenPropertyStore, and IPropertyStore's GetValue.
        method(device, 4, wintypes.DWORD, ctypes.c_void_p)(STGM_READ, ctypes.byref(store))
        method(store, 5, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(DEVICE_FORMAT), ctypes.byref(value))
        if value.type != VT_BLOB or value.blob.size < ctypes.sizeof(_WaveFormat):
            return CHANNELS
        return min(_WaveFormat.from_address(value.blob.data).channels, CHANNELS)
    finally:
        clear_prop_variant(value)
        release(store)


def _start_loopback(pid: int, mode: int) -> _PendingLoopback:
    completed = threading.Event()
    handler = Listener(ICOMPLETION_HANDLER, completed.set)
    params = _ActivationParams(PROCESS_LOOPBACK, pid, mode)
    activation = _PropVariant(type=VT_BLOB, blob=_Blob(ctypes.sizeof(params), ctypes.addressof(params)))
    operation = ctypes.c_void_p()
    try:
        _mmdevapi().ActivateAudioInterfaceAsync(
            ctypes.c_wchar_p(DEVICE),
            ctypes.byref(IAUDIO_CLIENT),
            ctypes.byref(activation),
            ctypes.byref(handler),
            ctypes.byref(operation),
        )
    except OSError as error:
        release(operation)
        raise AudioProductionError(
            f"Windows did not give the audio the computer plays: {error}. It takes Windows 10 version 2004 or later.",
            "recording-failed",
        ) from None
    return _PendingLoopback(completed, handler, params, activation, operation)


def _finish_loopback(pending: _PendingLoopback, deadline: float) -> ctypes.c_void_p:
    client, result = ctypes.c_void_p(), ctypes.c_long()
    try:
        if not pending.completed.wait(max(0.0, deadline - time.monotonic())):
            raise OSError("it did not answer")
        # IActivateAudioInterfaceAsyncOperation's GetActivateResult.
        method(pending.operation, 3, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(result), ctypes.byref(client))
        if result.value != S_OK:
            raise ctypes.WinError(result.value)
    except OSError as error:
        raise AudioProductionError(
            f"Windows did not give the audio the computer plays: {error}. It takes Windows 10 version 2004 or later.",
            "recording-failed",
        ) from None
    finally:
        release(pending.operation)
    return client


def _loopback(pid: int, mode: int) -> ctypes.c_void_p:
    """An IAudioClient on what a process and those it started play, or on what every other plays."""
    return _finish_loopback(_start_loopback(pid, mode), time.monotonic() + ACTIVATE_SECONDS)
