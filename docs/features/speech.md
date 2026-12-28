# Speech

`create-elevenlabs-speech` generates speech from text using one of your ElevenLabs voices without an AI agent. For an agent that picks voices and directs delivery, use [`produce-audio`](produce-audio.md). Both require an [ElevenLabs API key](providers.md#elevenlabs-api-key).

## Voices

`list-voices` lists the voices you created or saved in ElevenLabs. Premade voices and unsaved library voices are excluded.

- Voices are fetched live from ElevenLabs on each call.
- Specify a voice by its ID, full name, or the part of its name before ` - ` (case-insensitive). Ambiguous names raise `ambiguous-voice`.
- Each voice reports whether it supports `clone_strength` (supported professional voice clones), any library `price` multiplier, and a `withdrawn` date if removed from the library.

## Generating speech

- Identify speech by its path in `.audio-production/`. Omit the extension to use the default format, or include one to select it.
- Calling with an existing sound name (including a numbered take) creates a retake that inherits the previous text, voice, and settings. Pass `defaults` to reset omitted settings to their defaults (`stability=0.5`, `similarity=0.75`).
- Retakes that change only effects or output format reuse the previous seed to keep delivery similar.
- Pass `replace` to overwrite the target file with 1 take; otherwise extra takes are numbered.
- Pass `tab` to show loading placeholders and results in an app tab (see [Tabs](tabs.md#new-marks-and-generation-placeholders)).
- Pass `draft` to save an editable form in the tab without generating audio (see [Drafts](tabs.md#drafts)).

## Formats and requests

- The default format is `mp3_44100_192`; `wav_48000`, `opus_48000_192`, and `mp3_44100_128` are also supported (available formats depend on your ElevenLabs plan).
- Takes run concurrently; rate-limited requests retry for up to a minute. Interrupted requests fail with `generation-unknown` without retrying to avoid double billing.

## Python API

In `audio_production.lib` (see [Library overview](../03-library.md) for `workspace` and `AudioProductionError`):

```python
def list_voices() -> Voices: ...


async def create_elevenlabs_speech(
    name: str,
    text: str | None = None,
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
    takes: int | None = None,
    tab: str | None = None,
    replace: bool = False,
    defaults: bool = False,
    workspace: Path | None = None,
    draft: bool = False,
) -> AudioCreated: ...
```

- `list_voices` returns `Voices` (`voices` with `id`, `name`, `description`, `labels`, `made`, `takes_clone_strength`, `price`, `withdrawn`, and `preview_url`). Has `describe()`. Raises `no-api-key`, `transfer-failed`, or `listing-failed`.
- `create_elevenlabs_speech` returns `AudioCreated`: `call` (`AudioCall` with `kind` `speech`, the text as `prompt`, and `speech`), `saved` (list of `AudioRecord`), and `tab`. When some takes fail, `call.error` says why. `text` and `voice` are required for new speech; `language` is a code in `SPEECH_LANGUAGES`; `output_format` is in `SPEECH_FORMATS`; `takes` is `1` to `4`.
- `create_elevenlabs_speech` raises `no-api-key`, `no-such-voice`, `ambiguous-voice`, `not-in-transcript`, `transfer-failed`, `provider-busy`, `generation-failed`, or `generation-unknown`.

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, `--json`, and exit codes.

### `list-voices`

Prints a line for each voice, or `Voices` with `--json`.

```bash
audio-production list-voices [--json]
```

### `create-elevenlabs-speech`

Prints each saved file with its duration and total credits used, or `AudioCreated` with `--json`.

```bash
audio-production create-elevenlabs-speech --name <name> [options]
```

- `--name`: Target path in `.audio-production/`. Existing names trigger a retake.
- `--text <text>`, `--text-file <file>`: What to say, or a UTF-8 text file with it.
- `--voice <name>`: Name or ID of one of the user's voices.
- `--stability <n>`: From `0`, the most expressive, to `1`, the most even.
- `--similarity <n>`: Closeness to the voice (`0` to `1`).
- `--clone-strength <n>`: Closeness to a professional voice clone's recordings (`0` to `1`).
- `--language <code>`: Language code, such as `fr`. Detected from the text by default.
- `--output-format <id>`: `mp3_44100_192`, `wav_48000`, `opus_48000_192`, or `mp3_44100_128`.
- `--takes <n>`: Number of takes (`1` to `4`).
- `--tab <name>`: App tab name to show the takes in (reuses matching tab or opens a new one).
- `--replace`: Overwrite the file named by `--name` with 1 take.
- `--defaults`: On a retake, reset omitted settings to the defaults instead of keeping prior values.
- `--draft`: Keep a form in the tab without making the speech.

Effects, where `none` removes a filter, room, or background on a retake:

- `--filter`: `phone`, `low_quality_phone`, `bright_phone`, `old_radio`, `cheap_microphone`, or `robot`.
- `--room`: `small_room`, `big_room`, `hall`, `tunnel`, `street`, `valley`, or `forest`.
- `--echo <n>`: How much of the room is heard (`0` to `1`, default `1`).
- `--background`: `cafe`, `call_center`, `city`, or `keyboard`.
- `--distance <n>`: From `0`, close, to `1`, far.
- `--position <n>`: From `-1`, left, to `1`, right.
