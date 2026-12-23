"""Find the recordings whose files were renamed or moved outside the tool."""

import contextlib
from pathlib import Path

from audio_production.schemas import AudioMove
from audio_production.shared.audio.store import directories, found
from audio_production.shared.audio.tracks import kept_tracks


def moved_recordings(workspace: Path | None = None) -> list[AudioMove]:
    """Each recording with tracks whose file is gone, with the file that has its size, which no other recording has.
    Reads only."""
    root, data = directories(workspace)
    recordings = {kept.index.size_bytes: kept.index.recording for kept in kept_tracks(data) if kept.index.size_bytes}
    if not recordings:
        return []
    names = found(root, data).names
    there = {name.casefold() for name in names}
    known = {name.casefold() for name in recordings.values()}
    moves: list[AudioMove] = []
    for name in names:
        if name.casefold() in known:
            continue
        with contextlib.suppress(OSError):
            recording = recordings.get((root / name).stat().st_size)
            if recording is not None and recording.casefold() not in there:
                moves.append(AudioMove(name=recording, new_name=name))
                there.add(recording.casefold())
    return moves
