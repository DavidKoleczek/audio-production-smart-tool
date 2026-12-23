`save-track` saves what one program played in a recording of the computer's audio as an audio file of its own, in the
workspace's `.audio-production`. A recording made with `record-audio --source computer` on Windows has a track for each
program that played in it, and `list-audio` prints their names. The recording and its tracks stay as they are.

```bash
# beside the recording, as "recordings/PC 1 - Spotify.flac"
audio-production save-track --recording "recordings/PC 1.flac" --track Spotify

audio-production save-track --recording "recordings/PC 1.flac" --track Spotify --name music/theme.wav
```

```python
from audio_production.lib import save_track

saved = save_track(recording="recordings/PC 1.flac", track="Spotify")
saved.name, saved.duration_seconds
```

## Arguments

- `--recording`: The recording's path in `.audio-production`.
- `--track`: The program, as `list-audio` prints it for the recording.
- `--name`: The path in `.audio-production` to save it at. Its extension picks the format, which is `.flac` without one.
  When omitted, it is beside the recording, named after the recording and the program, and numbered when that is taken.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `SavedTrack` returned): the name, the recording, the track, and the duration as JSON instead of
  text.

## Result

The name it was saved under and its duration. It goes from when the program was first heard in the recording to when it
was last heard, so it can be shorter than the recording.

```
Saved recordings/PC 1 - Spotify.flac: 42.10 s
```
