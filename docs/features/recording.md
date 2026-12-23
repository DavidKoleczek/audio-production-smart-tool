# Recording

Audio Production records computer playback or microphone input directly into `.audio-production/`. Multiple recordings can run at the same time.

## Sources and platform support

- `computer`: Records everything the computer plays.
  - Windows: Captures every program across every audio output, plus per-program tracks.
  - Linux: Captures audio playing on the default output.
  - macOS: Not supported; raises `not-supported`.
- `microphone`: Records an audio input device. Takes a device `id` or `name` (from listing recording devices), or uses the system default when omitted.

Microphones are enumerated with [SoundCard](https://github.com/bastibe/SoundCard), which on Linux requires PulseAudio or PipeWire with its PulseAudio service. Microphone capture also uses SoundCard except on Windows, where WASAPI is used directly to support headsets that SoundCard refuses.

## Format and process model

- Recordings are captured at 48 kHz and 16-bit in a dedicated child process. Windows buffers only 10 ms of system playback, so isolating capture prevents dropped audio.
- The output file exists in `.audio-production/` from the moment recording starts.
- The file extension sets the output format; omitting an extension defaults to `.flac`.
- Omitting a name saves to `recordings/PC <n>.flac` or `recordings/Microphone <n>.flac`, incrementing past the highest existing number.
- If the starting process exits for any reason, the child process stops cleanly and saves everything captured up to that point.
- Recordings support pausing and resuming (omitting audio while paused), fixed durations, and live progress with peak meters over the last 30 seconds.

## Per-program tracks on Windows

On Windows, recording `computer` audio also captures an isolated track for each program that produced audio during the recording.

- Each track is the full length of the recording and silent when that program was not playing.
- Tracks are named after the program's executable file description. Multiple processes of the same program share a track.
- A browser plays all tabs from one audio process, so all tabs of that browser share one track.
- Windows system sounds appear in the main recording but in no individual track.
- Tracks are stored in `.audio-production/.agents/tracks/` (one folder per recording containing per-track FLAC files and `tracks.json`) and are gitignored.
- Tracks follow the recording when moved or renamed inside the tool, and are deleted with it by `delete-audio`. Editing the recording file or deleting it outside the tool detaches or leaves the tracks behind.

## Saving a track

`save-track` extracts one program's track into its own audio file in `.audio-production/`, trimmed from when that program was first heard to when it was last heard.

- Track names are matched case-insensitively.
- When no output name is given, the file is saved beside the recording, such as `recordings/PC 1 - Spotify.flac`.

## Recording in the app and hotkeys

Recordings started in the app continue across workspace switches and stop and save when the app server closes. On Windows, global hotkeys can start and stop recordings while any other application is in focus. See [App](app.md#recording-and-hotkeys).

## Python API

In `audio_production.lib` (see [Library overview](../03-library.md) for `workspace` and `AudioProductionError`):

```python
def record_audio(
    source: RecordingSource,
    name: str | None = None,
    device: str | None = None,
    duration_seconds: float | None = None,
    workspace: Path | None = None,
) -> Recording: ...


def save_track(
    recording: str,
    track: str,
    name: str | None = None,
    workspace: Path | None = None,
) -> SavedTrack: ...


def list_recording_devices() -> RecordingDevices: ...
```

- `record_audio` starts recording (`source` is `"computer"` or `"microphone"`) and returns a `Recording` handle once active. Raises `not-supported` for `computer` on macOS, `already-exists` if `name` exists, `no-such-device` for an unknown microphone, or `no-microphone` when no audio input is connected.
- `Recording` exposes:
  - Attributes: `name`, `source`, `device`, `workspace`.
  - `progress()`: Returns `RecordingProgress` (`seconds`, `elapsed_seconds`, `paused`, `peak_seconds`, and `peaks` over the last 30 seconds).
  - `pause()` and `resume()`: Pause or resume capture (omitting audio while paused).
  - `wait(seconds=None)`: Blocks until recording ends or `seconds` elapses; returns whether it ended.
  - `stop()`: Stops recording (if still active) and returns `RecordedAudio` (`name`, `duration_seconds`, `tracks`, `error`).
- `save_track` returns `SavedTrack` (`name`, `recording`, `track`, `duration_seconds`). Raises `no-such-track` if the recording has no matching track.
- `list_recording_devices` returns `RecordingDevices` (`devices` with `id` and `name`, and `default` device ID) with `describe()` for plain-text output.

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, `--json`, and exit codes.

### `record-audio`

Records until `Ctrl+C` or `--duration-seconds`, then prints the saved path, duration, and captured tracks (or `RecordedAudio` with `--json`). Exits `1` if the recording ended early (such as a disconnected device), saving what was captured.

```bash
audio-production record-audio --source (computer | microphone) [--name <name>] [--device <name>] [--duration-seconds <n>] [--workspace <dir>] [--json]
```

- `--source`: `computer` or `microphone`.
- `--name`: Output path in `.audio-production/`; defaults to numbered files under `recordings/`.
- `--device`: Microphone ID or name from `list-recording-devices`; defaults to the system default. Not valid with `computer`.
- `--duration-seconds`: Stop automatically after this many seconds.

### `save-track`

Extracts one program's track into its own file and prints the saved name and duration, or `SavedTrack` with `--json`.

```bash
audio-production save-track --recording <name> --track <program> [--name <name>] [--workspace <dir>] [--json]
```

- `--recording`: Recording path in `.audio-production/`.
- `--track`: Program name from `list-audio`.
- `--name`: Destination path; defaults to `<recording> - <track>.flac` beside the recording.

### `list-recording-devices`

Lists connected microphones and audio inputs and marks the system default.

```bash
audio-production list-recording-devices [--json]
```
