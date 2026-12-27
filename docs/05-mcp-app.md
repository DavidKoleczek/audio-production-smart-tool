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
- `upload_file(upload, name, offset, data)`: Writes a base64 chunk of a dropped or pasted file under a view-generated 16 to 64 lowercase hex ID.
- `import_audio(upload, folder=None)`: Imports a completed upload via library `import_audio`.
- `choose_audio(folder=None, folders=False)`: Opens the platform file or folder dialog and imports the selection.
- `relink_audio(name)`: Confirms one `likely` relink candidate.
- `show_in_file_manager(name=None)`: Opens a file, folder, or `.audio-production/` in the OS file manager.

### Settings and workspace state

- `read_app_settings()`, `save_app_settings(settings)`: Read or replace global `app-settings.json` (`theme`, `wide`/`medium` pane layouts for `files` and `chat`, `left_pane`, `audio_sort`, `chat_sort`, `reference_sorts`, `dialogs`, `recording_device`, and `hotkeys`). Saving refreshes active Windows hotkeys.
- `read_app_state()`, `save_app_state(state)`: Read or replace workspace `app/app.json` (`closed_folders`, `closed_reference_folders`, `closed_chats`, `tabs`, `active`, `new_audio`, `making`, `sfx`, `revision`). Saves require matching `revision` and increment it; stale saves fail with `state-changed`. The first save creates `.agents/`.

### Recording and hotkeys

- `record_audio(source, device=None)`: Starts a recording in the app's workspace and returns it with its `id`.
- `read_recordings()`: Returns all active app recordings across workspaces (`workspace`, `seconds`, latest `peaks`), any recordings that ended early with `error`, and `hotkey_failure`. Polled 10 times per second while displaying an active recording.
- `pause_recording(id)`, `resume_recording(id)`, `stop_recording(id)`: Control an active recording and return the `read_recordings` payload. Unknown IDs fail with `not-recording`; `stop_recording` also clears an early-ended entry.
- `save_track(recording, track)`: Saves a program track beside the recording in the app's workspace.
- `list_recording_devices()`: Calls library `list_recording_devices`.
- `read_hotkeys(hold=False)`: Returns whether global hotkeys are `supported` and per-action `problems` (`taken`, `used-twice`, `not-a-hotkey`). With `hold=True`, releases hotkeys for 2 seconds so the user can record a new key binding.

### Reference library

Entries return `name`, `path`, and `audio` (whether playable in the view).

- `read_reference_library()`: Returns `pinned` entries, `used` references (up to 50 most recent in the workspace), and pinned `folders`.
- `list_reference_folder(path, sort="name", after=None)`: Paginates files and subfolders in a pinned folder, skipping hidden entries, symlinked folders, `node_modules`, and `__pycache__`. With `sort="latest"`, files sort by modification time (newest first) while folders sort by name.
- `choose_references()`: Opens the platform file dialog and returns selected entries in `references`.
- `pin_reference_folder()`: Opens the platform folder dialog and pins the chosen folder.
- `pin_reference(path, pinned)`: Pins a file or unpins a file or folder.

File and folder dialogs for `choose_references` and `pin_reference_folder` open at the last folder chosen in the workspace, or `.audio-production/`. `choose_audio` dialogs open at the last folder chosen or beside the workspace.

### Chat and sound effects

- `produce_sfx(...)`: Starts a detached agent run (`origin="app"`). Accepts `prompt`, `audio_provider`, `sfx_model`, `duration_seconds`, `prompt_influence`, `loop`, `takes`, `new_flow`, `agent_provider`, `model`, `reasoning_effort`, `references`, and `chat`. Each reference must be an `upload` ID or a `path` offered by the app (workspace audio, library, pinned folder, or dialog selection); other paths fail with `not-offered`. Uploads are deleted once the run starts and kept if the request is refused. Returns `run_id`.
- `create_chatgpt_sfx(...)`: Calls library `create_chatgpt_sfx` with `defaults=True` (`name`, `prompt`, `duration_seconds`, `loop`, `takes` and `tab`). Returns `SfxCreated` with the saved WAV records.
- `create_elevenlabs_sfx(...)`: Calls library `create_elevenlabs_sfx` with `defaults=True` (`name`, `prompt`, `sfx_model`, `duration_seconds`, `prompt_influence`, `loop`, `takes`, `tab`, `agent_provider`) and returns `SfxCreated`. Completes even if the browser page closes.
- `steer_sfx(message, run_id, references=[])`, `cancel_sfx(run_id)`, `rename_chat(name, run_id)`, `read_sfx_activity(after=None)`: Call the matching library functions.
- `list_sfx_models()`: Returns `SFX_MODELS` and the default.
- `list_intelligence_models()`, `list_agent_providers()`, `list_audio_providers()`: Call the matching library functions.
- `sign_in_audio_provider(agent_provider)`: Runs `sign-in-audio-provider` in a terminal window and returns once it is done. Only on Windows. Fails with `mcp-not-signed-in`.
- `read_elevenlabs_key()`, `enter_elevenlabs_key()`, `clear_elevenlabs_key()`: Read status, prompt for, or remove the saved ElevenLabs API key without passing the key over MCP. `enter_elevenlabs_key` opens a local Tk input dialog on the server.

### Windows app

These ask the [Windows app](07-windows-app.md) that started the server. All but `read_windows_app` fail with `no-windows-app` when something else started it.

- `read_windows_app()`: Returns `windows_app` (`version`, `update`, `updating`, `start_at_sign_in`, `skill`), or `None` when something else started the server.
- `change_windows_app(start_at_sign_in=None)`, `check_for_update()`: Return the same fields after the change or the check.
- `install_update()`, `install_agent_provider(agent_provider)`: End the server and start it again once done. Refused while something is being recorded.
- `list_skill_agents()`: Returns the agents the Agent Skill can be installed for. The first call can download Node.js.
- `install_skill(agents, mode)`, `remove_skill()`: Install the Agent Skill for `agents`, as a `symlink` or a `copy`, or remove it.

## Resources

The view reads audio as base64 chunks (up to 4 MiB per read from byte `offset`, default 0, with total `size` in `_meta`) and plays it through Blob object URLs (`blob:` is declared in `_meta.ui.csp.resourceDomains`). Chunking avoids Chrome's 128 MiB single-message limit.

- `ui://audio-production/app`: Compiled single-file HTML view (`app_view()`).
- `audio-production://audio/{+name}{?offset,track}`: Workspace audio file, or a specific `track` of a recording. Refused if the file is not in the workspace listing. `.aiff`, `.aif`, and `.wma` files are transcoded to temporary FLAC files for browser playback.
- `audio-production://reference/{path}{?offset}`: Playable reference audio file offered by the app, streamed the same way.
