# Getting started

Install Audio Production, sign in to the providers you need, and open the app or generate your first sound effect.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- For model-backed capabilities, at least one agent provider:
  - `codex` agent provider and audio: the [Codex CLI](https://github.com/openai/codex) signed in with ChatGPT or an API key. See [authentication](https://developers.openai.com/codex/auth).
  - `claude`: `ANTHROPIC_API_KEY` or another supported [Claude Agent SDK authentication](https://code.claude.com/docs/en/agent-sdk/quickstart) method.
- For ChatGPT Sound, the `codex` extra, Codex signed in with ChatGPT and the Sound plugin enabled.
- For generating audio with ElevenLabs, an [ElevenLabs](https://elevenlabs.io) account signed in once through ElevenLabs's hosted [MCP server](https://elevenlabs.io/docs/eleven-api/resources/mcp-server). No ElevenLabs API key is used.
- For speech to text, an [ElevenLabs API key](https://elevenlabs.io/app/developers/api-keys) with Speech to Text access, set in `ELEVENLABS_API_KEY` or saved in the app's Settings menu.

ffmpeg is bundled with the package. Recording, playback, and file management need no agent provider or ElevenLabs account.

## Install

On Windows, the [Windows app](07-windows-app.md) installs everything below.

1. Install the CLI with the agent provider extras you want (`all`, `codex`, or `claude`), or with no extra for deterministic features only:

   ```bash
   uv tool install "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"
   ```

1. Optionally install the Agent Skill so coding agents know how to drive the tool:

   ```bash
   npx skills add DavidKoleczek/audio-production-smart-tool
   ```

1. To use Audio Production as a Python library in a project, add it as a dependency:

   ```bash
   uv add "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"
   ```

## Check providers and sign in

1. Verify that your agent providers are installed and signed in:

   ```bash
   audio-production list-agent-providers
   ```

1. Check which audio providers are available.

   ```bash
   audio-production list-audio-providers
   ```

1. For ElevenLabs, sign an agent provider in. It opens a browser once, and the sign-in holds in every workspace. See [Providers](features/providers.md) for how provider selection works.

   ```bash
   audio-production sign-in-audio-provider --agent-provider codex
   ```

## Open the app

Start the app in a browser from any directory:

```bash
audio-production app --workspace /path/to/project
```

Omit `--workspace` to reopen the last workspace, or pick one inside the app. See [App](features/app.md) for serving the app in the background or as an MCP App.

## Make a sound effect

Run `produce-sfx` from your project directory. An agent writes the prompt, generates the sound, checks it, saves it into `.audio-production/`, and shows it in an app tab:

```bash
audio-production produce-sfx "A heavy wooden door slamming shut." --duration-seconds 1.5
```

Pass `--audio-provider chatgpt` to use Sound. Pass `--reference` to give the agent images, scripts, or audio clips to work from. Run `produce-sfx` again to revise the sound in the same chat.

## Next steps

- Learn how projects store files in [Workspaces](features/workspaces.md).
- Explore [Sound effects](features/sound-effects.md), [Recording](features/recording.md), and [Speech to text](features/speech-to-text.md).
- Browse the [CLI overview](04-cli.md) or [Library overview](03-library.md).
