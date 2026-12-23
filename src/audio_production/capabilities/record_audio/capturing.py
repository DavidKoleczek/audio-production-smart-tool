"""What a recording is taken from: the audio inputs of this computer, and what it plays."""

from collections.abc import Callable, Generator, Mapping
import contextlib
import functools
import sys
import time
from types import MappingProxyType, ModuleType
from typing import NamedTuple

import numpy as np

from audio_production.schemas import AudioProductionError, RecordingDevice, RecordingDevices

SAMPLE_RATE = 48_000
# How many frames of a microphone SoundCard reads at a time: 40 ms.
BLOCK = 1920
# How many the system hands it at once.
HANDED = 1024


class Block(NamedTuple):
    """Some of the audio of a source."""

    time: float
    """When the first of it was heard, in seconds of `time.perf_counter`."""
    audio: np.ndarray
    """32-bit float frames of the source's channels."""
    programs: Mapping[str, np.ndarray] = MappingProxyType({})
    """What each program played of it, each as long as `audio`, by the program's name. One that played nothing is left
    out, and so is every program where the system does not tell them apart."""


class Source(NamedTuple):
    """Audio as it comes, to be read on the thread that opened it."""

    channels: int
    read: Callable[[], Block | None]
    """What came since the last read, waiting for some; None when nothing came for a while."""


def list_recording_devices() -> RecordingDevices:
    """The audio inputs connected now, and the one the system uses when none is picked."""
    soundcard = _soundcard()
    devices = [RecordingDevice(id=str(each.id), name=each.name) for each in soundcard.all_microphones()]
    try:
        default = str(soundcard.default_microphone().id) if devices else None
    except (RuntimeError, IndexError):
        # Inputs are connected, and the system has none of them as its default.
        default = None
    return RecordingDevices(devices=devices, default=default)


def recording_device(wanted: str | None) -> RecordingDevice:
    """The audio input whose id or name is `wanted`, whatever the case of the name, or the system's default."""
    known = list_recording_devices()
    for device in known.devices:
        if device.id == (wanted or known.default) or (wanted and device.name.casefold() == wanted.casefold()):
            return device
    if not known.devices:
        raise AudioProductionError("No microphone or other audio input is connected. Connect one.", "no-microphone")
    names = ", ".join(device.name for device in known.devices)
    missing = f"The audio input {wanted!r} is not connected" if wanted else "The system has no default audio input"
    raise AudioProductionError(
        f"{missing}. The ones that are: {names}. Pass one as device (--device).", "no-such-device"
    )


@contextlib.contextmanager
def microphone(device: str) -> Generator[Source]:
    """The audio input with the id `device`."""
    if sys.platform == "win32":
        from audio_production.capabilities.record_audio.windows_audio import microphone_audio

        with microphone_audio(device, SAMPLE_RATE) as (channels, read):
            yield Source(channels, lambda: Block(time.perf_counter(), read()[:, :channels]))
        return
    found = next((each for each in _soundcard().all_microphones() if str(each.id) == device), None)
    if found is None:
        raise AudioProductionError("The microphone was disconnected before it could be recorded.", "no-such-device")
    channels = min(found.channels, 2)
    with found.recorder(SAMPLE_RATE, channels=channels, blocksize=HANDED) as recorder:
        yield Source(channels, lambda: Block(time.perf_counter(), recorder.record(BLOCK)))


@contextlib.contextmanager
def computer() -> Generator[Source]:
    """Everything the computer plays: on every output on Windows, by program as well, and on the default one on Linux."""
    if sys.platform == "win32":
        from audio_production.capabilities.record_audio.splitting import CHANNELS
        from audio_production.capabilities.record_audio.windows_computer import computer_audio

        with computer_audio(SAMPLE_RATE) as read:
            yield Source(CHANNELS, lambda: Block(*split) if (split := read()) else None)
    elif sys.platform == "darwin":
        raise AudioProductionError(
            "Recording what the computer plays does not work on macOS yet. Install a loopback device, such as "
            "BlackHole, play to it, and record it as the microphone.",
            "not-supported",
        )
    else:
        soundcard = _soundcard()
        # PulseAudio and PipeWire have an input for each output, named after it.
        monitor = soundcard.get_microphone(f"{soundcard.default_speaker().id}.monitor", include_loopback=True)
        with monitor.recorder(SAMPLE_RATE, channels=2, blocksize=HANDED) as recorder:
            yield Source(2, lambda: Block(time.perf_counter(), recorder.record(BLOCK)))


@functools.cache
def _soundcard() -> ModuleType:
    if sys.platform == "win32":
        import ctypes

        # SoundCard starts COM on the thread that imports it, and COM would end for every thread once that one does.
        ctypes.OleDLL("ole32").CoIncrementMTAUsage(ctypes.byref(ctypes.c_void_p()))
    try:
        # Imported once it is needed, since on Linux importing it connects to the sound server.
        import soundcard
    except (OSError, AssertionError) as error:
        raise AudioProductionError(
            f"The system's audio could not be reached: {str(error) or type(error).__name__}. On Linux, recording needs "
            "PulseAudio, or PipeWire with its PulseAudio service.",
            "recording-failed",
        ) from None
    return soundcard
