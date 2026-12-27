# Speech to text

`speech-to-text` transcribes audio and video files with word-level timestamps. It runs deterministically without an agent.

- Accepts any audio or video file readable by ffmpeg, anywhere on disk. Does not require or modify a workspace.
- Timestamps are in seconds from the start of the file (aligned to the video timeline when an audio track has a non-zero start offset).
- Language is auto-detected unless specified via provider options.

## Providers

`--audio-provider` selects the transcription provider (currently only `elevenlabs`).

### ElevenLabs

Uses the [ElevenLabs Speech-to-Text API](https://elevenlabs.io/docs/api-reference/speech-to-text/convert) (`scribe_v3` by default; override with `model_id`) with an [ElevenLabs API key](providers.md#elevenlabs-api-key).

- Accepts all API parameters via `--option` / `options` (run `audio-production speech-to-text --help` for the full list).
- Uploads mono 16 kHz 16-bit FLAC with metadata and filename stripped (`use_multi_channel` preserves channels; `file_format=pcm_s16le_16` sends raw PCM instead).
- `source_url` transcribes a remote URL instead of a local file; `token` authenticates with a single-use token instead of an API key.
- Billed per call (~18 credits per minute of audio; some options add surcharges).
- Request timeout is 15 minutes.

## Python API

In `audio_production.lib` (see [Library overview](../03-library.md) for `AudioProductionError`):

```python
async def speech_to_text(
    path: Path | None = None,
    audio_provider: SpeechToTextProvider = "elevenlabs",
    options: Mapping[str, JsonValue] | None = None,
) -> Transcript: ...
```

- `options`: Provider-specific options, such as `{"diarize": True, "keyterms": ["Skiff"]}`. Pass `path=None` when specifying `source_url` or `cloud_storage_url`.
- Returns `Transcript`: `text` (empty if no speech), `words` (list of `SpokenWord` with `text`, `start_seconds`, `end_seconds`, `speaker`), `language`, `audio_provider`, `model`, `credits`, `message` (provider status message instead of a transcript, such as for webhooks), and `response` (raw provider response dict, populated when `options` are passed). `describe()` formats timestamped lines grouped by sentence, pause (>= 0.5 s), and speaker.
- Raises `bad-arguments`, `no-such-file`, `not-audio`, `no-api-key`, `transfer-failed`, `transcription-failed`, or `transcription-unfinished`.

## CLI

See [CLI overview](../04-cli.md) for `--json` and exit codes.

### `speech-to-text`

Prints timestamped lines grouped by sentence, pause (>= 0.5 s), and speaker (with `diarize=true`), or `Transcript` JSON with `--json`. Credits used are printed to stderr.

```bash
audio-production speech-to-text [<path>] [--audio-provider elevenlabs] [--option <name>=<value>]... [--json]
```

- `<path>`: Audio or video file to transcribe. Omit when passing `source_url` or `cloud_storage_url`.
- `--audio-provider`: Transcription provider (`elevenlabs`, default).
- `--option <name>=<value>`: Provider option passed through to the API. Repeatable for multiple options or list values.
