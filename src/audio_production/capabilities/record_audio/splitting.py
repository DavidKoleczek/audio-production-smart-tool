"""Takes what the computer plays apart by the program that plays it, from a stream of everything and one of each process.

Windows gives each stream in packets of 10 ms, and each has three faults that are put right here:

- The streams do not line up. Their times are up to 20 ms off, but the audio itself is the same in each, sample for
  sample, and a whole number of packets apart. So a stream is placed in another by where its audio is found there.
- A stream of several processes breaks as one of them starts or stops playing: some 30 ms of it are silent, and one to
  three packets of each process are missing. The stream of one process does not, so the others put back what was lost.
- The stream of a process can have the audio of processes it started, as a launcher's has its games'. What another
  stream has as well is taken out of it.
"""

from collections.abc import Hashable, Iterable
from dataclasses import dataclass, field
from typing import NamedTuple

import numpy as np

CHANNELS = 2
PACKET_FRAMES = 480
PACKET_SECONDS = 0.01
# The quietest sample that is not silence in 16 bits.
QUIETEST = 1 / np.iinfo(np.int16).max

# How many packets are compared to place a stream in another, and how far on each side of where its time puts it.
COMPARED = 5
NEAR = 4
# How much of a stream has to be found in another to be placed there. All of it is, less what the comparison is off by.
FOUND = 0.5
# The longest break looked for, and how many more or fewer packets than it has silent can be missing.
LONGEST_BREAK = 6
MISSING = 3
# How far a track can be from where its program is in what everything plays before some of it is left out or repeated.
# Less than that is put right while the program is silent.
ADRIFT = 5
# How many packets after one are looked at before it is given: 170 ms of them.
AHEAD = LONGEST_BREAK + COMPARED + NEAR + 2
# How many packets a stream waits for the others, when the computer is too busy to give them in time.
PATIENCE = 60
KEPT = 2 * PATIENCE
SHIFTS = tuple(sorted(range(-NEAR, NEAR + 1), key=abs))
# Shared read-only zero buffer so silent WASAPI packets avoid allocating and scanning zeros.
_SILENCE_MAX_FRAMES = PACKET_FRAMES * 16
_SILENCE = np.zeros((_SILENCE_MAX_FRAMES, CHANNELS), dtype=np.float32)
_SILENCE.flags.writeable = False
SILENT_PACKET = _SILENCE[:PACKET_FRAMES]


def silent_audio(frames: int) -> np.ndarray:
    """A read-only silent array of `frames` frames, shared without allocation for common packet sizes."""
    if frames == PACKET_FRAMES:
        return SILENT_PACKET
    if frames <= _SILENCE_MAX_FRAMES:
        return _SILENCE[:frames]
    audio = np.zeros((frames, CHANNELS), dtype=np.float32)
    audio.flags.writeable = False
    return audio


class Packet(NamedTuple):
    """The next of a stream."""

    time: float
    """When it was played, in seconds of `time.perf_counter`."""
    audio: np.ndarray
    """32-bit float frames of `CHANNELS` samples."""


class Split(NamedTuple):
    """What the computer played for a while, and what each program played of it."""

    time: float
    audio: np.ndarray
    programs: dict[str, np.ndarray]
    """Each as long as `audio`, by the program's name. One that played nothing is left out."""


class _Line:
    """Packets one after another, by their number from the first. Only the latest are kept, and only those with sound."""

    def __init__(self) -> None:
        self.end = 0
        self._first = 0
        self._sounds: dict[int, np.ndarray] = {}
        self._times: dict[int, float] = {}

    def add(self, time: float, audio: np.ndarray | None) -> None:
        if audio is not None:
            self._sounds[self.end] = audio
        self._times[self.end] = time
        self.end += 1

    @property
    def has_any_sound(self) -> bool:
        return bool(self._sounds)

    def packet(self, number: int) -> np.ndarray | None:
        return self._sounds.get(number)

    def time(self, number: int) -> float:
        """When a packet was played, for one that is not here from the time of the nearest that is."""
        exact = self._times.get(number)
        if exact is not None:
            return exact
        nearest = self._first if number < self._first else self.end - 1
        return self._times[nearest] + (number - nearest) * PACKET_SECONDS

    def has_sound(self, number: int, count: int) -> bool:
        sounds = self._sounds
        return any((number + index) in sounds for index in range(count))

    def audio(self, number: int, count: int) -> np.ndarray:
        """`count` packets from `number` on as one array, silent where none is here."""
        audio = np.zeros((count * PACKET_FRAMES, CHANNELS), dtype=np.float32)
        sounds = self._sounds
        for index in range(count):
            packet = sounds.get(number + index)
            if packet is not None:
                audio[index * PACKET_FRAMES : (index + 1) * PACKET_FRAMES] = packet
        return audio

    def add_into(self, target: np.ndarray, number: int, count: int, subtract: bool = False) -> None:
        """Add or subtract `count` packets from `number` on directly into `target`."""
        sounds = self._sounds
        for index in range(count):
            packet = sounds.get(number + index)
            if packet is not None:
                start = index * PACKET_FRAMES
                if subtract:
                    target[start : start + PACKET_FRAMES] -= packet
                else:
                    target[start : start + PACKET_FRAMES] += packet

    def forget(self, before: int) -> None:
        stop = min(before, self.end - 1)
        if stop <= self._first:
            return
        sounds, times = self._sounds, self._times
        for number in range(self._first, stop):
            sounds.pop(number, None)
            times.pop(number, None)
        self._first = stop


