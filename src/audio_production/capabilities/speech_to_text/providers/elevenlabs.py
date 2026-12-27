"""ElevenLabs Speech-to-Text API client."""

from collections.abc import Iterator, Mapping
import json
from pathlib import Path
import secrets
import tempfile
import urllib.error
from urllib.parse import urlencode
import urllib.request

from pydantic import BaseModel, JsonValue, TypeAdapter

from audio_production.capabilities.speech_to_text.providers import elevenlabs_key
from audio_production.core.skill import DISTRIBUTION
from audio_production.schemas import AudioProductionError, SpokenWord, Transcript
from audio_production.shared.audio import ffmpeg

URL = "https://api.elevenlabs.io/v1/speech-to-text"
MODEL = "scribe_v3"
# What it is sent unless the options say otherwise.
DEFAULTS: dict[str, JsonValue] = {"model_id": MODEL, "timestamps_granularity": "word", "tag_audio_events": False}
# The options that go in the address, where the rest go in the form.
IN_ADDRESS = frozenset({"enable_logging", "token"})
# The options that name what to transcribe, in place of a file.
LINKS = frozenset({"source_url", "cloud_storage_url"})
COST_HEADER = "character-cost"
# It answers once the whole recording is transcribed, which takes a small part of its length.
WAIT_SECONDS = 15 * 60
BLOCK_BYTES = 1024 * 1024


class _Word(BaseModel):
    text: str
    type: str  # "word", "audio_event", or "spacing" for what is between two words
    start: float | None = None
    end: float | None = None
    speaker_id: str | None = None


class _Heard(BaseModel):
    text: str
    words: list[_Word]
    language_code: str | None = None
    speaker_names: dict[str, str] | None = None


class _Channels(BaseModel):
    transcripts: list[_Heard]


class _SentToWebhook(BaseModel):
    message: str


_ANSWER: TypeAdapter[_Heard | _Channels | _SentToWebhook] = TypeAdapter(_Heard | _Channels | _SentToWebhook)


class _Detail(BaseModel):
    message: str


class _BadValue(BaseModel):
    loc: list[str | int]
    msg: str


class _Refusal(BaseModel):
    detail: _Detail | list[_BadValue]


def transcribe(path: Path | None, options: Mapping[str, JsonValue]) -> Transcript:
    """Transcribe the file at `path`, or a remote URL specified in `options`."""
    _check(path, options)
    fields = {name: _values(value) for name, value in {**DEFAULTS, **options}.items() if value is not None}
    key = None if "token" in fields else _require_key()
    with tempfile.TemporaryDirectory(prefix="audio-production-speech-") as folder:
        audio = None if path is None else _audio(path, Path(folder), fields)
        answer, cost = _send(fields, audio, key)
    try:
        response = json.loads(answer)
        heard = _ANSWER.validate_python(response)
    except ValueError:
        raise AudioProductionError(
            "ElevenLabs answered in a form this version cannot read. Update audio-production.", "transcription-failed"
        ) from None
    match heard:
        case _Heard():
            channels, message = [heard], None
        case _Channels():
            channels, message = heard.transcripts, None
        case _SentToWebhook():
            channels, message = [], heard.message
    return Transcript(
        text="\n".join(channel.text.strip() for channel in channels),
        words=[word for channel in channels for word in _words(channel)],
        language=channels[0].language_code if channels else None,
        audio_provider="elevenlabs",
        model=fields["model_id"][0],
        credits=float(cost) if cost else None,
        message=message,
        response=response if options else None,
    )


def _check(path: Path | None, options: Mapping[str, JsonValue]) -> None:
    linked = any(options.get(link) is not None for link in LINKS)
    # Without a path, an option this version does not know can be what names the source.
    if linked if path is not None else not options:
        raise AudioProductionError(
            "Pass either the path of a file or the address of one in the option source_url.", "bad-arguments"
        )


def _values(value: JsonValue) -> list[str]:
    """Format an option value for multipart form encoding."""
    if isinstance(value, list) and not any(isinstance(each, dict | list) for each in value):
        return [_text(each) for each in value]
    return [_text(value)]


def _text(value: JsonValue) -> str:
    return value if isinstance(value, str) else json.dumps(value)


def _require_key() -> str:
    key = elevenlabs_key.find()
    if key is None:
        raise AudioProductionError(
            "Speech to text needs an ElevenLabs API key that has access to Speech to Text. Create one at "
            f"{elevenlabs_key.CREATE_URL}, then set it in the {elevenlabs_key.VARIABLE} environment variable, or save it "
            "once in the app's settings or with `save_elevenlabs_api_key`.",
            "no-api-key",
        )
    return key


