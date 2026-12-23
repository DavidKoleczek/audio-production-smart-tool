"""Save one program's track of a recording as an audio file of its own."""

from pathlib import Path
import secrets

from audio_production.capabilities.record_audio.naming import new_name, track_name
from audio_production.schemas import SavedTrack
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.store import audio_named, directories, found
from audio_production.shared.audio.tracks import track_named
from audio_production.shared.files import replace


def save_track(recording: str, track: str, name: str | None = None, workspace: Path | None = None) -> SavedTrack:
    """Save what `track` played in `recording` as `name`, from when it was first heard to when it was last heard."""
    root, data = directories(workspace)
    recording = audio_named(recording, found(root, data).names, root)
    path, kept = track_named(track, recording, root, data)
    named = new_name(name, root) if name is not None else track_name(recording, kept.program, root)
    target = root / named
    target.parent.mkdir(parents=True, exist_ok=True)
    # Hidden, so a listing of the audio never has a file still being written.
    partial = target.with_name(f".{target.stem}.{secrets.token_hex(3)}{target.suffix}")
    try:
        ffmpeg.write_part(path, partial, kept.start_seconds, kept.end_seconds)
        duration = ffmpeg.duration_seconds(partial)
        replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return SavedTrack(name=named, recording=recording, track=kept.program, duration_seconds=round(duration, 3))
