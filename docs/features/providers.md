# Providers

Model-backed capabilities run an AI agent through an agent provider (`codex` or `claude`). Generating sound effects connects that agent provider to an audio provider (ElevenLabs or ChatGPT Sound) over MCP. Speech uses ElevenLabs's API with an [API key](#elevenlabs-api-key).

## Agent providers

Install one or both agent providers through optional package extras (`codex`, `claude`, or `all`). When no agent provider is specified, Audio Production selects the first installed provider in order: `codex`, then `claude`.

- `codex`: Built on the [OpenAI Codex SDK](https://github.com/openai/codex/tree/main/sdk/python). Uses the Codex CLI sign-in (ChatGPT or API key) and `~/.codex/config.toml`.
- `claude`: Built on the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python). Uses Claude Code settings and credentials (`ANTHROPIC_API_KEY` or a cloud provider). On Windows, its shell is Git Bash, or Claude Code's PowerShell tool if Git Bash is absent.

An agent runs inside the workspace with its provider's shell, file, and web tools plus the user's configured MCP servers. Runs execute without interactive approval prompts or question tools.

## Intelligence models and hearing

Run `list-intelligence-models` to see the curated models for installed agent providers, their default models and reasoning efforts, and whether each model has `hearing`.

- A capability also accepts any other model name supported by its agent provider.
- Models with `hearing` can listen to audio returned by a tool.
- Claude Code returns tool audio to the agent as a notice that it was saved to a file, so Claude models inspect generated audio with `view-audio` instead.

## Audio providers

Select the audio provider for sound effects independently of the agent with `--audio-provider`. Speech is made with ElevenLabs. For transcription providers, see [Speech to text](speech-to-text.md).

### ChatGPT Sound

Install the `codex` extra, sign in to Codex with ChatGPT, and enable the Sound plugin. Both Codex and Claude agents use that connection; no ElevenLabs sign-in is required.

`create-chatgpt-sfx` calls the Sound connector directly through Codex without running an AI agent.

### ElevenLabs

Sound effect generation uses ElevenLabs's hosted [MCP server](https://elevenlabs.io/docs/eleven-api/resources/mcp-server) and does not require an API key.

Each agent provider signs in to the ElevenLabs MCP server once with [`sign-in-audio-provider`](#sign-in-audio-provider), which opens a browser for OAuth. It uses the runtime bundled with the agent provider's SDK, so the standalone Codex CLI or Claude Code does not need to be installed. Sign-in applies across all workspaces.

- `codex`: Leaves `~/.codex/config.toml` unchanged.
- `claude`: Registers the server under `claude/` in the user state directory (see [Storage](../06-storage.md#user-state-directory)).

## ElevenLabs API key

Speech and `speech-to-text` read `ELEVENLABS_API_KEY` from the environment, falling back to a key saved in the OS [credential store](../06-storage.md#credential-store). Create a key at [ElevenLabs](https://elevenlabs.io/app/developers/api-keys) with:

- Text to Speech and Voices access for [speech](speech.md).
- Speech to Text access for [`speech-to-text`](speech-to-text.md).

Keys can also be saved from the app's Settings menu via a local dialog on the server. The key is never written to disk by the tool or returned by any API or MCP tool. On systems without a credential store, `save_elevenlabs_api_key` raises `no-credential-store`; set `ELEVENLABS_API_KEY` instead.

## How calls reach ElevenLabs

- `create-elevenlabs-speech` and `list-voices` call ElevenLabs's HTTP API directly with the API key.
- `create-elevenlabs-sfx` invokes the ElevenLabs MCP server using an installed agent provider's OAuth sign-in, without running an AI model.
- During agent runs, Audio Production supplies a managed `elevenlabs` MCP configuration (replacing any user entry with the same name) and instructs the agent to prefer `audio-production` commands unless an ElevenLabs tool is needed. Draft runs disable ElevenLabs MCP tools altogether.
- Runs wait up to one minute for the MCP server to connect. Missing sign-in fails with `mcp-not-signed-in` (including the sign-in command); a connection timeout fails with `mcp-not-connected`.

## Python API

In `audio_production.lib`:

```python
def list_agent_providers() -> AgentProviders: ...
def list_audio_providers() -> AudioProviders: ...
def sign_in_audio_provider(
    agent_provider: AgentProvider | None = None, audio_provider: AudioProvider = "elevenlabs"
) -> AgentProvider: ...
def list_intelligence_models() -> IntelligenceModels: ...
def elevenlabs_api_key_status() -> ElevenLabsKeyStatus: ...
def save_elevenlabs_api_key(key: str) -> None: ...
def clear_elevenlabs_api_key() -> None: ...
```

- `list_agent_providers` starts each installed runtime and returns `AgentProviders` (`agent_providers` with `agent_provider`, `installed`, `signed_in`, `signed_in_with`, `problem`). Never exposes account email addresses. Has `describe()`.
- `list_audio_providers` connects to each audio provider's MCP server per installed agent provider and returns `AudioProviders` (`audio_providers` with `audio_provider`, `mcp_server`, and per-provider `signed_in`, `sign_in` command, `problem`). Has `describe()`.
- `sign_in_audio_provider` signs an agent provider in, in the process's terminal and the user's browser, and returns which one it was. `agent_provider` defaults to the first installed one. Raises `AudioProductionError` with reason `mcp-not-signed-in` when it was not signed in.
- `list_intelligence_models` returns `IntelligenceModels` (`models` with `agent_provider`, `id`, `label`, `reasoning_efforts`, `hearing`; `default` choice; and `default_reasoning_efforts`). Has `describe()`.
- `elevenlabs_api_key_status` returns `ElevenLabsKeyStatus` (`source`: `"environment"`, `"saved"`, or `None`; `saved`: `bool`).
- `save_elevenlabs_api_key` saves a key to the OS credential store. Raises `bad-key` if the key is empty or contains whitespace, or `no-credential-store` if no store is available.
- `clear_elevenlabs_api_key` removes the saved key, if present.

## CLI

See [CLI overview](../04-cli.md) for `--json` and exit codes.

### `list-agent-providers`

Reports installation and sign-in status for `codex` and `claude` by querying each installed runtime.

```bash
audio-production list-agent-providers [--json]
```

### `list-audio-providers`

Reports ElevenLabs sign-in for each agent provider and Sound availability through Codex.

```bash
audio-production list-audio-providers [--json]
```

### `sign-in-audio-provider`

Signs an agent provider in to ElevenLabs in a browser. With `--audio-provider chatgpt` it checks the existing Codex sign-in and Sound connection. Exits `1` when it was not signed in.

```bash
audio-production sign-in-audio-provider [--agent-provider codex|claude] [--audio-provider elevenlabs|chatgpt]
```

### `list-intelligence-models`

Lists the default agent choice and curated models, reasoning efforts, and hearing support for installed agent providers.

```bash
audio-production list-intelligence-models [--json]
```
