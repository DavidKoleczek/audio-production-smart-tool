<h1 align="center">Audio Production Smart Tool</h1>

<p align="center">Audio creation and editing workspace.</p>

This is a [Smart Tool](https://github.com/microsoft/amplifier-smart-tools) which is a library with a thin CLI over it.

## Installation

### Windows App

Download the latest [AudioProductionSetup.exe](https://github.com/DavidKoleczek/audio-production-smart-tool/releases/latest) and open it. It installs the tool, keeps it updated, and adds a tray icon. See [Windows app](docs/07-windows-app.md).

### Manual Install

Prerequisites:
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- For the model-backed capabilities, one of:
  - `codex` agent provider: the [Codex CLI](https://github.com/openai/codex) signed in with ChatGPT or an API key. See [authentication](https://developers.openai.com/codex/auth).
  - `claude` agent provider: `ANTHROPIC_API_KEY`, or any of its other supported modes of [authentication](https://code.claude.com/docs/en/agent-sdk/quickstart).
- For making audio with ElevenLabs, an [ElevenLabs](https://elevenlabs.io) account, which the agent provider signs in to once through ElevenLabs's [MCP server](https://elevenlabs.io/docs/eleven-api/resources/mcp-server). No API key is needed.
- (Optional) Install the Smart Tools skill so your agent knows about Smart Tools: `npx skills add microsoft/amplifier-smart-tools`

ffmpeg comes with the tool.

To get started:

```bash
# Install the Agent Skill so your agent knows about it.
npx skills add DavidKoleczek/audio-production-smart-tool
# Install the tool with both agent providers, or with one by using [codex] or [claude] in place of [all]
uv tool install "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"
# Check that the agent providers are signed in, and sign one in to ElevenLabs
audio-production list-agent-providers
audio-production sign-in-audio-provider --agent-provider codex
```

To use it as a library:

```bash
uv add "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"
```

The Windows app updates from its tray icon, and is uninstalled from Windows' installed apps. Otherwise, to update:

```bash
npx skills update audio-production   # add -g for global installs
uv tool upgrade audio-production
```

To uninstall:

```bash
npx skills remove audio-production   # add -g for global installs
uv tool uninstall audio-production
```

## Interface

Each command works in a workspace, the top-level directory of your project: the working directory, or the one `--workspace` names. The audio is kept in its `.audio-production`. The app can be started from anywhere.

```bash
# Run the app in background on your system at http://127.0.0.1:8792
# PowerShell (Windows)
Start-Process audio-production -ArgumentList "app", "--port", "8792" -WindowStyle Hidden
# Stop it on PowerShell
Stop-Process -Id (Get-NetTCPConnection -LocalPort 8792 -State Listen).OwningProcess

# bash (macOS, Linux)
nohup audio-production app --port 8792 > /dev/null 2>&1 &
# Stop it on bash
pkill -f "audio-production app --port 8792"

# Serve the app as an MCP App
audio-production mcp
# Serve the app in the browser
audio-production app

# Make sound effects with an agent and ElevenLabs, saved into the workspace
audio-production produce-sfx "A heavy wooden door slamming shut." --duration-seconds 1.5
# Give the agent files to work from
audio-production produce-sfx "The door in this picture." --reference door.png
# Make one sound effect from a prompt of your own, with no agent
audio-production create-elevenlabs-sfx --name doors/slam --prompt "Heavy wooden door slamming shut, deep resonant thud" --duration-seconds 1.5

# Record everything the computer plays, or a microphone
audio-production record-audio --source computer
audio-production record-audio --source microphone
# Save one process's audio as a file of its own
audio-production save-track --recording "recordings/PC 1.flac" --track Edge

# The audio files in the workspace
audio-production list-audio
# One file's duration and waveform
audio-production view-audio --name music/theme.wav
# Bring audio files, or whole folders of them, into the workspace
audio-production import-audio ~/Music/theme.wav ~/samples --folder library
# Rename a sound, which stays linked to the chat and the prompt that made it
audio-production move-audio --name doors/slam.mp3 --new-name doors/heavy-slam.mp3
```

See the [documentation index](docs/01-index.md), the [CLI overview](docs/04-cli.md), and the [library overview](docs/03-library.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for details on how to set up your development environment.
