# Producing audio with an agent

`produce-audio` starts an agent in the workspace that makes sound effects, speech, or both from a plain-language request. For a finished prompt or text, use the commands on [Sound effects](sound-effects.md) and [Speech](speech.md). See [Providers](providers.md) for setup.

## The agent

- The agent runs in the workspace with `audio-production` and its prompting skills, generates sound effects (`create-elevenlabs-sfx` or `create-chatgpt-sfx`) and speech (`create-elevenlabs-speech`), and opens new sounds in an app tab.
- `kind` sets the request's focus unless the prompt says otherwise (the agent decides when omitted):
  - `sfx` and `speech` generate that kind of audio.
  - `chat` answers questions or works on existing workspace audio, generating new sounds only when asked.
- Generation settings passed on the request (such as `duration_seconds`, `takes`, or `voice`) act as defaults when the agent omits those flags.
- For speech, the agent receives your saved ElevenLabs [voices](speech.md#voices). If voices cannot be read (for example, without an API key), the run continues without speech.
- Models with `hearing` can listen to workspace audio and reference clips directly (up to the first minute). Other models inspect audio with `view-audio`.
- Runs can execute in the foreground or detached in a background process that survives caller exit.

## Transcripts

Pass a `transcript` to guarantee the exact words spoken.

- If the agent omits text on `create-elevenlabs-speech`, the whole transcript is spoken.
- Otherwise, the text must match a passage of the transcript (allowing long scripts to be split across files), with optional `[delivery]` tags such as `[whispers]`.
- Text outside the transcript fails with `not-in-transcript` before anything is billed. Whitespace and quote/dash variants are normalized; casing and other punctuation must match.

## Drafts

Pass `draft` to have the agent prepare generation forms without generating or billing audio.

- Every generation command the agent runs saves an editable form in an app tab instead (see [Drafts](tabs.md#drafts)).
- ElevenLabs MCP tools are disabled during a draft run.

## Chats, sessions, and concurrency

A chat is an initial `produce-audio` request and any follow-up requests that continue it.

- Multiple agents can run concurrently in the same workspace in separate chats.
- Starting a second request in a chat with a running agent fails with `already-running`.
- Continuing a chat (`resume_session=True`, the default) resumes its last agent session. Without a prior session, or when switching agent providers, a new session starts in the same chat with a summary of the last 20 requests.
- Starting with `resume_session=False` and no `chat` opens a new chat; passing a session ID resumes that specific session.
- New sessions name their chat with `rename-chat`. Until named, the app shows the first line of the initial prompt.

## Steering and cancelling

While an agent is running, callers from any process can send follow-up instructions (`steer-audio`, optionally with new reference files) or stop it (`cancel-audio`).

- Steering and cancel requests are delivered within about a second.
- Cancelling keeps files already saved, but cannot stop a take ElevenLabs has already started, which is still billed.

## References

`produce-audio` and `steer-audio` accept any file in `references` (images, scripts, audio clips, and so on) for the agent to inspect.

- Workspace audio files are referenced by workspace name.
- External files are copied into the run's `references/` folder so they stay available to later requests in the chat.

Activity is stored under `.audio-production/.agents/sfx/`. See [Storage](../06-storage.md#sound-data-agentssfx).

## Python API

In `audio_production.lib` (see [Library overview](../03-library.md) for `workspace` and `AudioProductionError`):

```python
async def produce_audio(
    prompt: str = "",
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
    kind: RequestKind | None = None,
    transcript: str | None = None,
    voice: str | None = None,
    stability: float | None = None,
    similarity: float | None = None,
    clone_strength: float | None = None,
    language: str | None = None,
    output_format: SpeechFormat | None = None,
    filter: SpeechFilter | None = None,
    room: SpeechRoom | None = None,
    echo: float | None = None,
    background: SpeechBackground | None = None,
    distance: float | None = None,
    position: float | None = None,
    draft: bool = False,
) -> Run: ...


def steer_audio(
    message: str,
    workspace: Path | None = None,
    origin: str | None = None,
    run_id: str | None = None,
    references: list[Path] | None = None,
) -> None: ...


def cancel_audio(workspace: Path | None = None, run_id: str | None = None) -> None: ...
def read_audio_activity(workspace: Path | None = None, after: str | None = None) -> AudioActivity: ...
def rename_chat(name: str, run_id: str | None = None, workspace: Path | None = None) -> str: ...
def stopped_by_signals(run: Run) -> AbstractContextManager[None]: ...
```

- `produce_audio` starts an agent and returns a `Run` handle once persisted. `prompt` can be empty with a `transcript`. `timeout_seconds` stops the run as `timed-out` when elapsed; `detach=True` runs the agent in a child process that survives caller exit. Raises `already-running` if the target chat has an active agent, `no-such-run` if `chat` is unknown, `no-such-file` if a reference path does not exist, or `no-such-voice` or `ambiguous-voice` for `voice`. `intelligence` overrides the provider runtime (for testing; incompatible with `detach=True`).
- `Run` exposes:
  - Attributes: `run_id`, `workspace`, `session_id`.
  - `events()`: Async iterator yielding `RunEvent` items from the start and then live (`started`, `agent`, `steered`, and terminal `finished` or `failed`).
  - `steer(message, origin=None, references=None)`: Delivers a steering message to the running agent.
  - `cancel()`: Stops the run and waits for it to finish as `cancelled`.
  - `result()`: Waits for and returns `RunResult` (`run_id`, `workspace`, `status`, `message`, `session_id`, `usage` with token counts and optional USD `cost`, and `error`). `status` is `done`, `failed`, `cancelled`, or `timed-out`.
- `steer_audio` and `cancel_audio` signal a running agent from any process; both raise `not-running` when the run is inactive.
- `read_audio_activity` returns `AudioActivity`: `runs` (`RunRecord` list, crashed runs reported as `failed`), `events` (`RunEvent` list, filtered after `after`), `calls` (`AudioCall` list of both kinds with `AudioTake` entries, where `status` is `unknown` if a run ended before the provider finished), `chat_names`, `flow` (`SfxFlow | None`), `credits` (`AudioCredits | None`), and `cursor`.
- `rename_chat` returns the chat's resulting name; raises `no-such-run` if `run_id` is unknown. `run_id=None` is permitted only inside a `produce_audio` agent command for its own chat, preserving any existing name.
- `stopped_by_signals(run)` returns a context manager that stops `run` on process-terminating signals and restores signal handlers on exit.

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, `--json`, and exit codes.

### `produce-audio`

Streams progress to stderr and prints the agent's final message and saved file paths to stdout, or one `RunEvent` JSON line per event with `--json`. Exits `0` when done and `1` on failure, timeout, or cancellation; `Ctrl+C` cancels the run.

```bash
audio-production produce-audio [<prompt>] [options]
```

- `<prompt>`: Plain-language description for the agent. Can be omitted with `--transcript-file`.
- `--kind sfx|speech|chat`: What the request is for.
- `--transcript-file <file>`: UTF-8 text file with the exact words to speak.
- `--reference <file>`: Repeatable file path for the agent to inspect.
- `--takes <n>`: Takes per sound (`1` to `4`).
- `--draft`: Fill sounds in as forms in tabs without making them.
- `--chat <id>`: Any run ID in an existing chat to continue; defaults to the last chat.
- `--resume-session true|false|<id>`: Continue the chat's last session (`true`, default), start a new session (`false`; starts a new chat when `--chat` is omitted), or resume a specific session ID.
- `--agent-provider <name>`: `codex` or `claude`.
- `--model <id>`: Agent model ID (see `list-intelligence-models`).
- `--reasoning-effort <level>`: Model reasoning effort.
- `--timeout-seconds <n>`: Maximum run duration before stopping as `timed-out`.
- `--origin <name>`: Caller label recorded on the run (such as `app`).
- `--detach`: Launch the agent in a background process, print the first event, and exit `0`.

For sound effects:

- `--audio-provider elevenlabs|chatgpt`: Selects the sound effects provider (defaults to the chat's previous provider, or ElevenLabs for a new chat).
- `--sfx-model <id>`: ElevenLabs sound effects model ID.
- `--duration-seconds <n>`: Target duration in seconds.
- `--loop`, `--no-loop`: Request a seamless loop or leave the instruction out.
- `--prompt-influence <n>`: Prompt adherence (`0` to `1`).
- `--new-flow`: Start a new ElevenLabs flow with the next sound effect.

For speech, `--voice`, `--stability`, `--similarity`, `--clone-strength`, `--language`, `--output-format`, `--filter`, `--room`, `--echo`, `--background`, `--distance`, and `--position`, as [`create-elevenlabs-speech`](speech.md#create-elevenlabs-speech) takes them.

### `steer-audio`

Sends a message to a running agent. Prints nothing.

```bash
audio-production steer-audio --message <text> [--reference <file>]... [--run <id>] [--origin <name>] [--workspace <dir>]
```

- `--message`: Instruction delivered to the agent.
- `--reference <file>`: Repeatable file path for the agent to inspect.
- `--run`: Target run ID; may be omitted when only one agent is running in the workspace.
- `--origin <name>`: Caller label recorded on the steering event.

### `cancel-audio`

Stops a running agent. Prints nothing.

```bash
audio-production cancel-audio [--run <id>] [--workspace <dir>]
```

### `read-audio-activity`

Prints text events (timestamp, run ID, kind, text), running run IDs, and the next `--after` cursor, or full `AudioActivity` JSON with `--json`.

```bash
audio-production read-audio-activity [--after <cursor>] [--workspace <dir>] [--json]
```

- `--after`: Cursor returned by a previous call to read only newer events.

### `rename-chat`

Renames a chat and prints the resulting name.

```bash
audio-production rename-chat --name <name> [--run <id>] [--workspace <dir>]
```

- `--run`: Any run ID in the chat. May be omitted only when invoked by a `produce-audio` agent for its own chat.