@dataclass
class _Place:
    """Where a stream is in another: its packet `number` is the other's `number + offset`."""

    offset: int
    found: bool = False
    """Whether its audio was found there, and not only its time."""
    looked: int = 0
    """The packet of the other before which it is not looked for again."""
    track: int | None = None
    """The offset its track has, which stays as it is while the program plays, so its track has no jumps."""
    timed_for: tuple[int, int] | None = None
    """`(number, missing)` for which `offset` was last computed by time, avoiding repeated lookups on the same packet."""


@dataclass(eq=False)
class _Stream:
    program: str | None
    """None for the stream of everything."""
    given: _Line = field(default_factory=_Line)
    """What Windows gave."""
    whole: _Line = field(default_factory=_Line)
    """That, with what was lost of it put back."""
    own: _Line = field(default_factory=_Line)
    """That, less what the streams in it have."""
    places: dict["_Stream", _Place] = field(default_factory=dict)
    """The streams that are in it, or for the stream of a process, that may be."""
    ended: bool = False
    _missing: int = 0
    """How many packets were put back more than there were silent, so far."""
    _rest: np.ndarray = field(default_factory=lambda: np.empty((0, CHANNELS), dtype=np.float32))

    def add(self, packets: Iterable[Packet]) -> None:
        for packet in packets:
            # Windows normally delivers exact `PACKET_FRAMES` packets, so avoid re-slicing when nothing is left over.
            if not self._rest.size and len(packet.audio) == PACKET_FRAMES:
                self._give(packet.time, packet.audio)
                continue
            audio = np.concatenate((self._rest, packet.audio)) if self._rest.size else packet.audio
            whole = len(audio) - len(audio) % PACKET_FRAMES
            for start in range(0, whole, PACKET_FRAMES):
                time = packet.time + (start - len(self._rest)) / PACKET_FRAMES * PACKET_SECONDS
                self._give(time, audio[start : start + PACKET_FRAMES])
            self._rest = audio[whole:]

    def _give(self, time: float, audio: np.ndarray) -> None:
        last = self.given.end - 1
        if self.given.packet(last) is not None:
            # Dropped as the stream broke, or since they were read too late.
            before = self.given.time(last)
            for index in range(min(round((time - before) / PACKET_SECONDS) - 1, LONGEST_BREAK)):
                self.given.add(before + (index + 1) * PACKET_SECONDS, None)
        audible = audio is not SILENT_PACKET and audio.base is not _SILENCE and bool(audio.any())
        self.given.add(time, audio if audible else None)

    def advance(self, visited: set["_Stream"]) -> None:
        """Work out `whole` and `own` as far as what was given allows, visiting each stream once per pass."""
        if self in visited:
            return
        visited.add(self)
        for stream in self.places:
            stream.advance(visited)
        while self._ready():
            number = self.whole.end
            for stream, place in list(self.places.items()):
                if stream.ended and number - place.offset > stream.own.end:
                    del self.places[stream]
            silent = self.given.packet(number - self._missing) is None
            if silent and self._sound_of_places(number) is not None:
                self._mend(number)
            else:
                if not silent:
                    self._look_for_places(number, self._missing, after_break=False)
                self._take(self.given.packet(number - self._missing))

    def forget(self) -> None:
        self.given.forget(self.whole.end - self._missing - KEPT)
        self.whole.forget(self.whole.end - KEPT)
        self.own.forget(self.own.end - KEPT)

    def _ready(self) -> bool:
        number = self.whole.end
        left = self.given.end - (number - self._missing)
        if left <= 0 or not self.places or self.ended or left > PATIENCE:
            return left > 0
        return left > AHEAD and all(
            stream.ended or stream.own.end > number - self._place(stream, number).offset + AHEAD
            for stream in self.places
        )

    def _place(self, stream: "_Stream", number: int) -> _Place:
        """Where a stream is, by its time until its audio was found."""
        place = self.places[stream]
        if not place.found and stream.own.end:
            key = (number, self._missing)
            if place.timed_for != key:
                place.offset = self._by_time(stream, number, self._missing)
                place.timed_for = key
        return place

    def _by_time(self, stream: "_Stream", number: int, missing: int) -> int:
        time = self.given.time(number - missing)
        own = stream.own
        last = own.end - 1
        about = last - round((own.time(last) - time) / PACKET_SECONDS)
        nearest = about - 2
        best_diff = abs(own.time(nearest) - time)
        for each in range(about - 1, about + 3):
            diff = abs(own.time(each) - time)
            if diff < best_diff:
                nearest, best_diff = each, diff
        return number - nearest

    def _sound_of_places(self, number: int) -> np.ndarray | None:
        """What the streams in this one have at `number`; None for silence. One that only may be in it counts once it was
        found there."""
        packets = [
            stream.own.packet(number - self._place(stream, number).offset)
            for stream, place in self.places.items()
            if place.found or self.program is None
        ]
        return _sum(packets)

    def _look_for_places(self, number: int, missing: int, after_break: bool) -> None:
        """Find the streams that are not placed yet by their audio, from `number` on, and after a break the others as
        well, since a stream can have lost some of its own in it."""
        span = COMPARED + 2 * NEAR
        base_start = number - NEAR
        given_window: np.ndarray | None = None
        residual = np.empty(0, dtype=np.float32)
        for stream, place in self.places.items():
            if not stream.own.has_any_sound or (not after_break and (place.found or number < place.looked)):
                continue
            if place.found:
                offset = place.offset
            elif not after_break:
                offset = self._place(stream, number).offset
            else:
                offset = self._by_time(stream, number, missing)
            if not stream.own.has_sound(number - offset, COMPARED):
                continue
            audio = stream.own.audio(number - offset, COMPARED)
            if np.abs(audio).max() < QUIETEST:
                continue
            place.looked = number + COMPARED
            if given_window is None:
                given_window = self.given.audio(base_start - missing, span)
                residual = np.empty_like(given_window)
            np.copyto(residual, given_window)
            for other, other_place in self.places.items():
                if other_place.found and other is not stream:
                    other.own.add_into(residual, base_start - other_place.offset, span, subtract=True)
            shift = _best_shift(residual, audio)
            place.found = shift is not None
            place.offset = offset + (shift or 0)

    def _mend(self, number: int) -> None:
        """Put back what was lost from `number` on, where this stream is silent and those in it are not."""
        start = number - self._missing
        silent = next(
            (count for count in range(1, LONGEST_BREAK + 1) if self.given.packet(start + count) is not None), None
        )
        if silent is None:
            # It does not end here, so there is nothing after it to tell by how much is missing.
            self._take(self._sound_of_places(number))
            return
        lost = self._lost(number, silent)
        missing = self._missing + lost - silent
        # What broke it can be a stream that starts here, which is only found after the break.
        self._look_for_places(number + lost + 2, missing, after_break=True)
        for index in range(lost):
            self._take(self._sound_of_places(number + index))
        self._missing = missing
        # The first packet after a break is faded in.
        whole = self._sound_of_places(number + lost)
        self._take(self.given.packet(start + silent) if whole is None else whole)

    def _lost(self, number: int, silent: int) -> int:
        """How many packets are missing from `number` on, where `silent` are silent: what the loudest stream found in this
        one played until it is heard here again."""
        # The packet after a break is faded in, so those after it are compared.
        heard = self.given.audio(number - self._missing + silent + 1, COMPARED)
        low, high = max(silent - MISSING, 1), silent + MISSING
        counts = sorted(range(low, high + 1), key=lambda each: abs(each - silent))
        loudest, energy = None, 0.0
        for stream, place in self.places.items():
            if not place.found or not stream.own.has_sound(number + silent + 1 - place.offset, COMPARED):
                continue
            audio = stream.own.audio(number + silent + 1 - place.offset, COMPARED)
            # One that others are in can have lost some of its own.
            each = float(np.vdot(audio, audio)) / (100 if stream.places else 1)
            if each > energy:
                loudest, energy = stream, each
        if loudest is None:
            return silent
        offset = self.places[loudest].offset
        span = loudest.own.audio(number + low + 1 - offset, high - low + COMPARED)
        lost = _best(
            {
                count: (heard, span[(count - low) * PACKET_FRAMES : (count - low + COMPARED) * PACKET_FRAMES])
                for count in counts
            }
        )
        return silent if lost is None else lost

    def _take(self, audio: np.ndarray | None) -> None:
        number = self.whole.end
        time = self.given.time(number - self._missing)
        self.whole.add(time, audio)
        if audio is None or not self.places:
            self.own.add(time, audio)
            return
        others = [stream.own.packet(number - place.offset) for stream, place in self.places.items() if place.found]
        taken = _sum(others)
        own = audio if taken is None else audio - taken
        self.own.add(time, own if np.abs(own).max() >= QUIETEST else None)


