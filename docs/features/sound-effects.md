# Sound effects

Use `produce-sfx` for an agent to write prompts and check takes. For a finished prompt, use `create-elevenlabs-sfx` or `create-chatgpt-sfx`. See [Providers](providers.md) for setup.

## Agent-driven production

`produce-sfx` starts an agent in the workspace to fulfill a plain-language request.

- The agent has `audio-production` on its `PATH`, a prompting skill for each audio provider (`prompting-elevenlabs-sounds` and `prompting-chatgpt-sounds`), and the tool's own skill.
- It makes sounds with the selected audio provider, and with the other one when the request asks for it.
- It writes a prompt for each sound, calls the provider's command to generate and save files, and places new sounds into an appropriate existing or new app tab.
- Any parameter set on the `produce-sfx` request (`sfx_model`, `duration_seconds`, `loop`, `prompt_influence`, `takes`, `new_flow`) applies automatically when the agent omits that flag in its generation command.
- If the selected model has `hearing`, the agent receives a `listen` tool that plays workspace audio or reference clips as a small MP3 (up to the first minute). Models without `hearing` check generated sounds with `view-audio` and are told they cannot hear reference clips.
- Runs can execute in the foreground or detached in a child process that survives after the caller exits.

### Chats, sessions, and concurrency

A chat is an initial `produce-sfx` request and any follow-up requests that continue it.

- Multiple agents can run concurrently in the same workspace as long as each works in a separate chat.
- Starting a second request in a chat that already has a running agent fails with reason `already-running`.
- Continuing a chat (`resume_session=True`, the default) resumes its last agent session. If there is no prior session or the request switches agent providers, a new session starts in the same chat and receives a summary of the last 20 requests (prompts, attached references, and generated sounds with their prompts).
- Starting with `resume_session=False` and no `chat` opens a new chat; passing a specific session ID resumes that session.
- New sessions are instructed to name their chat with `rename-chat`. Until named, the app shows the first line of the chat's initial prompt.

### Steering and cancelling

While an agent is running, callers from any process can send it instructions (`steer-sfx`, optionally with new reference files) or stop it (`cancel-sfx`).

- Steering messages and cancel requests are delivered through files in the run folder polled every second.
- Cancelling keeps files already saved and cannot stop a take ElevenLabs has already started, which is still billed.

### References

`produce-sfx` requests and `steer-sfx` messages accept any file in `references` (images, scripts, audio clips, and so on) for the agent to inspect.

- Workspace audio files are referenced by their workspace name.
- External files are copied into the run's `references/` folder so they remain available for later requests in the chat.

## Direct generation

### ChatGPT Sound

`create-chatgpt-sfx` uses the Sound plugin through Codex without an agent turn.

- A sound is named by its path with or without `.wav`. Retakes inherit the prompt, duration and loop setting. Setting `defaults` resets an omitted duration or loop setting instead.
- Each take is a separate request. The original WAV is the only audio saved. The continuation data stays in `.agents/sfx/sound/`.
- Use `tab` for app placeholders and `replace` to overwrite one file. Further takes are numbered.
- The same request again goes on with an interrupted one: it checks the takes Sound has a task ID for, and makes the others. A blocked or failed generation stops the call.
- A command run by an agent waits about 90 seconds for its takes, then asks for the same command again.
- A loop is requested in the prompt. The ElevenLabs model, prompt influence and flow settings do not apply.

### ElevenLabs

`create-elevenlabs-sfx` runs one ElevenLabs sound generation call with no AI agent. Several calls can run concurrently; a call typically finishes in about ten seconds.

