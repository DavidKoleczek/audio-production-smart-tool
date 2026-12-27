Transcribes an audio or video file with word-level timestamps. Does not require or modify a workspace.

Requires an ElevenLabs API key with Speech to Text access in `ELEVENLABS_API_KEY` or saved in the app settings. Never ask the user to paste the key into chat.

Audio is uploaded to ElevenLabs and billed per call (~18 credits/min). Save the output rather than re-running on the same file.

```bash
audio-production speech-to-text interview.mp4
audio-production speech-to-text .audio-production/voice/intro.flac --json > intro.json
audio-production speech-to-text interview.mp4 --option diarize=true --option keyterms=Skiff --option keyterms="Harbor Lane"
```

```python
from pathlib import Path

from audio_production.lib import speech_to_text

transcript = await speech_to_text(path=Path("interview.mp4"))
diarized = await speech_to_text(
    path=Path("interview.mp4"), options={"diarize": True, "keyterms": ["Skiff", "Harbor Lane"]}
)
```

## Arguments

- `path`: Audio or video file path. Omit when passing `source_url` or `cloud_storage_url`.
- `--audio-provider`: Transcription provider (`elevenlabs`, default).
- `--option` (library: `options`): Provider option as `name=value`. Repeatable for multiple options or list values.
- `--json` (library: `Transcript`): Output JSON with `text`, `words` (`text`, `start_seconds`, `end_seconds`, `speaker`), `language`, `audio_provider`, `model`, `credits`, `message`, and (when options are passed) raw `response`. Redirect to a file for long recordings.

## ElevenLabs options

Optional parameters forwarded to the ElevenLabs API, including any not listed here.

Input and model:

- `model_id`: Model ID (`scribe_v3` default; also `scribe_v2`, `scribe_v2_medical`).
- `source_url`: Remote audio, video, or media page URL (such as YouTube) instead of `path`.
- `cloud_storage_url`: Legacy alias for `source_url` for direct file URLs.
- `file_format`: Upload format: `other` (default, 16 kHz FLAC) or `pcm_s16le_16` (raw 16-bit 16 kHz PCM, slightly lower latency).

Language and accuracy:

- `language_code`: ISO language code (such as `en`). Auto-detected if omitted.
- `secondary_language_codes`: Additional spoken languages (`scribe_v3`).
- `keyterms`: Up to 1000 biasing terms or phrases (up to 5 words and 50 characters each). Adds 20% to cost.
- `temperature`: Sampling temperature from `0` to `2`.
- `seed`: Integer seed for best-effort determinism.

Output and formatting:

- `no_verbatim`: `true` omits filler words, false starts, and non-speech sounds.
- `tag_audio_events`: `true` includes non-speech tags such as `(laughter)`. Defaults to `false`.
- `numbers_format`: `digits` or `words` (`scribe_v3`).
- `transcript_edit`: Post-processing instructions (up to 2000 characters); returned as `edited_transcript` in `response`. Adds 30% to cost; incompatible with entities and `use_multi_channel`.
- `timestamps_granularity`: `word` (default), `character` (adds character timestamps to `response`), or `none` (omits `words`).
- `additional_formats`: JSON list of export formats, such as `[{"format": "srt"}]` (`srt`, `txt`, `docx`, `html`, `pdf`, `segmented_json`), returned under `additional_formats` in `response`.

Speakers and channels:

- `diarize`: `true` enables speaker diarization.
- `num_speakers`: Maximum number of speakers (up to 32).
- `diarization_threshold`: Voice separation threshold (higher merges more speakers). Requires `diarize`; incompatible with `num_speakers`.
- `infer_speaker_names`: `true` infers speaker names from context. Requires `diarize`.
- `use_speaker_library`: `true` matches speakers from the ElevenLabs workspace library. Requires `diarize`.
- `detect_speaker_roles`: `true` labels speakers as `agent` or `customer`. Requires `diarize`. Adds 10% to cost.
- `use_multi_channel`: `true` transcribes up to 5 channels separately as distinct speakers. Each channel is billed for the full duration.
- `multichannel_output_style`: `separate` (default, per channel) or `combined` (interleaved chronologically).

Entity detection and redaction:

- `entity_detection`: `all`, or a list of entity types or categories (`pii`, `phi`, `pci`, `offensive_language`, `other`), returned under `entities` in `response`.
- `entity_redaction`: Entity types or categories to redact from the transcript.
- `entity_redaction_mode`: Replacement style: `redacted`, `entity_type`, or `enumerated_entity_type`.

Webhooks and account:

- `webhook`: `true` delivers the transcript asynchronously to configured ElevenLabs webhooks instead of returning it.
- `webhook_id`: Target webhook ID.
- `webhook_metadata`: JSON object attached to the webhook payload.
- `enable_logging`: `false` disables ElevenLabs request retention (enterprise accounts).
- `token`: Single-use token used instead of an API key.

## Result

Timestamped lines grouped by sentence and pauses of 0.5 s or longer, in seconds from the start of the file. Credits used are printed to stderr.

```text
0.14-2.04: The harbor wakes before the sun does.
5.00-6.24: Boats leave one by one,
6.74-8.12: and the lighthouse goes dark.
```

With diarization enabled, the speaker label follows the timestamp (for example, `0.14-2.04 speaker_0: The harbor wakes.`). Silent files produce no stdout.

API reference: https://elevenlabs.io/docs/api-reference/speech-to-text/convert
