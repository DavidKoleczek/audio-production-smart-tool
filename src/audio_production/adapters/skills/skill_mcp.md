`mcp` runs the tool's MCP server over stdio, with the app as an [MCP App](https://github.com/modelcontextprotocol/ext-apps).

Configure the client to launch the command `audio-production` with the single argument `mcp`.
The client owns the process. Do not run it yourself in a terminal: it waits for an MCP client on stdin.
Nothing is served until `open_app` is called, so each session gets its own app on its own free port, and a session that never opens it binds nothing.

```json
{ "mcpServers": { "audio-production": { "command": "audio-production", "args": ["mcp"] } } }
```

The library has no `mcp` function. The command calls `run_stdio()` in `audio_production.adapters.mcp`, which serves `app_server().server` from the library over stdio.

## Arguments

- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio to show. Defaults to the working directory, the session's project.

## Tools

- `open_app`: serves the app and returns its browser URL and the workspace it shows. Its `_meta.ui.resourceUri` names the view, so a host that renders MCP Apps shows it inline. A client that takes URL elicitation, such as Claude Code, is asked to open the URL in the browser. Calling it again returns the same URL. Pass `workspace` to switch the app to another workspace's audio.

The user can switch workspaces in the app. When it shows another than the session's own, `open_app`'s result names the `--workspace` to pass to commands for its audio.

The view calls the server's other tools, such as `list_audio`, `view_audio`, `open_app_workspace`, and `save_app_settings`. They are listed only to hosts that render MCP Apps and are marked for the app alone, so an agent uses the CLI instead: `list-audio` and `view-audio` for the audio, and `open-tab`, `list-tabs`, and `close-tab` to show the user audio in the app's tabs.

## Resources

Listed only to hosts that render MCP Apps.

- `ui://audio-production/app`: the view.
- `audio-production://audio/{+name}{?offset}`: an audio file for playing, as base64, for the view. A read returns one part of it, 4 MiB from `offset` in bytes, with the size of the whole as `size` in `_meta`. A file in a format a browser does not play is sent as a FLAC made from it.
