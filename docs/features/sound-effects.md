# Sound effects

`create-elevenlabs-sfx` and `create-chatgpt-sfx` make a sound effect from a finished prompt, with no AI agent. For an agent to write the prompts and check the takes, use [`produce-audio`](produce-audio.md). See [Providers](providers.md) for setup.

## ChatGPT Sound

`create-chatgpt-sfx` generates WAV sound effects through Codex's ChatGPT Sound connector without an AI agent.

- Identify a sound by its path in `.audio-production/` (with or without `.wav`). Calling with an existing name creates a retake that inherits the previous prompt, duration, and loop setting; pass `defaults` to reset omitted duration and loop settings instead.
- Each take is a separate request, saved as WAV. Pass `replace` to overwrite the target file with 1 take; otherwise additional takes are numbered.
- Pass `tab` to show loading placeholders in an app tab, or `draft` to save an editable form without generating audio (see [Tabs](tabs.md)).
- Repeating an interrupted call resumes waiting for any takes already started and generates the remaining ones. A blocked or failed take stops the call.
- When invoked by an agent, a call waits about 90 seconds before asking the agent to run the same command again to continue waiting.
- Seamless looping is requested through the prompt. ElevenLabs-specific settings (model, prompt influence, flow) do not apply.

## ElevenLabs

`create-elevenlabs-sfx` generates MP3 sound effects through ElevenLabs with no AI agent. Multiple calls can run concurrently.

- Identify a sound by its path in `.audio-production/` (with or without `.mp3`). Calling with an existing name creates a retake on that sound's ElevenLabs node.
- By default, a retake inherits its previous `prompt`, `duration_seconds`, `loop`, `prompt_influence`, and `sfx_model`. Pass `defaults` to reset omitted parameters to ElevenLabs's defaults instead.
- Pass `replace` to overwrite the target file with 1 take; otherwise additional takes are numbered (`doors/slam-2.mp3`, `doors/slam-3.mp3`).
- Pass `tab` to show loading placeholders in an app tab, or `draft` to save an editable form without generating audio (see [Tabs](tabs.md)).
- Repeating an interrupted call resumes waiting for pending takes without charging credits again.

## ElevenLabs flows, formats, and credits

- All ElevenLabs sounds in a workspace share one flow (`<workspace-folder> (Audio Production)`), created automatically on first use (or started fresh with `new_flow`).
- Each sound has one `sfx` node labeled with its workspace name so retakes stay grouped together.
- Audio Production checks account credits before generating and aborts if credits are insufficient.
- ElevenLabs returns MP3 audio.
- `save-sfx` downloads a single take by its `generation_id` or an ElevenLabs `download_url`, verifying that it decodes as audio before saving and recording provenance.

