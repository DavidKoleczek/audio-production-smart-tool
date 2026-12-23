`record-audio` records into a workspace's `.audio-production`: everything the computer plays, or a microphone. It records
until Ctrl+C in its terminal, or for `--duration-seconds`, and saves the file. What was recorded is saved as well when
the command is ended another way, or the device is disconnected.

Record only when the user asked for it. A microphone hears whoever is near it, so say when it is recording.

On Windows, a recording of `computer` also has a track for each program that played in it, which `save-track` saves as a
file of its own. All the tabs of a browser are one track.

The user can also record in the app, with the buttons beside its tabs or its hotkeys. A recording made with this
command shows in the app as a file.

```bash
# everything the computer plays, for 30 seconds
audio-production record-audio --source computer --duration-seconds 30

# the default microphone, until Ctrl+C
audio-production record-audio --source microphone

# a microphone, saved as voice/line-1.wav
audio-production record-audio --source microphone --device "Microphone (Yeti)" --name voice/line-1.wav --duration-seconds 5
```

```python
import time

from audio_production.lib import record_audio

recording = record_audio(source="microphone", name="voice/line-1")
time.sleep(5)
recording.progress().seconds  # pause() and resume() leave out what comes between them
recorded = recording.stop()
```

## Arguments

- `--source`: `computer` or `microphone`.
  - `computer` is every program, on every output of the computer. On Linux it is what plays on the default output. It
    does not work on macOS.
  - `microphone` is a microphone or another audio input.
- `--name`: The path in `.audio-production` to save it at. Its extension picks the format, which is `.flac` without one.
  When omitted, it is in `recordings`, named after the source and numbered.
- `--device`: The microphone, by its name or its id, as `list-recording-devices` prints them. Defaults to the system's
  default. Not with `--source computer`.
- `--duration-seconds`: How long to record. When omitted, until Ctrl+C.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `RecordedAudio` that `stop()` returns): the name, the duration, the tracks, and any error as JSON
  instead of text.

## Result

The name it was saved under, its duration, and the programs that have a track. It is recorded at 48 kHz and 16 bits.

```
Saved recordings/PC 1.flac: 30.00 s
Tracks: Microsoft Edge, Spotify
```

The library returns a `Recording` once it is recording. It ends when the process that started it does.
