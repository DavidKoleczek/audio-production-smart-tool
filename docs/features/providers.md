# Providers

Model-backed capabilities run an AI agent through an agent provider (`codex` or `claude`). Generating sound effects connects that agent provider to an audio provider (ElevenLabs or ChatGPT Sound) over MCP.

## Agent providers

Install one or both agent providers through optional package extras (`codex`, `claude`, or `all`). When no agent provider is specified, Audio Production selects the first installed provider in order: `codex`, then `claude`.

- `codex`: Built on the [OpenAI Codex SDK](https://github.com/openai/codex/tree/main/sdk/python). Uses the Codex CLI sign-in (ChatGPT or API key) and `~/.codex/config.toml`. Default model: `gpt-6.3-astra` at `medium` reasoning effort.
- `claude`: Built on the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python). Uses Claude Code settings and credentials (`ANTHROPIC_API_KEY` or a cloud provider). Default model: `claude-opus-5-6` at `medium` reasoning effort. On Windows, its shell is Git Bash, or Claude Code's PowerShell tool if Git Bash is absent.

An agent runs inside the workspace with its provider's shell, file, and web tools plus the user's configured MCP servers. Runs execute without interactive approval prompts and without a tool to ask the user questions. Claude runs in auto mode, where Claude Code refuses actions it judges risky and tells the agent why.

Both providers implement the `Intelligence` protocol in `audio_production.intelligence.interface`.

- `capabilities/produce_sfx/agent_setup/agent_request.py`: What a sound effects agent is given: its prompt, skills, MCP servers, and environment.
- `intelligence/codex/setup.py`: The Codex SDK options made from it.
- `intelligence/claude/setup.py`: The Claude Agent SDK options made from it.

## Intelligence models and hearing

Listing intelligence models returns the curated models for installed agent providers, their supported reasoning efforts, default efforts, and whether each model has `hearing`.

- A capability also accepts any other model name supported by its agent provider.
- Among the listed models, only `gpt-6.3-astra` has `hearing` (it can listen to audio returned by a tool).
- Claude Code returns tool audio to the agent as a notice that it was saved to a file, so Claude models inspect generated audio with `view-audio` instead.

## Audio providers

Select the audio provider independently of the agent with `--audio-provider`. For transcription providers, see [Speech to text](speech-to-text.md).

### ChatGPT Sound

Install the `codex` extra, sign in to Codex with ChatGPT and enable the Sound plugin. Both Codex and Claude agents use that connection. No ElevenLabs sign-in is required.

`create-chatgpt-sfx` opens an ephemeral Codex thread, checks the Sound connector on `codex_apps`, and calls it through `mcpServer/tool/call` without starting an agent turn. The connection retains the MCP resource links until the files are downloaded.

### ElevenLabs

Sound effect generation uses ElevenLabs's hosted [MCP server](https://elevenlabs.io/docs/eleven-api/resources/mcp-server) at `https://api.elevenlabs.io/v1/mcp` (named `elevenlabs`) and does not use an API key.

Each agent provider signs in to the ElevenLabs MCP server once, with [`sign-in-audio-provider`](#sign-in-audio-provider), which opens a browser for OAuth. It runs the runtime that comes with the agent provider's SDK, so the Codex CLI and Claude Code do not have to be installed. Sign-in is keyed by server name and URL and applies to every workspace.

- `codex`: Modifies nothing in `~/.codex/config.toml`.
- `claude`: Claude Code only signs in to servers registered in its settings, so the server is added there for `claude/` in the user's state directory.

## ElevenLabs API key

`speech-to-text` reads `ELEVENLABS_API_KEY` from the environment, falling back to a key saved in the OS [credential store](../06-storage.md#credential-store). Create a key with Speech to Text access at [ElevenLabs](https://elevenlabs.io/app/developers/api-keys).

- Keys can also be saved from the app's Settings menu via a local dialog on the server.
- The key is never written to disk by the tool or returned by any API or MCP tool.
- On systems without a credential store, `save_elevenlabs_api_key` raises `no-credential-store`; set `ELEVENLABS_API_KEY` instead.

## How calls reach ElevenLabs

- Deterministic ElevenLabs calls (`create-elevenlabs-sfx`) invoke the MCP server through an agent provider's stored sign-in via `mcp_connection` in `audio_production.intelligence.interface` without running an AI model. Because neither SDK documents this connection path, the `codex` and `claude` extras pin `openai-codex` and `claude-agent-sdk` to exact versions.
- When an agent runs, Audio Production replaces any `elevenlabs` MCP server in the user's settings with its managed configuration. The agent can call all of the server's tools except `get_more_tools` (disabled because it only logs agent intent to ElevenLabs), and is instructed to use `create-elevenlabs-sfx` unless the user requests an ElevenLabs tool or the command does not cover the task.
- A run waits up to one minute for the MCP server to connect before sending its first message. Missing sign-in fails with reason `mcp-not-signed-in` (including the sign-in command); a connection timeout fails with `mcp-not-connected`.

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