class Splitter:
    """Takes the packets of the streams as they come, and gives what was played by program."""

    def __init__(self) -> None:
        self._everything = _Stream(None)
        self._streams: dict[Hashable, _Stream] = {}
        self._starts: dict[Hashable, frozenset[Hashable]] = {}
        self._given = 0

    def start(self, process: Hashable, program: str, started_by: Iterable[Hashable] = ()) -> None:
        """Take in the stream of a process from now on. `started_by` are the processes that started it, whose streams may
        have its audio as well."""
        stream = _Stream(program)
        ancestors = frozenset(started_by)
        for other, other_stream in self._streams.items():
            if other in ancestors:
                other_stream.places[stream] = _Place(0)
            elif process in self._starts[other]:
                stream.places[other_stream] = _Place(0)
        self._streams[process] = stream
        self._starts[process] = ancestors
        self._everything.places[stream] = _Place(0)

    def end(self, process: Hashable) -> None:
        """No more comes of a process."""
        if stream := self._streams.pop(process, None):
            stream.ended = True
            self._starts.pop(process)

    def hear(self, process: Hashable | None, packets: Iterable[Packet]) -> None:
        """Take the next packets of a process's stream, or of everything's when it is None."""
        stream = self._everything if process is None else self._streams.get(process)
        if stream is not None:
            stream.add(packets)

    def take(self) -> Split | None:
        """What is worked out since the last time; None when nothing is."""
        everything = self._everything
        everything.advance(set())
        start, count = self._given, everything.whole.end - self._given
        if not count:
            return None
        programs: dict[str, np.ndarray] = {}
        for stream, place in everything.places.items():
            assert stream.program is not None
            audio = _track(stream.own, place, start, count)
            if audio is not None and np.abs(audio).max() >= QUIETEST:
                if stream.program in programs:
                    programs[stream.program] += audio
                else:
                    programs[stream.program] = audio
        split = Split(everything.whole.time(start), everything.whole.audio(start, count), programs)
        self._given += count
        for stream in (everything, *everything.places):
            stream.forget()
        return split


