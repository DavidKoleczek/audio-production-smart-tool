# Providers

Model-backed capabilities run an AI agent through an agent provider (`codex` or `claude`). Generating sound effects connects that agent provider to an audio provider (ElevenLabs) over MCP.

## Agent providers

Install one or both agent providers through optional package extras (`codex`, `claude`, or `all`). When no agent provider is specified, Audio Production selects the first installed provider in order: `codex`, then `claude`.

- `codex`: Built on the [OpenAI Codex SDK](https://github.com/openai/codex/tree/main/sdk/python). Uses the Codex CLI sign-in (ChatGPT or API key) and `~/.codex/config.toml`. Default model: `gpt-6.3-astra` at `medium` reasoning effort.
- `claude`: Built on the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python). Uses Claude Code settings and credentials (`ANTHROPIC_API_KEY` or a cloud provider). Default model: `claude-opus-5-6` at `medium` reasoning effort. On Windows, its shell is Git Bash, or Claude Code's PowerShell tool if Git Bash is absent.

An agent runs inside the workspace with its provider's shell, file, and web tools plus the user's configured MCP servers. Runs execute without interactive approval prompts and without a tool to ask the user questions.

Both providers implement the `Intelligence` protocol in `audio_production.intelligence.interface`.

## Intelligence models and hearing

Listing intelligence models returns the curated models for installed agent providers, their supported reasoning efforts, default efforts, and whether each model has `hearing`.

- A capability also accepts any other model name supported by its agent provider.
- Among the listed models, only `gpt-6.3-astra` has `hearing` (it can listen to audio returned by a tool).
- Claude Code returns tool audio to the agent as a notice that it was saved to a file, so Claude models inspect generated audio with `view-audio` instead.

## Audio providers

ElevenLabs is the audio provider, accessed exclusively through its hosted [MCP server](https://elevenlabs.io/docs/eleven-api/resources/mcp-server) at `https://api.elevenlabs.io/v1/mcp` (named `elevenlabs`). No ElevenLabs API key is used.

Each agent provider signs in to the ElevenLabs MCP server once from a terminal, which opens a browser for OAuth. Sign-in is keyed by server name and URL and applies to every workspace:

- `codex`:

  ```bash
  codex -c mcp_servers.elevenlabs.url=https://api.elevenlabs.io/v1/mcp mcp login elevenlabs
  ```

  This modifies nothing in `~/.codex/config.toml`.

- `claude`:

  ```bash
  claude mcp add --transport http elevenlabs https://api.elevenlabs.io/v1/mcp
  claude mcp login elevenlabs
  ```

  Claude Code only signs in to servers registered in its settings.

## How calls reach ElevenLabs

- Deterministic ElevenLabs calls (`create-elevenlabs-sfx`) invoke the MCP server through an agent provider's stored sign-in via `mcp_connection` in `audio_production.intelligence.interface` without running an AI model. Because neither SDK documents this connection path, the `codex` and `claude` extras pin `openai-codex` and `claude-agent-sdk` to exact versions.
- When an agent runs, Audio Production replaces any `elevenlabs` MCP server in the user's settings with its managed configuration and hides all ElevenLabs MCP tools from the agent so sound generation always goes through `create-elevenlabs-sfx`.
- A run waits up to one minute for the MCP server to connect before sending its first message. Missing sign-in fails with reason `mcp-not-signed-in` (including the sign-in commands); a connection timeout fails with `mcp-not-connected`.
- Because Claude Code only hides tools at startup, the `claude` provider caches discovered server tool names in `claude/mcp-tools.json` in the user's state directory and restarts once if the server advertises new tools. See [Storage](../06-storage.md#user-state-directory).

## Python API

In `audio_production.lib`:

```python
def list_agent_providers() -> AgentProviders: ...
def list_audio_providers() -> AudioProviders: ...
def list_intelligence_models() -> IntelligenceModels: ...
```

- `list_agent_providers` starts each installed runtime and returns `AgentProviders` (`agent_providers` with `agent_provider`, `installed`, `signed_in`, `signed_in_with`, `problem`). Never exposes account email addresses. Has `describe()`.
- `list_audio_providers` connects to each audio provider's MCP server per installed agent provider and returns `AudioProviders` (`audio_providers` with `audio_provider`, `mcp_server`, and per-provider `signed_in`, `sign_in` commands, `problem`). Has `describe()`.
- `list_intelligence_models` returns `IntelligenceModels` (`models` with `agent_provider`, `id`, `label`, `reasoning_efforts`, `hearing`; `default` choice; and `default_reasoning_efforts`). Has `describe()`.

## CLI

See [CLI overview](../04-cli.md) for `--json` and exit codes.

### `list-agent-providers`

Reports installation and sign-in status for `codex` and `claude` by querying each installed runtime.

```bash
audio-production list-agent-providers [--json]
```

### `list-audio-providers`

Reports ElevenLabs MCP server sign-in status for each agent provider and prints sign-in commands when needed.

```bash
audio-production list-audio-providers [--json]
```

### `list-intelligence-models`

Lists the default agent choice and curated models, reasoning efforts, and hearing support for installed agent providers.

```bash
audio-production list-intelligence-models [--json]
```
