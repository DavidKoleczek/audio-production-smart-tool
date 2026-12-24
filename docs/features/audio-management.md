# Audio management

Audio management covers listing, inspecting waveforms, importing external media, organizing files and folders, and relinking files moved outside the tool. All of these capabilities are deterministic and call no AI model.

## Listing and viewing waveforms

- Listing a workspace returns every audio file in `.audio-production/` (with size, modification time, and any per-program recording tracks) and every folder, including empty ones. It decodes no audio, so callers such as the app can poll it every second.
- Viewing an audio file decodes it with ffmpeg to return its duration in seconds and its waveform as peak values from 0 to 1, divided into equal-length slices (default 200 bins).
- For a Windows computer recording, viewing can target one program's track instead of the full mix.

## Importing audio

Importing copies files and folders from anywhere on the machine into `.audio-production/` (at the root or into a target folder).

- Taken names are automatically numbered so existing workspace files are never overwritten.
- Imported folders preserve their directory structure and bring in only supported audio files.
- A directly named non-audio file that ffmpeg can extract audio from, such as a video, is imported as a FLAC file.
- Unreadable or unsupported inputs are reported as refused while valid inputs still import.

## Moving, copying, deleting, and folders

The tool's file and folder operations keep metadata attached to the audio, unlike raw shell commands.

- Moving or renaming an audio file keeps its extension, which may be omitted in the new name. A destination ending in `/` moves the file into that folder under its existing file name.
- Copying an audio file links the copy to the same provider call (with its own record), and copies a recording's tracks.
- Deleting an audio file moves it to the system trash (Recycle Bin on Windows) and removes its recording tracks unless another copy shares them.
- Creating a folder creates missing parent folders as needed. Moving a folder moves everything inside it along with all associated metadata.
- Deleting a folder moves the folder and its audio files to the system trash. Non-audio files are never deleted; their paths are returned and the folder remains to hold them.

Collision and validation rules:

- A destination name that already exists raises `already-exists`, unless `numbered` is enabled, which picks the first free numbered suffix (`slam (2).mp3`, `slam (3).mp3`, and so on).
- Paths outside `.audio-production/` or containing characters forbidden in Windows file names raise `invalid-request`.
- Files open in another process, such as an active recording, raise `in-use`.

## Metadata that follows moves and renames

When an audio file or folder is moved or renamed through the tool, the following follow it automatically:

- The provider call that produced it, along with its chat and prompt.
- Its provenance record in `.agents/sfx/records/`.
- Per-program tracks of a recording.
- Its entries in app tabs, reference lists, and new-sound marks.

After a sound is renamed:

- Making an ElevenLabs retake runs the sound's existing ElevenLabs node and saves under the new name, updating the node label.
- The old name is free; a new sound created with that name gets its own node.
- An agent continuing a session is informed of renames and deletions since its previous request. Passing an old name to a function fails with the new name in the error message (tracked in `.agents/moves.json`, up to the last 500 renames and deletes).
- Existing chat message text keeps the name originally written.

## Relinking moved files

If audio files or recordings are renamed, moved, copied, or restored from trash outside the tool, relinking reconnects them by file content (for sounds) or file size (for recordings with tracks).

Relinking classifies results into four groups:

- `relinked`: Sounds or tracked recordings found under a new path. All associated metadata moves with them.
- `linked`: Copies of generated sounds or files restored from trash, linked back to the call that made them.
- `likely`: Missing sounds matched to a file with the same file name but different content. They are not relinked automatically; passing the sound's name in `likely` confirms the link.
- `gone`: Missing sounds with no matching file.

An open app runs relinking automatically whenever it detects workspace file changes.

## Python API

In `audio_production.lib` (see [Library overview](../03-library.md) for `workspace` and `AudioProductionError`):