- A sound is identified by its `name` (its path in `.audio-production/` with or without `.mp3`). Calling again with an existing sound's name creates a retake on that sound's ElevenLabs node.
- By default, a retake inherits its previous `prompt`, `duration_seconds`, `loop`, `prompt_influence`, and `sfx_model` for any parameter left unset. Setting `defaults` resets omitted parameters to ElevenLabs's defaults instead.
- Passing `replace` overwrites the named file with 1 take. Otherwise, the first take of a new sound uses `name` and additional takes are numbered (`doors/slam-2.mp3`, `doors/slam-3.mp3`).
- Passing `tab` adds the takes to that app tab and displays loading placeholders while generating (see [Tabs](tabs.md#new-marks-and-generation-placeholders)).
- If a call is interrupted before its takes are saved, repeating the same call resumes waiting for those takes without charging credits again. Repeating the same call while one is still running in the same process creates a separate sound.

## ElevenLabs flows, formats, and credits

- All ElevenLabs sounds in a workspace share one ElevenLabs flow, created automatically on the first sound (or recreated if ElevenLabs no longer has it). Flows are named `<workspace-folder> (Audio Production)`, with numeric suffixes for subsequent flows created via `new_flow`.
- Each sound gets one `sfx` node labeled with its workspace name. Retakes re-run that node so earlier takes stay grouped on it.
- New nodes are placed in rows beneath existing nodes without moving existing ones.
- Before generating, Audio Production checks the account's credits against the maximum cost of the call and aborts without generating if credits are insufficient. ElevenLabs's reported credit counter trails actual usage by a few minutes.
- Takes are billed per second of `duration_seconds`, or at a fixed rate when duration is automatic.
- ElevenLabs returns MP3 audio at 44.1 kHz only.
- `save-sfx` downloads an individual take by its `generation_id` or an ElevenLabs `download_url`, verifying that it decodes as audio before saving and writing its provenance record.

Activity and records are stored under `.audio-production/.agents/sfx/`. See [Storage](../06-storage.md#sound-effects-data-agentssfx).

## Python API

In `audio_production.lib` (see [Library overview](../03-library.md) for `workspace` and `AudioProductionError`):

```python
async def produce_sfx(
    prompt: str,
    workspace: Path | None = None,
    references: list[Path] | None = None,
    sfx_model: SfxModel | None = None,
    duration_seconds: float | None = None,
    loop: bool | None = None,
    prompt_influence: float | None = None,
    takes: int | None = None,
    new_flow: bool = False,
    chat: str | None = None,
    resume_session: bool | str = True,
    agent_provider: AgentProvider | None = None,
    model: str | None = None,
    reasoning_effort: ReasoningEffort | None = None,
    timeout_seconds: float | None = None,
    origin: str | None = None,
    detach: bool = False,
    intelligence: Intelligence | None = None,
    audio_provider: AudioProvider | None = None,
) -> Run: ...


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
) -> SfxCreated: ...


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
) -> SfxCreated: ...


def steer_sfx(
    message: str,
    workspace: Path | None = None,
    origin: str | None = None,
    run_id: str | None = None,
    references: list[Path] | None = None,
) -> None: ...


def cancel_sfx(workspace: Path | None = None, run_id: str | None = None) -> None: ...
def read_sfx_activity(workspace: Path | None = None, after: str | None = None) -> SfxActivity: ...
def rename_chat(name: str, run_id: str | None = None, workspace: Path | None = None) -> str: ...


def save_sfx(
    name: str,
    take: str | None = None,
    url: str | None = None,
    replace: bool = False,
    workspace: Path | None = None,
) -> SfxRecord: ...


def stopped_by_signals(run: Run) -> AbstractContextManager[None]: ...
```

- `produce_sfx` starts an agent and returns a `Run` handle once persisted. `timeout_seconds` stops the run as `timed-out` when elapsed; `detach=True` runs the agent in a child process that survives caller exit. Raises `already-running` if the target chat has an active agent, `no-such-run` if `chat` is unknown, or `no-such-file` if a reference path does not exist. `intelligence` overrides the provider runtime (for testing; incompatible with `detach=True`).
- `Run` exposes:
  - Attributes: `run_id`, `workspace`, `session_id`.
  - `events()`: Async iterator yielding `RunEvent` items from the start and then live (`started`, `agent`, `steered`, and terminal `finished` or `failed`).
  - `steer(message, origin=None, references=None)`: Delivers a steering message to the running agent.
  - `cancel()`: Stops the run and waits for it to finish as `cancelled`.
  - `result()`: Waits for and returns `RunResult` (`run_id`, `workspace`, `status`, `message`, `session_id`, `usage` with token counts and optional USD `cost`, and `error`). `status` is `done`, `failed`, `cancelled`, or `timed-out`.
- `create_chatgpt_sfx` returns `SfxCreated` with the call, WAV records, optional tab and no credits. Duration is 0.1 to 180 seconds in steps of 0.1. A new sound defaults to 5 seconds and one take.
- `create_elevenlabs_sfx` returns `SfxCreated`: `call` (`SfxCall`), `saved` (list of `SfxRecord`), `credits` (`SfxCredits | None`), and `tab` (`AppTab | None`). `prompt` is up to 450 characters (required for new sounds); `duration_seconds` is `0.5` to `30`; `prompt_influence` is `0` to `1`; `takes` is `1` to `4`; `sfx_model` is in `SFX_MODELS` (`("eleven_text_to_sound_v3",)`).
- `steer_sfx` and `cancel_sfx` signal a running agent from any process; both raise `not-running` when the run is inactive.
- `read_sfx_activity` returns `SfxActivity`: `runs` (`RunRecord` list, crashed runs reported as `failed`), `events` (`RunEvent` list, filtered after `after`), `calls` (`SfxCall` list with `SfxTake` entries, where `status` is `unknown` if a run ended before the provider finished), `chat_names`, `flow` (`SfxFlow | None`), `credits` (`SfxCredits | None`), and `cursor`.
- `rename_chat` returns the chat's resulting name; raises `no-such-run` if `run_id` is unknown. `run_id=None` is permitted only inside a `produce_sfx` agent command for its own chat, preserving any existing name.
- `save_sfx` downloads a take by `take` (generation ID) or `url` (ElevenLabs content host URL only) and returns `SfxRecord` (`name`, `audio_provider`, `model`, `prompt`, `parameters`, `duration_seconds`, `credits`, `flow_id`, `node_id`, `session_id`, `generation_id`, `saved`). Raises `no-such-take`, `already-exists`, `not-audio`, or `download-failed` (including expired ElevenLabs links).
- `stopped_by_signals(run)` returns a context manager that stops `run` on process-terminating signals and restores signal handlers on exit.

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, `--json`, and exit codes.

### `produce-sfx`

Streams progress to stderr and prints the agent's final message and saved file paths to stdout, or one `RunEvent` JSON line per event with `--json`. Exits `0` when done and `1` on failure, timeout, or cancellation; `Ctrl+C` cancels the run.

```bash
audio-production produce-sfx <prompt> [options]
```

- `<prompt>`: Plain-language description for the agent.
- `--reference <file>`: Repeatable file path for the agent to inspect.
- `--audio-provider elevenlabs|chatgpt` selects the provider for this request. Defaults to the previous provider in the same chat or ElevenLabs for a new chat.
- `--sfx-model <id>`: ElevenLabs model ID (`eleven_text_to_sound_v3`).
- `--duration-seconds <n>`: Target duration in seconds. ElevenLabs takes 0.5 to 30, ChatGPT takes 0.1 to 180 in steps of 0.1.
- `--loop`, `--no-loop`: Request a seamless loop or leave the instruction out.
- `--prompt-influence <n>`: Prompt adherence (`0` to `1`).
- `--takes <n>`: Takes per sound (`1` to `4`).
- `--new-flow`: Start a new ElevenLabs flow with the next sound.
- `--chat <id>`: Any run ID in an existing chat to continue; defaults to the last chat.
- `--resume-session true|false|<id>`: Continue the chat's last session (`true`, default), start a new session (`false`; starts a new chat when `--chat` is omitted), or resume a specific session ID.
- `--agent-provider <name>`: `codex` or `claude`.
- `--model <id>`: Agent model ID (see `list-intelligence-models`).
- `--reasoning-effort <level>`: Model reasoning effort.
- `--timeout-seconds <n>`: Maximum run duration before stopping as `timed-out`.
- `--origin <name>`: Caller label recorded on the run (such as `app`).
- `--detach`: Launch the agent in a background process, print the first event, and exit `0`.

### `create-chatgpt-sfx`

Prints the saved WAV paths and durations, or `SfxCreated` with `--json`.

```bash
audio-production create-chatgpt-sfx --name phones/desk --prompt "Rotary phone ringing twice in a quiet office" --duration-seconds 10 --tab Phones
```

Use `--takes` for 1 to 4 takes. Use `--loop` or `--no-loop` to change the loop setting. Use `--replace` for a single take. Use `--defaults` to reset an omitted duration or loop setting on a retake.

### `create-elevenlabs-sfx`

Prints each saved file with its duration and total credits used, or `SfxCreated` with `--json`.

```bash
audio-production create-elevenlabs-sfx --name <name> [options]
```

- `--name`: Target path in `.audio-production/` (with or without `.mp3`). Existing sound names trigger a retake.
- `--prompt <text>`: Prompt sent to ElevenLabs (required for new sounds; omitted on retakes keeps the previous prompt).
- `--duration-seconds <n>`: Duration (`0.5` to `30`).
- `--loop`, `--no-loop`: Enable or disable seamless looping.
- `--prompt-influence <n>`: Prompt adherence (`0` to `1`).
- `--takes <n>`: Number of takes (`1` to `4`).
- `--sfx-model <id>`: ElevenLabs model ID.
- `--tab <name>`: App tab name to show the takes in (reuses matching tab or opens a new one).
- `--replace`: Overwrite the file named by `--name` with 1 take.
- `--new-flow`: Create a new ElevenLabs flow for this sound and later ones.
- `--defaults`: On a retake, reset omitted parameters to ElevenLabs's defaults instead of keeping prior values.
- `--agent-provider <name>`: Agent provider whose ElevenLabs sign-in is used.

### `steer-sfx`

Sends a message to a running agent. Prints nothing.

```bash
audio-production steer-sfx --message <text> [--reference <file>]... [--run <id>] [--origin <name>] [--workspace <dir>]
```

- `--message`: Instruction delivered to the agent.
- `--reference <file>`: Repeatable file path for the agent to inspect.
- `--run`: Target run ID; may be omitted when only one agent is running in the workspace.
- `--origin <name>`: Caller label recorded on the steering event.

### `cancel-sfx`

Stops a running agent. Prints nothing.

```bash
audio-production cancel-sfx [--run <id>] [--workspace <dir>]
```

### `read-sfx-activity`

Prints text events (timestamp, run ID, kind, text), running run IDs, and the next `--after` cursor, or full `SfxActivity` JSON with `--json`.

```bash
audio-production read-sfx-activity [--after <cursor>] [--workspace <dir>] [--json]
```

- `--after`: Cursor returned by a previous call to read only newer events.

### `rename-chat`

Renames a sound effects chat and prints the resulting name.

```bash
audio-production rename-chat --name <name> [--run <id>] [--workspace <dir>]
```

- `--run`: Any run ID in the chat. May be omitted only when invoked by a `produce-sfx` agent for its own chat.

### `save-sfx`

Downloads one ElevenLabs take into `.audio-production/` and prints its name and duration, or `SfxRecord` with `--json`.

```bash
audio-production save-sfx --name <name> (--take <id> | --url <link>) [--replace] [--workspace <dir>] [--json]
```

- `--name`: Output path ending in `.mp3`.
- `--take`: Generation ID of a take previously created in this workspace.
- `--url`: Full ElevenLabs `download_url` in place of `--take`.
- `--replace`: Overwrite an existing file at `--name`.
