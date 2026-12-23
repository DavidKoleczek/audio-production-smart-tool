"""The process a recording is made in, with what it records faked to do what the command line names."""

from collections.abc import Generator
import contextlib
import itertools
import os
from pathlib import Path
import sys
import time

import numpy as np
import pytest

from audio_production import lib
from audio_production.capabilities.record_audio import record_audio, recorder
from audio_production.capabilities.record_audio.capturing import BLOCK, Block, Source

# Faster than the audio plays, so a test waits little.
BLOCK_SECONDS = 0.005
UNPLUGGED_AFTER = 25
LOUDNESS = 0.5
PROGRAMS = ("Browser", "Game: 2")
# In blocks.
SECOND_FROM, SECOND_TO = 10, 20


def command(behavior: str) -> list[str]:
    """What records with its source faked, in place of `record_audio.RECORDER`: one that `plays` until it is stopped,
    that plays `programs` until it is stopped, the second of them from `SECOND_FROM` to `SECOND_TO`, that is `unplugged`
    after `UNPLUGGED_AFTER` blocks, or that is `refused` by the system without a word."""
    return [sys.executable, str(Path(__file__)), behavior]


@contextlib.contextmanager
def open_source(device: str | None) -> Generator[Source]:
    if sys.argv[1] == "refused":
        raise AssertionError
    # As a headset's microphone has one channel.
    channels = 2 if device is None else 1
    blocks = itertools.count(1)

    def read() -> Block:
        begun = time.perf_counter()
        time.sleep(BLOCK_SECONDS)
        number = next(blocks)
        if number > UNPLUGGED_AFTER and sys.argv[1] == "unplugged":
            raise RuntimeError("Error 0x88890004")
        audio = np.full((BLOCK, channels), LOUDNESS, dtype=np.float32)
        programs = {}
        if sys.argv[1] == "programs":
            first, second = PROGRAMS
            programs = {first: audio / 2} | ({second: audio / 2} if SECOND_FROM < number <= SECOND_TO else {})
        return Block(begun, audio, programs)

    yield Source(channels, read)


if __name__ == "__main__":
    if sys.argv[1] == "abandoned":
        # A process that starts a recording and is then killed, which stops nothing first.
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(record_audio, "RECORDER", command("plays"))
            lib.record_audio(source="computer", name="abandoned", workspace=Path(sys.argv[2]))
            time.sleep(0.2)
            os._exit(1)
    raise SystemExit(recorder.record(open_source))
