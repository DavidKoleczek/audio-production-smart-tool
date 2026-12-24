# Tabs

A tab is a named list of workspace audio files shown together in the app for listening and comparison. Tabs are stored per workspace in `.audio-production/.agents/app/app.json`, whether or not an app instance is running.

## Controlling tabs from CLI, Python, or agents

`list-tabs`, `open-tab`, and `close-tab` inspect and modify tabs without opening an app window. Agents and scripts use them to surface newly generated or imported audio in the user's app.

- Opening a new tab places it immediately after the active tab, assigns the lowest unused numeric `id`, and names it `Tab <id>` when no name is given.
- Passing an existing tab's `id` updates that tab: `audio` replaces its file list (or appends after existing files when `add` is set), and `name` renames it. Omitted fields stay unchanged.
- File names are matched case-insensitively and deduplicated within a tab. Naming a file not in the workspace raises `no-such-audio`; naming an unknown tab raises `no-such-tab`.
- Closing a tab removes it from the app without touching its audio files on disk. If it was active, focus moves to the next tab, or the previous one if it was last.

## New marks and generation placeholders

- Every file saved by `create-elevenlabs-sfx` or `create-chatgpt-sfx` is marked as new, along with every tab containing it.
- A sound's new mark clears when the user clicks it, plays it, or leaves a tab containing it. A tab's new mark clears when clicked or when none of its sounds remains marked new.
- When `create-elevenlabs-sfx` or `create-chatgpt-sfx` is called with `tab`, the app reserves a placeholder (`making`) in that tab for each requested take as soon as generation starts and brings the tab into view. Placeholders appear after existing takes of the same sound, or at the end of the tab.
- If generation fails or its process dies, placeholders are removed, and a tab opened solely for that call is closed. If the user closes the tab while generation is running, files still save to the workspace without reopening a tab.

## Live synchronization

- An open app checks the workspace every second; when `revision` in `app.json` advances, the view reloads tab state within about a second.
- All external tab updates acquire `app.json.lock` beside `app.json` so concurrent processes do not clobber each other.
- If the app attempts to save user edits against an outdated `revision`, the save fails with `state-changed`, and the view reloads the latest state and replays the user's edit on top.

## Python API

In `audio_production.lib` (see [Library overview](../03-library.md) for `workspace` and `AudioProductionError`):

```python
def open_tab(
    audio: list[str] | None = None,
    name: str | None = None,
    tab: str | None = None,
    focus: bool = True,
    workspace: Path | None = None,
    add: bool = False,
) -> AppTab: ...
def list_tabs(workspace: Path | None = None) -> AppTabs: ...
def close_tab(tab: str, workspace: Path | None = None) -> AppTab: ...
```

- `open_tab` and `close_tab` return the affected `AppTab` (`id`, `name`, `audio`, `new`). Raise `no-such-audio` for unlisted files and `no-such-tab` for an unknown tab ID.
- `list_tabs` returns `AppTabs` (`tabs` in display order, and `active` tab ID).

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, `--json`, and exit codes.

### `open-tab`

Opens a new tab or modifies an existing tab without starting the app. Prints the tab summary or `AppTab` with `--json`.

```bash
audio-production open-tab [--audio <name>]... [--name <name>] [--tab <id>] [--add] [--focus | --no-focus] [--workspace <dir>] [--json]
```

- `--audio`: Repeatable audio file path in `.audio-production/`.
- `--name`: Tab name.
- `--tab`: Existing tab ID to update; omits to open a new tab.
- `--add`: Append `--audio` after the tab's existing files instead of replacing them.
- `--focus`, `--no-focus`: Whether to make the tab active (default `--focus`).

### `list-tabs`

Lists open tabs in the workspace with their IDs, names, active marker, and audio files.

```bash
audio-production list-tabs [--workspace <dir>] [--json]
```

### `close-tab`

Closes an open tab without deleting its audio files. Prints the closed tab or `AppTab` with `--json`.

```bash
audio-production close-tab --tab <id> [--workspace <dir>] [--json]
```
