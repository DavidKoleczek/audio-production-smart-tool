# MCP App reference

The app's MCP server (`app_server().server` and `audio-production mcp`) exposes one tool for AI agents, a suite of app-only tools for the embedded view, and chunked audio resources.

## Agent tool

- `open_app(workspace=None)`: Starts or reuses the browser host page and returns its URL. If `workspace` is provided and can be listed, switches the app to it. The result states which workspace is shown (or that none is selected) and includes the `--workspace` flag to pass to CLI commands when it differs from the server's working directory.

## View-only tools

View tools, the `ui://audio-production/app` view resource, and audio resource templates are listed only to hosts that advertise MCP Apps support, and are marked for app-only invocation.

### Workspace scoping and errors

Every workspace-scoped view tool accepts `workspace` (the workspace the view currently displays) and runs against that workspace until completion, so a concurrent switch does not redirect it.

Common error reasons returned in structured error content:

- `workspace-changed`: The call named a workspace the app no longer shows.
- `no-workspace`: No workspace has been selected yet.
- `no-such-workspace`: The workspace folder no longer exists (it is not recreated).
- `bad-arguments`: Tool arguments failed schema validation.

Workspace tools, settings tools, `upload_file`, recording control/status tools (other than `record_audio` and `save_track`), hotkey tools, provider/model/key tools, and Windows app tools are workspace-independent and never fail for workspace state.

### Workspace management

- `read_app_workspaces()`: Returns the active workspace and recently opened workspaces (newest first), each with whether the folder still exists.
- `open_app_workspace(path)`: Switches the app to `path` and records it as most recently opened. Writes nothing inside the workspace.
- `choose_app_workspace(new=False)`: Opens the platform folder dialog (requires Tk). With `new=True`, creates the chosen folder if absent.
- `forget_app_workspace(path)`: Removes a workspace from the recent list without modifying files on disk.

### Audio files and folders

- `list_audio()`: Calls library `list_audio`, runs `relink_audio` first if files changed since the last listing, and adds `revision` (from `app.json`) and any `likely` relink candidates.
- `view_audio(name, bins=200, track=None)`: Calls library `view_audio`.
- `move_audio(name, new_name)`, `copy_audio(name, new_name)`, `delete_audio(name)`, `create_folder(name)`, `move_folder(name, new_name)`, `delete_folder(name)`: Call the matching library functions with `numbered=True`. Operations on a file currently being recorded in the app (or a folder containing one) fail with `being-recorded`.
- `upload_file(upload, name, offset, data)`: Writes a base64 chunk of a dropped or pasted file under a view-generated upload ID.
- `import_audio(upload, folder=None)`: Imports a completed upload via library `import_audio`.
- `choose_audio(folder=None, folders=False)`: Opens the platform file or folder dialog and imports the selection.
- `relink_audio(name)`: Confirms one `likely` relink candidate.
- `show_in_file_manager(name=None)`: Opens a file, folder, or `.audio-production/` in the OS file manager.

### Settings and workspace state

