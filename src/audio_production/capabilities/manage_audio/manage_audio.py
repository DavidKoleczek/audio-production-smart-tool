"""Work on the audio in a workspace: list it, and view the duration and waveform of a file, or of a track of one."""

import contextlib
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import numpy as np

from audio_production.schemas import DEFAULT_BINS, AudioListing, AudioProductionError, AudioSummary, AudioView
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.store import audio_named, directories, found
from audio_production.shared.audio.tracks import track_index, track_named

# Every file is decoded at this rate, so the samples counted give its duration whatever rate it was recorded at.
SAMPLE_RATE = 44_100
# How many samples each peak kept for a file is the loudest of: 3 ms, finer than a waveform is drawn.
WINDOW = 128
# How many files' peaks are remembered before the memory is emptied.
PEAKS_KEPT = 512


class _Decoded(NamedTuple):
    """What a view says of an audio file, at the finest it is kept."""

    duration_seconds: float
    peaks: np.ndarray  # the loudest sample of each WINDOW samples


_decoded: dict[tuple[str, int, int], _Decoded] = {}


def list_audio(workspace: Path | None = None) -> AudioListing:
    """Every audio file in the workspace, in name order, and every folder. Reads only, and decodes nothing.

    A workspace with no audio directory yet lists as empty.
    """
    root, data = directories(workspace)
    there = found(root, data)
    tracks_by_file = track_index(data)
    audio: list[AudioSummary] = []
    for name in there.names:
        # A file deleted since the directory was read is left out.
        with contextlib.suppress(FileNotFoundError):
            status = (root / name).stat()
            modified = datetime.fromtimestamp(status.st_mtime, UTC)
            its = tracks_by_file.of(name, status.st_size)
            tracks = [track.program for track in its.index.tracks] if its else []
            audio.append(AudioSummary(name=name, size_bytes=status.st_size, modified=modified, tracks=tracks))
    return AudioListing(workspace=root.parent, directory=root, data_directory=data, audio=audio, folders=there.folders)


def view_audio(
    name: str, bins: int = DEFAULT_BINS, workspace: Path | None = None, track: str | None = None
) -> AudioView:
    """The audio file's duration, and the loudest sample of each of `bins` slices of it, or of one track of it. Reads
    only.

    Case is ignored in `name` and `track`, and those returned are the ones the file has.
    """
    if bins < 1:
        raise AudioProductionError(f"A waveform has at least 1 bin, and {bins} were asked for. Pass 1 or more.")
    root, data = directories(workspace)
    named = audio_named(name, found(root, data).names, root)
    path = root / named
    if track is not None:
        path, kept = track_named(track, named, root, data)
        track = kept.program
    decoded = _decode(path)
    return AudioView(
        name=named, track=track, duration_seconds=decoded.duration_seconds, peaks=_slices(decoded.peaks, bins)
    )


def _decode(path: Path) -> _Decoded:
    """The duration and peaks of the file at `path`, remembered by the file's size and when it was written, since a
    viewer asks for the same files over and over and decoding a long one is slow."""
    status = path.stat()
    key = (str(path), status.st_mtime_ns, status.st_size)
    if key not in _decoded:
        count = 0
        peaks: list[np.ndarray] = []
        rest = np.empty(0, dtype=np.float32)
        for block in ffmpeg.samples(path, SAMPLE_RATE):
            loudness = np.abs(np.frombuffer(block, dtype="<f4"))
            count += loudness.size
            # A block can end partway through a window, so what is left over goes at the start of the next block.
            if rest.size:
                loudness = np.concatenate((rest, loudness))
            whole = loudness.size - loudness.size % WINDOW
            peaks.append(loudness[:whole].reshape(-1, WINDOW).max(axis=1))
            rest = loudness[whole:]
        peaks.append(rest.max(keepdims=True) if rest.size else rest)
        if len(_decoded) >= PEAKS_KEPT:
            _decoded.clear()
        _decoded[key] = _Decoded(count / SAMPLE_RATE, np.concatenate(peaks))
    return _decoded[key]


def _slices(peaks: np.ndarray, bins: int) -> list[float]:
    """The loudest of `peaks` in each of `bins` slices of them, from 0 to 1. A file with fewer peaks than bins repeats
    them, and one with no samples is silent."""
    if not peaks.size:
        return [0.0] * bins
    starts = np.linspace(0, peaks.size, bins, endpoint=False).astype(int)
    loudest = np.maximum.reduceat(peaks, starts)
    # A float sample can pass full scale. Four places is finer than a waveform is drawn, and keeps the JSON short.
    return np.minimum(loudest, 1).astype(float).round(4).tolist()