def _audio(path: Path, folder: Path, fields: dict[str, list[str]]) -> Path:
    """Transcode `path` into `folder` in the format expected by ElevenLabs."""
    # The account can keep the file's name, so it says nothing of the one the audio came from.
    if fields.get("file_format") == ["pcm_s16le_16"]:
        audio = folder / "speech.pcm"
        ffmpeg.write_speech(path, audio)
    else:
        audio = folder / "speech.flac"
        separate = fields.get("use_multi_channel", ["false"])[0].lower() in ("true", "1", "yes", "on")
        ffmpeg.write_speech(path, audio, every_channel=separate)
    return audio


def _send(fields: dict[str, list[str]], audio: Path | None, key: str | None) -> tuple[bytes, str | None]:
    """Send the transcription request and return the response body and credit cost header."""
    before, after, content_type = _form(
        {name: values for name, values in fields.items() if name not in IN_ADDRESS}, audio
    )
    headers = {
        "Content-Type": content_type,
        "Content-Length": str(len(before) + (audio.stat().st_size if audio else 0) + len(after)),
        "User-Agent": DISTRIBUTION,
    }
    address = urlencode({name: values for name, values in fields.items() if name in IN_ADDRESS}, doseq=True)
    request = urllib.request.Request(
        f"{URL}?{address}" if address else URL, data=_blocks(before, audio, after), headers=headers, method="POST"
    )
    if key is not None:
        # Not sent on to where a redirect leads.
        request.add_unredirected_header("xi-api-key", key)
    try:
        with urllib.request.urlopen(request, timeout=WAIT_SECONDS) as response:
            return response.read(), response.headers.get(COST_HEADER)
    except urllib.error.HTTPError as error:
        raise _refused(error, key) from None
    except TimeoutError:
        raise AudioProductionError(
            f"ElevenLabs has not finished within {WAIT_SECONDS // 60} minutes.", "transcription-unfinished"
        ) from None
    except OSError as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        raise AudioProductionError(
            f"ElevenLabs could not be reached: {reason}. Check the connection and try again.", "transfer-failed"
        ) from None


def _form(fields: dict[str, list[str]], audio: Path | None) -> tuple[bytes, bytes, str]:
    """Build the multipart form prefix, suffix, and Content-Type header."""
    boundary = secrets.token_hex(16)
    parts = [f'name="{name}"\r\n\r\n{value}\r\n' for name, values in fields.items() for value in values]
    after = f"--{boundary}--\r\n"
    if audio is not None:
        kind = "audio/flac" if audio.suffix == ".flac" else "application/octet-stream"
        parts.append(f'name="file"; filename="{audio.name}"\r\nContent-Type: {kind}\r\n\r\n')
        after = f"\r\n{after}"
    before = "".join(f"--{boundary}\r\nContent-Disposition: form-data; {part}" for part in parts)
    return before.encode(), after.encode(), f"multipart/form-data; boundary={boundary}"


def _blocks(before: bytes, audio: Path | None, after: bytes) -> Iterator[bytes]:
    """Stream the multipart request body in chunks."""
    yield before
    if audio is not None:
        with audio.open("rb") as file:
            while block := file.read(BLOCK_BYTES):
                yield block
    yield after


def _words(heard: _Heard) -> list[SpokenWord]:
    names = heard.speaker_names or {}
    return [
        SpokenWord(
            text=word.text,
            start_seconds=word.start,
            end_seconds=word.end,
            speaker=names.get(word.speaker_id, word.speaker_id) if word.speaker_id else None,
        )
        for word in heard.words
        if word.type != "spacing" and word.start is not None and word.end is not None
    ]


def _refused(error: urllib.error.HTTPError, key: str | None) -> AudioProductionError:
    try:
        detail = _Refusal.model_validate_json(error.read()).detail
        if isinstance(detail, _Detail):
            why = detail.message
        else:
            why = " ".join(f"{'.'.join(str(part) for part in each.loc[1:])}: {each.msg}." for each in detail)
    except (OSError, ValueError):
        why = f"HTTP {error.code}."
    check = ""
    if key is not None:
        why = why.replace(key, "[key]")
        if error.code == 401:
            check = (
                f" Check that the key in {elevenlabs_key.VARIABLE}, or the saved key when that is not set, is right and "
                "has access to Speech to Text."
            )
    return AudioProductionError(f"ElevenLabs could not transcribe it: {why}{check}", "transcription-failed")
