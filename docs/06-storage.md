# Storage

Every file and directory Audio Production reads or writes on disk, grouped by location.

## Workspace audio and data

Inside each workspace `<workspace>/.audio-production/`:

- Audio files and folders sit directly under `.audio-production/`.
- `.agents/` holds tool metadata and state, created on first write.
- `.agents/.gitignore` ignores everything in `.agents/` except `sfx/records/`.
- `.agents/moves.json` records the last 500 renames and deletions so callers passing an old path learn the new path.

### App workspace data (`.agents/app/`)

- `app.json`: Workspace UI state (open tabs, active tab, collapsed lists, new marks, placeholders, draft forms, chat mode and generation settings, and `revision`).
- `app.json.lock`: Lock file coordinating updates to `app.json` across processes.
- `references.json`: Pinned reference files and folders for the workspace and the last folder opened in file dialogs.

### Sound data (`.agents/sfx/`)

Holds sound effects and speech data.

- `records/<name>.json`: Provenance record for each saved sound (kind, prompt or text, parameters, provider/model, duration, credits, and timestamps). Tracked by git (not gitignored).
- `runs.json`: Index of every agent run in the workspace (status, session, chat, timestamps, usage, and errors).
- `runs/<run_id>/`: Per-run directory holding `events.jsonl`, steering and cancel signals, `references/` copies, `transcript.txt` (when given a transcript), and `process.log` for detached runs.
- `calls.json`: History of provider calls, pending takes, recovery task IDs, file hashes, ElevenLabs flow metadata, and last-read credits.
- `sound/<generation_id>.dat`: Private continuation data for ChatGPT Sound takes. Signed download URLs are never stored.
- `chats.json`: Custom chat names keyed by each chat's first run ID.
- `flows.json`: ElevenLabs flows created for the workspace; the last entry receives new sounds.
- `sessions/`: Saved agent session state for resuming conversations in the workspace.

### Recording tracks (`.agents/tracks/`)

- One subdirectory per Windows computer recording, containing one FLAC file per captured program track plus `tracks.json` mapping track names. Gitignored.

## User config directory

Stored in the `audio-production` subfolder of the platform config directory:

- Windows: `%APPDATA%\audio-production`
- macOS: `~/Library/Application Support/audio-production`
- Linux: `$XDG_CONFIG_HOME/audio-production` or `~/.config/audio-production`

Files:

- `app-settings.json`: Global app settings shared across workspaces (theme, layout, sort orders, microphone, Windows global hotkeys, and custom speech delivery tags).
- `app-workspaces.json`: Up to 20 most recently opened workspaces (newest first), shared across app instances.
- `windows-app.json`: The [Windows app](07-windows-app.md)'s port, and the first workspace until it is opened.

## Credential store

The ElevenLabs API key saved through `save_elevenlabs_api_key` or the app's Settings menu is stored in the OS credential store rather than on disk:

- Windows: Windows Credential Manager
- macOS: macOS Keychain
- Linux: Secret Service

## User state directory

Stored in the `audio-production` subfolder of the platform state directory:

- Windows: `%LOCALAPPDATA%\audio-production`
- macOS: `~/Library/Application Support/audio-production`
- Linux: `$XDG_STATE_HOME/audio-production` or `~/.local/state/audio-production`

Files:

- `claude/`: Where the `claude` agent provider registers the ElevenLabs MCP server to sign in to it, and the skills its agents load.

## Temporary directories

Created inside the system temporary folder; entries older than one day are cleaned up the next time an app instance starts:

- `audio-production-uploads/`: Files dropped or pasted into the app view before being imported or attached to a run.
- `audio-production-playback/`: Temporary FLAC files transcoded from `.aiff`, `.aif`, and `.wma` for browser playback, and cached ElevenLabs voice preview clips.
