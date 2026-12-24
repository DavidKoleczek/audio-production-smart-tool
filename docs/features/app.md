# App

The Audio Production app provides a workspace file explorer, multi-file waveform playback, recording controls, and an agent chat pane. Its interface is built as an [MCP App](https://github.com/modelcontextprotocol/ext-apps): a single compiled HTML view that communicates exclusively with its host over MCP.

## Serving modes

- Browser host (`audio-production app` or `app_server().open()`): Serves a browser page on `127.0.0.1` (choosing a free port if none is given) that talks to the server at `/mcp` and embeds the view inside a sandbox proxy on a second port, providing a separate origin as required by the MCP Apps specification.
- MCP App over stdio (`audio-production mcp` or `run_stdio()`): Exposes the MCP server on stdin/stdout for MCP clients. Hosts that render MCP Apps display the view inline; other hosts can call the `open_app` tool to launch the browser host and receive its URL.
- Windows app: Serves the browser host from the tray. See [Windows app](../07-windows-app.md).
- Multiple transports can share one `AppServer` instance and state.
- If the server temporarily disconnects, the browser view stays open, preserves unsaved UI edits, and resumes syncing once the server answers on the same port again. It loads again when the server that answers is another version of the tool.

## Workspaces in the app

- When started without `--workspace`, the browser app reopens the most recently opened workspace that still exists, or prompts to pick one.
- `audio-production mcp` defaults to the current working directory.
- Switching workspaces in the app updates the recent workspaces list (up to 20 entries, shared across app instances) without writing anything into the opened folder.
- Folder and file dialogs use Tk in the Python runtime running the app. If Tk is unavailable, the error names the equivalent CLI command (`audio-production app --workspace <folder>` or `audio-production import-audio`).

## Playback and waveforms

- Audio files open in tabs (see [Tabs](tabs.md)) for side-by-side waveform inspection and playback.
- Audio plays directly from workspace files streamed in chunks over MCP resources. Formats browsers cannot decode natively (`.aiff`, `.aif`, and `.wma`) are transcoded to temporary FLAC files automatically.
- For Windows computer recordings, program lanes display individual program waveforms, play a single program track, and save a track as its own file.

## Chat and references

- Each chat thread shows the runs sharing a `chat` ID. Multiple chats can run agents simultaneously.
- Sound settings select ElevenLabs or ChatGPT independently of the agent. In an expanded prompt or call dialog, Model starts with the original sound model. Generate and Insert into chat use the selected model and parameters. The inserted settings apply to that message only.
- Requests from the chat run detached so agents keep working even if the browser tab or app closes. Direct generation calls (`create_elevenlabs_sfx` and `create_chatgpt_sfx`) also finish saving if the page closes.
- Switching agent provider mid-chat preserves the chat thread and starts a new session with history on the next message.
- Files can be attached to chat messages and steering messages from:
  - Workspace audio files.
  - Previously used references (up to 50 most recent in the workspace).
  - Pinned files and pinned folders (browsed page by page, excluding hidden entries, symlinks to folders, `node_modules`, and `__pycache__`).
  - Files chosen via file dialog, dropped, or pasted (uploaded in chunks to a temp folder and cleared once the run starts).

## Recording and hotkeys

- The app records computer audio or a chosen microphone directly. Recordings started in the app continue across workspace switches and stop and save when `AppServer.close()` runs, or when the server's process ends in any other way.
- On Windows, global hotkeys start and stop recordings even when another program is in focus, active from `AppServer.open()` until `AppServer.close()`:
  - Record computer: `Ctrl+Alt+F8` (default)
  - Record microphone: `Ctrl+Alt+F9` (default)
  - Stop all recordings: `Ctrl+Alt+F10` (default)
- Hotkeys can be customized or cleared in settings. Valid hotkeys are any function key except `F12` (reserved by Windows for debuggers), or at least two of `Ctrl`, `Alt`, and `Shift` plus a letter, digit, `Pause`, `Insert`, `Home`, `End`, `PageUp`, or `PageDown`.
- Windows grants each global hotkey to one application at a time. Settings report if a hotkey is `taken`, `used-twice`, or `not-a-hotkey`.
- A hotkey-started recording is added to the active tab and skips starting a source that is already recording. Pressing the stop hotkey stops and saves every active recording started in the app.

## Keyboard shortcuts and settings

Single-key shortcuts act when focus is outside text inputs, dialogs, menus, and interactive controls:

- `Space`: Play or pause the active audio file in the current tab.
- `[`: Toggle the left files/chats pane (wide layout, 1100 px and above).
- `]`: Toggle the chat pane (wide and medium layouts, 640 px and above).

Theme (`system`, `light`, `dark`), pane sizes, sort orders, resized dialog dimensions, selected microphone, and hotkeys are saved globally per user. Per-workspace UI state (open tabs, collapsed folders/chats, new marks, and chat SFX picks) is stored inside the workspace.

See [Tabs](tabs.md), [MCP App reference](../05-mcp-app.md), and [Storage](../06-storage.md).

## Python API

In `audio_production.lib`:

```python
def app_server(workspace: Path | None = None) -> AppServer: ...
def app_view() -> str: ...


class AppServer:
    server: Server
    workspace: Path | None

    def open(self, port: int | None = None) -> App: ...
    def wait(self, tell: Callable[[str], None]) -> None: ...
    def close(self) -> None: ...
```

- `app_server` returns an `AppServer` whose `server` is a low-level MCP SDK `Server`. When `workspace` is omitted, it defaults to the last opened workspace that still exists, or `None` until picked in the app. `open(port)` starts the browser host and sandbox proxy on `127.0.0.1` (choosing a free port when `port` is `None`) in daemon threads, or returns the already-open `App` with `App.url`; raises `AudioProductionError` if `port` is in use. `wait(tell)` returns once the Windows app that started the process has it end, and does not return when anything else started it. `close()` stops serving, ends and saves active app recordings, and releases Windows hotkeys.
- `app_view` returns the compiled HTML for the `ui://audio-production/app` MCP App resource. Raises `AudioProductionError` naming the build command if the view is not compiled.

In `audio_production.adapters.mcp`:

```python
def run_stdio(workspace: Path | None = None) -> None: ...
```

Runs `app_server(workspace).server` over stdio until the client disconnects, closing any browser host opened via `open_app`. Defaults `workspace` to the current working directory.

## CLI

See [CLI overview](../04-cli.md) for shared conventions and exit codes.

### `app`

Serves the app in a browser page on `127.0.0.1`, prints its URL, and runs until `Ctrl+C` (exits `0`). Can be started from any directory.

```bash
audio-production app [--port <n>] [--workspace <dir>]
```

- `--port`: Port to bind; selects a free port when omitted. Exits `1` if the port is already in use.
- `--workspace`: Workspace to open; defaults to the last opened workspace.

### `mcp`

Runs the app's MCP server over stdio until the client disconnects. Prints nothing to stdout except MCP protocol messages.

```bash
audio-production mcp [--workspace <dir>]
```

- `--workspace`: Workspace to show; defaults to the current working directory.