- `read_app_settings()`, `save_app_settings(settings)`: Read or replace global user settings (`app-settings.json`; see [Storage](06-storage.md#user-config-directory)). Saving refreshes active Windows hotkeys.
- `read_app_state()`, `save_app_state(state)`: Read or replace workspace UI state (`app/app.json`; see [Storage](06-storage.md#app-workspace-data-agentsapp)). Saves require matching `revision` and increment it; stale saves fail with `state-changed`. The first save creates `.agents/`.

### Recording and hotkeys

- `record_audio(source, device=None)`: Starts a recording in the app's workspace and returns it with its `id`.
- `read_recordings()`: Returns active app recordings across workspaces (`workspace`, `seconds`, latest `peaks`), any early-ended recordings with `error`, and `hotkey_failure`.
- `pause_recording(id)`, `resume_recording(id)`, `stop_recording(id)`: Control an active recording and return the `read_recordings` payload. Unknown IDs fail with `not-recording`; `stop_recording` also clears an early-ended entry.
- `save_track(recording, track)`: Saves a program track beside the recording in the app's workspace.
- `list_recording_devices()`: Calls library `list_recording_devices`.
- `read_hotkeys(hold=False)`: Returns whether global hotkeys are `supported` and per-action `problems` (`taken`, `used-twice`, `not-a-hotkey`). With `hold=True`, temporarily releases hotkeys so the user can record a new key binding.

### Reference library

Entries return `name`, `path`, and `audio` (whether playable in the view).

- `read_reference_library()`: Returns `pinned` entries, `used` references (up to 50 most recent in the workspace), and pinned `folders`.
- `list_reference_folder(path, sort="name", after=None)`: Paginates files and subfolders in a pinned folder. With `sort="latest"`, files sort by modification time (newest first) while folders sort by name.
- `choose_references()`: Opens the platform file dialog and returns selected entries in `references`.
- `pin_reference_folder()`: Opens the platform folder dialog and pins the chosen folder.
- `pin_reference(path, pinned)`: Pins a file or unpins a file or folder.

### Chat and audio generation

- `produce_audio(...)`: Starts a detached agent run (`origin="app"`) with the options of library [`produce_audio`](features/produce-audio.md#python-api) and returns `run_id`. Each reference must be an `upload` ID or a `path` offered by the app (`not-offered` otherwise); uploads are removed once the run starts.
- `create_chatgpt_sfx(...)`, `create_elevenlabs_sfx(...)`, `create_elevenlabs_speech(...)`: Call the matching library functions with `defaults=True` and return `AudioCreated`. Calls finish saving even if the browser page closes.
- `list_voices()`: Calls library `list_voices` and caches preview URLs for `audio-production://voice/`.
- `steer_audio(message, run_id, references=[])`, `cancel_audio(run_id)`, `rename_chat(name, run_id)`, `read_audio_activity(after=None)`: Call the matching library functions.
- `list_sfx_models()`: Returns `SFX_MODELS` and the default.
- `list_intelligence_models()`, `list_agent_providers()`, `list_audio_providers()`: Call the matching library functions.
- `sign_in_audio_provider(agent_provider)`: Runs `sign-in-audio-provider` in a terminal window (Windows only) and returns once done. Fails with `mcp-not-signed-in`.
- `read_elevenlabs_key()`, `enter_elevenlabs_key()`, `clear_elevenlabs_key()`: Read status, prompt for (via a local Tk dialog on the server), or remove the saved ElevenLabs API key without passing the key over MCP.

### Windows app

These ask the [Windows app](07-windows-app.md) that started the server. All but `read_windows_app` fail with `no-windows-app` when something else started it.

- `read_windows_app()`: Returns `windows_app` (`version`, `update`, `updating`, `start_at_sign_in`, `skill`), or `None` when something else started the server.
- `change_windows_app(start_at_sign_in=None)`, `check_for_update()`: Return the same fields after the change or the check.
- `install_update()`, `install_agent_provider(agent_provider)`: End the server and start it again once done. Refused while something is being recorded.
- `list_skill_agents()`: Returns the agents the Agent Skill can be installed for. The first call can download Node.js.
- `install_skill(agents, mode)`, `remove_skill()`: Install the Agent Skill for `agents`, as a `symlink` or a `copy`, or remove it.

## Resources

The view reads audio as base64 chunks (up to 4 MiB per read from byte `offset`, default 0, with total `size` in `_meta`) and plays it through Blob object URLs (`blob:` is declared in `_meta.ui.csp.resourceDomains`). Chunking keeps each MCP message within host size limits.

- `ui://audio-production/app`: Compiled single-file HTML view (`app_view()`).
- `audio-production://audio/{+name}{?offset,track}`: Workspace audio file, or a specific `track` of a recording. Refused if the file is not in the workspace listing. `.aiff`, `.aif`, and `.wma` files are transcoded to temporary FLAC files for browser playback.
- `audio-production://reference/{path}{?offset}`: Playable reference audio file offered by the app, streamed the same way.
- `audio-production://voice/{id}{?offset}`: Preview clip of one of the user's ElevenLabs voices, fetched and cached by the server and streamed the same way.
