<h1 align="center">Audio Production Smart Tool</h1>

<p align="center">Make sound effects and speech, record audio, and manage your project's audio in one workspace.</p>

<p align="center">
  <a href="https://davidkoleczek.github.io/audio-production-smart-tool/">Website</a> |
  <a href="docs/01-index.md">Documentation</a> |
  <a href="https://github.com/DavidKoleczek/audio-production-smart-tool/releases/latest">Releases</a>
</p>

Audio Production is a [Smart Tool](https://github.com/microsoft/amplifier-smart-tools) that you can drive from a coding agent, the command line, Python, or the bundled app.

https://github.com/user-attachments/assets/ac8f9036-f840-4089-9e04-73f860e33ea3

## Quickstart

1. Ask your agent:

   > Go to https://github.com/DavidKoleczek/audio-production-smart-tool and install it.

   On Windows, you can just install the [desktop app](https://github.com/DavidKoleczek/audio-production-smart-tool/releases/latest).

   If your agent renders [MCP Apps](https://github.com/modelcontextprotocol/ext-apps), it also registers `audio-production mcp` so the app can open inline.

1. Then ask for the sounds you want:

   > Make a heavy wooden door slamming shut, about 1.5 seconds long, and open it in the app.

   > Record my computer audio so I can save a clip from my game.

   > Import the clips in ~/samples and open them in a tab so I can compare them.

## How it works

Every command works in a workspace (the top-level directory of your project) and keeps audio files in `.audio-production/`.
Chat history, metadata, and per-program tracks live in `.audio-production/.agents/`, gitignored except for sound records so provenance stays with the project.

- Sound effects and speech: `produce-audio` runs an agent (via the [OpenAI Codex SDK](https://github.com/openai/codex/tree/main/sdk/python) or [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python)) in your workspace. Describe what you want and optionally attach reference files and the agent will handle working with [ElevenLabs](https://elevenlabs.io) or [ChatGPT Sound](https://help.openai.com/en/articles/20001764-generating-sound-in-chatgpt-and-codex).
- Recording: `record-audio` captures computer playback (Windows and Linux, with per-program tracks on Windows) or a microphone into `.audio-production/`.
- Speech to text with the CLI and lib via `speech-to-text`
- App: Browse workspace files, play waveforms side by side in tabs, record audio, and chat to generate sounds. It runs in a browser or inline in hosts that render [MCP Apps](https://github.com/modelcontextprotocol/ext-apps), updating live as an agent or CLI command works.

## Command line

Launch the app from any directory:

```bash
# Serve the app in your browser (reopens the last workspace, or pass --workspace <dir>)
audio-production app

# Serve the app over stdio for an MCP App host (see audio-production mcp --help)
audio-production mcp
```

Workspace commands (default to the current directory, or pass `--workspace <dir>`):

```bash
# Make sound effects or speech with an agent
audio-production produce-audio "A heavy wooden door slamming shut." --duration-seconds 1.5

# Eleven Labs SFX (another similar capability for ChatGPT sound is available)
audio-production create-elevenlabs-sfx --name doors/slam --prompt "Heavy wooden door slamming shut"

# Eleven Labs Speech to text
audio-production create-elevenlabs-speech --name harbor/welcome --text "Welcome to the harbor." --voice "Harbor Master"

# Record computer playback or a microphone
audio-production record-audio --source computer

# Transcribe an audio or video file
audio-production speech-to-text interview.mp4

# Import existing audio files or folders into the workspace
audio-production import-audio ~/Music/theme.wav --folder library
```

Run `audio-production -h` for every command, or `audio-production <command> --help` for full usage.
Every capability except `mcp` is also available in Python through `audio_production.lib`.

## Installation

### Windows app

Download [AudioProductionSetup.exe](https://github.com/DavidKoleczek/audio-production-smart-tool/releases/latest) to install the tool, the skill, and a tray app with updates and global recording hotkeys. See [Windows app](docs/07-windows-app.md).

### Manual install

Prerequisites:

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Node.js](https://nodejs.org/), for the `npx skills` commands
- For sounds made by an agent, at least one agent provider:
  - `codex`: the [Codex CLI](https://github.com/openai/codex) signed in with ChatGPT or an API key. See [authentication](https://developers.openai.com/codex/auth).
  - `claude`: `ANTHROPIC_API_KEY`, or another supported [Claude Agent SDK authentication](https://code.claude.com/docs/en/agent-sdk/quickstart) method.
- For generating sound effects:
  - [ElevenLabs](https://elevenlabs.io): an account signed in once through ElevenLabs's [MCP server](https://elevenlabs.io/docs/eleven-api/resources/mcp-server). No API key is needed.
  - ChatGPT Sound: the `codex` extra, Codex signed in with ChatGPT, and the Sound plugin enabled.
- For speech and speech to text: an [ElevenLabs API key](https://elevenlabs.io/app/developers/api-keys) in `ELEVENLABS_API_KEY` or saved in app settings (Text to Speech and Voices access for speech; Speech to Text access for transcription).

ffmpeg comes with the tool. Recording, playback, and organizing audio need no agent provider or audio account.

Install the Agent Skill and the CLI:

```bash
# Install the Agent Skill so your coding agent knows how to use it
npx skills add DavidKoleczek/audio-production-smart-tool

# Install the CLI with both agent providers (or [codex], [claude], or no extra)
uv tool install "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"

# Check provider sign-in, and sign in to ElevenLabs if using it
audio-production list-agent-providers
audio-production list-audio-providers
audio-production sign-in-audio-provider
```

If your agent renders [MCP Apps](https://github.com/modelcontextprotocol/ext-apps), register `audio-production mcp` as an MCP server (`audio-production mcp --help` has the configuration).
Optionally install the Smart Tools skill so your agent knows about Smart Tools: `npx skills add microsoft/amplifier-smart-tools`.

### Python library

```bash
uv add "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"
```

### Update and uninstall

The Windows app updates from its tray icon or settings, and uninstalls from Windows' installed apps. Otherwise:

```bash
# Update
npx skills update audio-production   # add -g for global installs
uv tool upgrade audio-production

# Uninstall
npx skills remove audio-production   # add -g for global installs
uv tool uninstall audio-production
```

## Documentation

- [Documentation index](docs/01-index.md): All guides, feature pages, and references.
- [Getting started](docs/02-getting-started.md): Walkthrough from install to your first sound.
- [CLI overview](docs/04-cli.md): Flags, exit codes, and full command directory.
- [Library overview](docs/03-library.md): Python API conventions and function directory.
- [Windows app](docs/07-windows-app.md): Desktop installer, tray icon, and updates.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and test commands.

## License

[MIT](LICENSE).
