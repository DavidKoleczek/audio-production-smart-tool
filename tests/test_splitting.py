"""What the computer plays, taken apart by program, from streams with the faults Windows gives them with."""

import numpy as np

from audio_production.capabilities.record_audio.splitting import (
    CHANNELS,
    PACKET_FRAMES,
    PACKET_SECONDS,
    Packet,
    Splitter,
)

LENGTH = 420
# How long a stream of several processes is silent as one starts or stops, in packets.
BREAK = 3
SILENCE = np.zeros((PACKET_FRAMES, CHANNELS), dtype=np.float32)


class Playing:
    """Noise a process plays from packet `start` on, which is found in no other place than its own."""

    def __init__(self, seed: int, start: int, count: int, level: float = 0.2) -> None:
        noise = np.random.default_rng(seed).uniform(-level, level, (count, PACKET_FRAMES, CHANNELS))
        self.packets = noise.astype(np.float32)
        self.start, self.end = start, start + count

    def at(self, number: int) -> np.ndarray:
        return self.packets[number - self.start] if self.start <= number < self.end else SILENCE

    def share_of(self, track: np.ndarray) -> float:
        """How much of what it played is in a track, wherever within some packets it is there."""
        packets = track.reshape(-1, PACKET_FRAMES, CHANNELS)
        shares = [
            np.vdot(packets[self.start + shift : self.end + shift], self.packets) / np.vdot(self.packets, self.packets)
            for shift in range(-8, 9)
        ]
        return float(max(shares))


def stream(playing: list[Playing], off_by: float, breaks: bool) -> dict[int, Packet]:
    """What Windows gives of `playing`, by when it comes. With `breaks`, it is silent for a while each time one of them
    starts or stops, then faded in, and is without a packet of all of them and one more of some."""
    given: dict[int, Packet] = {}
    skipped = dict.fromkeys(playing, 0)
    changes = {number for each in playing for number in (each.start, each.end)} if breaks else set()
    silent = 0
    for number in range(LENGTH):
        if number in changes:
            silent = BREAK + 1
            for index, each in enumerate(playing):
                skipped[each] += index % 2
        silent -= 1
        if silent == BREAK:
            continue
        audio = np.sum([each.at(number + skipped[each]) for each in playing], axis=0, dtype=np.float32)
        faded = np.linspace(0, 1, PACKET_FRAMES, dtype=np.float32)[:, None] if silent == 0 else 1
        given[number] = Packet(number * PACKET_SECONDS + off_by, SILENCE if silent > 0 else audio * faded)
    return given


def test_what_each_program_played_is_told_apart_and_what_the_breaks_lost_of_the_whole_is_put_back() -> None:
    music = Playing(1, start=30, count=360)
    browser, message = Playing(2, start=100, count=90), Playing(3, start=230, count=60)
    launcher, game = Playing(4, start=60, count=250), Playing(5, start=150, count=100)
    everything = stream([music, browser, message, launcher, game], off_by=0, breaks=True)
    processes = {
        "music": (stream([music], 0.012, breaks=False), "Player", music.start),
        # Two processes of one program.
        "tab": (stream([browser], -0.009, breaks=False), "Browser", browser.start),
        "call": (stream([message], 0.004, breaks=False), "Browser", message.start),
        # The stream of a process has what those it started play.
        "launcher": (stream([launcher, game], 0.006, breaks=True), "Launcher", launcher.start),
        "game": (stream([game], -0.013, breaks=False), "Game", game.start),
    }
    splitter = Splitter()
    whole: list[np.ndarray] = []
    tracks: dict[str, list[np.ndarray]] = {program: [] for _, program, _ in processes.values()}
    for number in range(LENGTH + 1):
        for process, (given, program, start) in processes.items():
            if number == start:
                splitter.start(process, program, started_by=["launcher"] if process == "game" else [])
            if number == LENGTH:
                splitter.end(process)
            elif number >= start:
                splitter.hear(process, [given[number]] if number in given else [])
        splitter.hear(None, [everything[number]] if number in everything else [])
        if (split := splitter.take()) is not None:
            whole.append(split.audio)
            for program, track in tracks.items():
                track.append(split.programs.get(program, np.zeros_like(split.audio)))
    played = np.concatenate(whole)
    heard_of = {program: np.concatenate(track) for program, track in tracks.items()}

    silent = [not packet.any() for packet in played.reshape(-1, PACKET_FRAMES, CHANNELS)]
    first, last = silent.index(False), len(silent) - silent[::-1].index(False)
    # The stream of everything was silent at each of the 10 starts and stops, and none of that is left.
    assert sum(not packet.audio.any() for packet in everything.values()) > 9 * BREAK
    assert not any(silent[first:last])
    assert last - first >= len(music.packets) - 10
    # A program's track is what it played, sample for sample, with nothing left out or repeated, from its second packet
    # at the latest.
    heard = heard_of["Player"][np.abs(heard_of["Player"]).max(axis=1) > 0]
    assert np.array_equal(heard, music.packets.reshape(-1, CHANNELS)[-len(heard) :])
    assert len(heard) >= (len(music.packets) - 1) * PACKET_FRAMES
    assert (browser.share_of(heard_of["Browser"]) > 0.95, message.share_of(heard_of["Browser"]) > 0.95) == (True, True)
    assert game.share_of(heard_of["Game"]) > 0.95
    # What the launcher itself played is lost in its own breaks, and the game is taken out of it.
    assert launcher.share_of(heard_of["Launcher"]) > 0.5
    assert abs(game.share_of(heard_of["Launcher"])) < 0.1