Activity and records are stored under `.audio-production/.agents/sfx/`. See [Storage](../06-storage.md#sound-data-agentssfx).

## Python API

In `audio_production.lib` (see [Library overview](../03-library.md) for `workspace` and `AudioProductionError`):

```python
async def create_chatgpt_sfx(
    name: str,
    prompt: str | None = None,
    duration_seconds: float | None = None,
    loop: bool | None = None,
    takes: int | None = None,
    tab: str | None = None,
    replace: bool = False,
    defaults: bool = False,
    workspace: Path | None = None,
    draft: bool = False,
) -> AudioCreated: ...


async def create_elevenlabs_sfx(
    name: str,
    prompt: str | None = None,
    duration_seconds: float | None = None,
    loop: bool | None = None,
    prompt_influence: float | None = None,
    takes: int | None = None,
    sfx_model: SfxModel | None = None,
    tab: str | None = None,
    replace: bool = False,
    new_flow: bool = False,
    defaults: bool = False,
    workspace: Path | None = None,
    agent_provider: AgentProvider | None = None,
    draft: bool = False,
) -> AudioCreated: ...


def save_sfx(
    name: str,
    take: str | None = None,
    url: str | None = None,
    replace: bool = False,
    workspace: Path | None = None,
) -> AudioRecord: ...
```

- `create_chatgpt_sfx` returns `AudioCreated` with the call, WAV records, optional tab, and no credits. A new sound defaults to 5 seconds and one take.
- `create_elevenlabs_sfx` returns `AudioCreated`: `call` (`AudioCall`), `saved` (list of `AudioRecord`), `credits` (`AudioCredits | None`), and `tab` (`AppTab | None`). `prompt` is required for new sounds; `prompt_influence` is `0` to `1`; `takes` is `1` to `4`; `sfx_model` is a model ID from `SFX_MODELS`.
- `save_sfx` downloads a take by `take` (generation ID) or `url` (ElevenLabs content host URL only) and returns `AudioRecord` (`name`, `audio_provider`, `model`, `prompt`, `parameters`, `duration_seconds`, `credits`, `flow_id`, `node_id`, `session_id`, `generation_id`, `saved`). Raises `no-such-take`, `already-exists`, `not-audio`, or `download-failed` (including expired ElevenLabs links).

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, `--json`, and exit codes.

### `create-chatgpt-sfx`

Prints the saved WAV paths and durations, or `AudioCreated` with `--json`.

```bash
audio-production create-chatgpt-sfx --name <name> [options]
```

- `--name`: Target path in `.audio-production/` (with or without `.wav`). Existing sound names trigger a retake.
- `--prompt <text>`: Prompt sent to ChatGPT Sound (required for new sounds; omitted on retakes keeps the previous prompt).
- `--duration-seconds <n>`: Duration in seconds (defaults to `5` for new sounds; provider limits apply).
- `--loop`, `--no-loop`: Request a seamless loop or disable looping.
- `--takes <n>`: Number of takes (`1` to `4`, default `1`).
- `--tab <name>`: App tab name to show the takes in (reuses matching tab or opens a new one).
- `--replace`: Overwrite the file named by `--name` with 1 take.
- `--defaults`: On a retake, reset omitted duration and loop settings to defaults instead of keeping prior values.
- `--draft`: Save an editable form in the tab without generating audio.

### `create-elevenlabs-sfx`

Prints each saved file with its duration and total credits used, or `AudioCreated` with `--json`.

```bash
audio-production create-elevenlabs-sfx --name <name> [options]
```

- `--name`: Target path in `.audio-production/` (with or without `.mp3`). Existing sound names trigger a retake.
- `--prompt <text>`: Prompt sent to ElevenLabs (required for new sounds; omitted on retakes keeps the previous prompt).
- `--duration-seconds <n>`: Duration in seconds (provider limits apply).
- `--loop`, `--no-loop`: Enable or disable seamless looping.
- `--prompt-influence <n>`: Prompt adherence (`0` to `1`).
- `--takes <n>`: Number of takes (`1` to `4`).
- `--sfx-model <id>`: ElevenLabs model ID.
- `--tab <name>`: App tab name to show the takes in (reuses matching tab or opens a new one).
- `--replace`: Overwrite the file named by `--name` with 1 take.
- `--new-flow`: Create a new ElevenLabs flow for this sound and later ones.
- `--defaults`: On a retake, reset omitted parameters to ElevenLabs's defaults instead of keeping prior values.
- `--agent-provider <name>`: Agent provider whose ElevenLabs sign-in is used.
- `--draft`: Save an editable form in the tab without generating audio.

### `save-sfx`

Downloads one ElevenLabs take into `.audio-production/` and prints its name and duration, or `AudioRecord` with `--json`.

```bash
audio-production save-sfx --name <name> (--take <id> | --url <link>) [--replace] [--workspace <dir>] [--json]
```

- `--name`: Output path ending in `.mp3`.
- `--take`: Generation ID of a take previously created in this workspace.
- `--url`: Full ElevenLabs `download_url` in place of `--take`.
- `--replace`: Overwrite an existing file at `--name`.