```python
def list_audio(workspace: Path | None = None) -> AudioListing: ...
def view_audio(
    name: str,
    bins: int = 200,
    workspace: Path | None = None,
    track: str | None = None,
) -> AudioView: ...
def import_audio(
    paths: list[Path],
    folder: str | None = None,
    workspace: Path | None = None,
) -> AudioImports: ...
def move_audio(
    name: str,
    new_name: str,
    workspace: Path | None = None,
    numbered: bool = False,
) -> AudioMove: ...
def copy_audio(
    name: str,
    new_name: str,
    workspace: Path | None = None,
    numbered: bool = False,
) -> AudioMove: ...
def delete_audio(name: str, workspace: Path | None = None) -> None: ...
def create_folder(name: str, workspace: Path | None = None, numbered: bool = False) -> str: ...
def move_folder(
    name: str,
    new_name: str,
    workspace: Path | None = None,
    numbered: bool = False,
) -> AudioMove: ...
def delete_folder(name: str, workspace: Path | None = None) -> list[str]: ...
def relink_audio(
    likely: list[str] | None = None,
    workspace: Path | None = None,
) -> AudioRelinking: ...
```

- `list_audio` returns `AudioListing`: `workspace`, `directory`, `data_directory`, `audio` (entries with `name`, `size_bytes`, `modified`, `tracks`), and `folders`.
- `view_audio` returns `AudioView`: `name`, `track`, `duration_seconds`, and `peaks` (`bins` floats in `[0, 1]`). Raises `no-such-audio`, `not-audio`, or `no-such-track`.
- `import_audio` returns `AudioImports`: `audio`, `folders`, and `refused` (`name`, `reason`, `message`).
- `move_audio`, `copy_audio`, and `move_folder` return `AudioMove` (`name`, `new_name`).
- `create_folder` returns the created folder path.
- `delete_folder` returns paths of any non-audio files left in place.
- `relink_audio` returns `AudioRelinking`: `relinked`, `linked`, `likely`, and `gone`.

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, `--json`, and exit codes.

### `list-audio`

Lists every audio file (with size and recording tracks) and folder in the workspace.

```bash
audio-production list-audio [--workspace <dir>] [--json]
```

### `view-audio`

Prints an audio file's duration, and with `--json` its waveform peaks.

```bash
audio-production view-audio --name <name> [--bins <n>] [--track <program>] [--workspace <dir>] [--json]
```

- `--name`: Audio file path in `.audio-production/`.
- `--bins`: Number of waveform peaks (default `200`, minimum `1`). Returned only with `--json`.
- `--track`: Program name from a Windows computer recording to inspect instead of the full mix.

### `import-audio`

Prints imported audio paths to stdout and refusals to stderr, or `AudioImports` with `--json`. Exits `1` when nothing was imported.

```bash
audio-production import-audio <path>... [--folder <folder>] [--workspace <dir>] [--json]
```

- `<path>...`: One or more file or folder paths anywhere on the machine.
- `--folder`: Target folder inside `.audio-production/`; defaults to the top level.

### `move-audio`

Renames or moves an audio file and prints its new name.

```bash
audio-production move-audio --name <name> --new-name <name> [--numbered] [--workspace <dir>]
```

- `--name`: Current audio file path.
- `--new-name`: Destination path, or a folder path ending in `/` to keep the file name. Extension may be omitted.
- `--numbered`: Append a numeric suffix such as `slam (2).mp3` if the destination exists.

### `copy-audio`

Copies an audio file and prints the copy's name. Takes the same options as `move-audio`.

```bash
audio-production copy-audio --name <name> --new-name <name> [--numbered] [--workspace <dir>]
```

### `delete-audio`

Moves an audio file (and a recording's tracks) to the system trash. Prints nothing.

```bash
audio-production delete-audio --name <name> [--workspace <dir>]
```

### `create-folder`

Creates a folder in `.audio-production/` and prints its path.

```bash
audio-production create-folder --name <folder> [--numbered] [--workspace <dir>]
```

- `--numbered`: Take the next free numbered folder name when taken.

### `move-folder`

Renames or moves a folder with all contents and metadata and prints its new path.

```bash
audio-production move-folder --name <folder> --new-name <folder> [--numbered] [--workspace <dir>]
```

### `delete-folder`

Moves a folder and its audio files to the system trash, leaving non-audio files untouched. Prints any left-behind file paths to stdout (with a notice on stderr).

```bash
audio-production delete-folder --name <folder> [--workspace <dir>]
```

### `relink-audio`

Prints one line per match or missing sound, or `AudioRelinking` with `--json`.

```bash
audio-production relink-audio [--likely <name>]... [--workspace <dir>] [--json]
```

- `--likely`: Repeatable. Confirms a sound previously reported as a likely match.