def _track(own: _Line, place: _Place, number: int, count: int) -> np.ndarray | None:
    """`count` packets of a program's track from `number` on, moved to where the program is in what everything plays once
    nothing of it is lost by that; None when silent."""
    if place.track is None:
        place.track = place.offset
    audio: np.ndarray | None = None
    for index in range(count):
        here, there = number + index - place.track, number + index - place.offset
        if here != there:
            low, high = (here, there) if here < there else (there, here)
            if high - low > ADRIFT or not own.has_sound(low, high - low + 1):
                place.track, here = place.offset, there
        packet = own.packet(here)
        if packet is not None:
            if audio is None:
                audio = np.zeros((count * PACKET_FRAMES, CHANNELS), dtype=np.float32)
            audio[index * PACKET_FRAMES : (index + 1) * PACKET_FRAMES] = packet
    return audio


def _sum(packets: Iterable[np.ndarray | None]) -> np.ndarray | None:
    total: np.ndarray | None = None
    for packet in packets:
        if packet is not None:
            total = packet if total is None else total + packet
    return total


def _best_shift(residual: np.ndarray, part: np.ndarray) -> int | None:
    """The shift in `SHIFTS` where `residual` has `part` in it, by how much quieter it is without it; None when none
    does."""
    energy = float(np.vdot(part, part))
    if energy < QUIETEST**2 * part.size:
        return None
    best, most = None, FOUND
    length = len(part)
    for shift in SHIFTS:
        start = (shift + NEAR) * PACKET_FRAMES
        found = (2 * float(np.vdot(residual[start : start + length], part)) - energy) / energy
        if found > most * 1.001:
            best, most = shift, found
    return best


def _best(pairs: dict[int, tuple[np.ndarray, np.ndarray]]) -> int | None:
    """The key of the pair whose first audio has the second in it, by how much quieter it is without it; None when none
    does. Of equals, as a steady tone has, the first given."""
    best, most = None, FOUND
    for key, (audio, part) in pairs.items():
        energy = float(np.vdot(part, part))
        if energy < QUIETEST**2 * part.size:
            continue
        found = (2 * float(np.vdot(audio, part)) - energy) / energy
        if found > most * 1.001:
            best, most = key, found
    return best
