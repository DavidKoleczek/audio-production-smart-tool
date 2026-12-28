# App

The Audio Production app provides a workspace file explorer, multi-file waveform playback, recording controls, and an agent chat pane. Its interface is built as an [MCP App](https://github.com/modelcontextprotocol/ext-apps): a single compiled HTML view that communicates exclusively with its host over MCP.

## Serving modes

- Browser host (`audio-production app` or `app_server().open()`): Serves a browser page on `127.0.0.1` (choosing a free port if omitted) that embeds the view inside a sandbox proxy on a second port, as required by the MCP Apps specification.
- MCP App over stdio (`audio-production mcp` or `run_stdio()`): Exposes the MCP server on stdin and stdout. Hosts that render MCP Apps display the view inline; other hosts can call `open_app` to launch the browser host and get its URL.
- Windows app: Serves the browser host from the system tray. See [Windows app](../07-windows-app.md).
- Multiple transports can share one `AppServer` instance and state.
- If the server disconnects temporarily, the browser view stays open, keeps unsaved edits, and reconnects once the server answers on the same port. It reloads if the returning server runs a different version of the tool.

## Workspaces in the app

- When started without `--workspace`, the browser app reopens the last opened workspace that still exists, or prompts to pick one.
- `audio-production mcp` defaults to the current working directory.
- Switching workspaces updates the shared recent list (up to 20 workspaces) without writing anything into the opened folder.
- Native folder and file dialogs use Tk in the Python runtime running the app. When Tk is unavailable, errors name the equivalent CLI command.

## Playback and waveforms

- Audio files open in tabs (see [Tabs](tabs.md)) for side-by-side waveform inspection and playback.
- Audio plays directly from workspace files streamed in chunks over MCP resources. Formats browsers cannot decode natively (`.aiff`, `.aif`, and `.wma`) are transcoded to temporary FLAC files automatically.
- For Windows computer recordings, program lanes display individual program waveforms, play a single program track, and save a track as its own file.

## Chat, forms, and references

- Chat threads group related agent runs, and multiple chats can run at once. Requests run detached so agents keep working if the browser tab or app closes.
- Switch between Sound effect, Speech, and Just Chat modes to choose what the agent focuses on. Just Chat answers questions or works on existing audio, generating new sounds only when asked.
- In Speech mode, leave Voice on Auto for the agent to pick from your ElevenLabs voices, or pick a voice and preview it. An optional Transcript editor holds exact words to speak and supports `[delivery]` tags.
- Enable Draft beside Send to have the agent prepare generation forms in tabs without generating audio yet.
- Add a Sound effect or Speech form directly to any tab to edit settings and generate without an agent (`create_elevenlabs_sfx`, `create_chatgpt_sfx`, or `create_elevenlabs_speech`). Forms persist across reloads and finish generating even if the page closes.
- Sound effect settings select ElevenLabs or ChatGPT independently of the agent. Switching agent providers mid-chat keeps the thread and starts a new session with its history on the next message.
- Attach references to chat and steering messages from workspace audio, recent references (up to 50), pinned files and folders, native file dialogs, or drag-and-drop and clipboard paste.

## Recording and hotkeys

- Record computer audio or a chosen microphone directly in the app. Recordings continue across workspace switches and stop and save when the server closes.
- On Windows, global hotkeys start and stop recordings even while another program has focus:
  - Record computer: `Ctrl+Alt+F8` (default)
  - Record microphone: `Ctrl+Alt+F9` (default)
  - Stop all recordings: `Ctrl+Alt+F10` (default)
- Hotkeys can be customized or cleared in settings. Windows grants each global hotkey to one application at a time, and settings report conflicts or invalid bindings.
- A hotkey-started recording joins the active tab and skips any source already recording. The stop hotkey stops and saves every active app recording.

## Keyboard shortcuts and settings

Single-key shortcuts act when focus is outside text inputs, dialogs, menus, and interactive controls:

- `Space`: Play or pause the active audio file in the current tab.
- `[`: Toggle the left files and chats pane.
- `]`: Toggle the chat pane.

Global settings (theme, layout, sort orders, microphone, hotkeys, and speech delivery tags) are saved per user. Workspace state (open tabs, collapsed lists, new marks, draft forms, and generation settings) is stored inside the workspace.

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
