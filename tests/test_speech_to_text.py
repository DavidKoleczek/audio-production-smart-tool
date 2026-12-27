"""Writes down what is said in a file, with ElevenLabs's API a server on this machine."""

import asyncio
from collections.abc import Iterator
from email import message_from_bytes
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import threading
from typing import Any

from conftest import MemoryKeyring, tone
import imageio_ffmpeg
from pydantic import JsonValue
import pytest
from typer.testing import CliRunner

from audio_production import lib
from audio_production.capabilities.speech_to_text.providers import elevenlabs
from audio_production.cli import app
from audio_production.schemas import AudioProductionError, ElevenLabsKeyStatus, Transcript
from audio_production.shared.audio import ffmpeg

runner = CliRunner()
KEY = "sk_test_environment"
TEXT = "The harbor wakes. (gulls) Boats leave one by one"
TIMES = [(1.0, 1.2), (1.25, 1.6), (1.6, 2.0), (2.0, 2.1), (2.1, 2.4), (2.4, 2.7), (3.5, 3.7), (3.7, 3.8), (3.8, 4.123)]


def heard(text: str, times: list[tuple[float, float]]) -> dict[str, Any]:
    """A transcript as ElevenLabs answers it, with what is between the words among them."""
    words: list[dict[str, Any]] = []
    for each, (start, end) in zip(text.split(), times, strict=True):
        if words:
            words.append({"text": " ", "start": words[-1]["end"], "end": start, "type": "spacing", "logprob": 0})
        kind = "audio_event" if each.startswith("(") else "word"
        words.append({"text": each, "start": start, "end": end, "type": kind, "logprob": -0.1, "speaker_id": None})
    return {"language_code": "eng", "language_probability": 0.98, "text": text, "words": words}


class FakeSpeechToText(ThreadingHTTPServer):
    """ElevenLabs's API for speech to text, and the forms it was sent."""

    def __init__(self) -> None:
        self.status = 200
        self.answer: dict[str, Any] = heard(TEXT, TIMES)
        self.keys: list[str | None] = []
        self.addresses: list[str] = []
        self.forms: list[dict[str, list[str]]] = []
        self.files: list[tuple[str | None, bytes]] = []
        super().__init__(("127.0.0.1", 0), _Handler)


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        api = self.server
        assert isinstance(api, FakeSpeechToText)
        content = self.rfile.read(int(self.headers["Content-Length"]))
        form = message_from_bytes(
            f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode() + content, policy=HTTP
        )
        api.keys.append(self.headers["xi-api-key"])
        api.addresses.append(self.path)
        api.forms.append({})
        for part in form.iter_parts():
            name = str(part.get_param("name", header="content-disposition"))
            if name == "file":
                api.files.append((part.get_filename(), part.get_content()))
            else:
                api.forms[-1].setdefault(name, []).append(part.get_content().strip())
        answer = json.dumps(api.answer).encode()
        self.send_response(api.status)
        self.send_header("character-cost", "3")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeSpeechToText]:
    with FakeSpeechToText() as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr(elevenlabs, "URL", f"http://127.0.0.1:{server.server_port}/v1/speech-to-text")
        monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
        yield server
        server.shutdown()


def video(path: Path, audio_starts: float) -> Path:
    """A video whose second of sound starts after its picture does, with a tag that says where it was taken."""
    sound = tone(path.with_name("sound.wav"))
    picture = ["-f", "lavfi", "-i", f"color=size=64x64:rate=10:duration={audio_starts + 1}"]
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", *picture, "-itsoffset", str(audio_starts)]
    tags = ["-metadata", "comment=By the harbor"]
    subprocess.run([*command, "-i", str(sound), *tags, str(path)], stdin=subprocess.DEVNULL, check=True)
    return path


def test_a_video_s_speech_is_written_down_with_when_each_word_is_said(api: FakeSpeechToText, tmp_path: Path) -> None:
    clip = video(tmp_path / "harbor at home.mkv", audio_starts=2)
    printed = runner.invoke(app, ["speech-to-text", str(clip)])
    as_json = Transcript.model_validate_json(runner.invoke(app, ["speech-to-text", str(clip), "--json"]).stdout)
    api.answer = heard("", [])
    silent = runner.invoke(app, ["speech-to-text", str(clip)])
    name, content = api.files[0]
    uploaded = tmp_path / "uploaded.flac"
    uploaded.write_bytes(content)

    assert printed.exit_code == 0, printed.output
    # A line for each sentence, and for what comes after a pause, with all of the text in them.
    assert printed.stdout.splitlines() == [
        "1.00-2.00: The harbor wakes.",
        "2.00-2.70: (gulls) Boats leave",
        "3.50-4.12: one by one",
    ]
    assert printed.stderr.strip() == "Used 3 credits."
    assert (as_json.text, as_json.language, as_json.model, len(as_json.words)) == (TEXT, "eng", "scribe_v3", 9)
    last = as_json.words[-1]
    assert (last.text, last.start_seconds, last.end_seconds) == ("one", 3.8, 4.123)
    assert (silent.exit_code, silent.stdout) == (0, "")
    assert (api.keys[0], api.addresses[0], as_json.response) == (KEY, "/v1/speech-to-text", None)
    sent = {"model_id": ["scribe_v3"], "timestamps_granularity": ["word"], "tag_audio_events": ["false"]}
    assert api.forms[0] == sent
    # Times in what is uploaded are the video's, and it says nothing of the file.
    assert ffmpeg.duration_seconds(uploaded) == pytest.approx(3, abs=0.05)
    assert (name, b"arbor" in content) == ("speech.flac", False)


async def test_elevenlabs_s_own_options_are_passed_on_and_what_they_add_comes_back(
    api: FakeSpeechToText, tmp_path: Path
) -> None:
    speech, stereo = tone(tmp_path / "speech.wav"), tmp_path / "stereo.wav"
    both = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(speech), "-ac", "2", str(stereo)]
    subprocess.run(both, stdin=subprocess.DEVNULL, check=True)
    subtitles = '[{"format": "srt"}]'

    said = heard("Hello Ana. Hi", [(0, 0.2), (0.2, 0.4), (0.4, 0.6)])
    for word, speaker in zip(said["words"], ["speaker_0"] * 4 + ["speaker_1"], strict=True):
        word["speaker_id"] = speaker
    api.answer = {**said, "speaker_names": {"speaker_1": "Ana"}, "entities": [{"text": "Ana"}]}
    options = [
        "diarize=true",
        "keyterms=Ana",
        "keyterms=Harbor = Lane",
        "model_id=scribe_v2",
        "enable_logging=false",
        "later=1",
    ]
    written = [each for option in [*options, f"additional_formats={subtitles}"] for each in ("--option", option)]
    # The command runs an event loop of its own.
    printed = await asyncio.to_thread(runner.invoke, app, ["speech-to-text", str(speech), *written])
    transcript = await lib.speech_to_text(
        speech,
        options={
            "diarize": True,
            "keyterms": ["Ana", "Harbor = Lane"],
            "model_id": "scribe_v2",
            "enable_logging": False,
            "additional_formats": [{"format": "srt"}],
            "later": 1,
            "seed": None,
        },
    )

    assert printed.stdout.splitlines() == ["0.00-0.40 speaker_0: Hello Ana.", "0.40-0.60 Ana: Hi"], printed.output
    assert (transcript.model, transcript.response) == ("scribe_v2", api.answer)
    assert api.addresses == ["/v1/speech-to-text?enable_logging=false"] * 2
    assert api.forms[0] == api.forms[1]
    assert api.forms[0] == {
        "model_id": ["scribe_v2"],
        "timestamps_granularity": ["word"],
        "tag_audio_events": ["false"],
        "diarize": ["true"],
        "keyterms": ["Ana", "Harbor = Lane"],
        "later": ["1"],
        "additional_formats": [subtitles],
    }

    # Each channel is uploaded, and answered by itself.
    left, right = heard("Hello.", [(0, 0.2)]), heard("Hi.", [(0.1, 0.3)])
    left["words"][0]["speaker_id"], right["words"][0]["speaker_id"] = "speaker_0", "speaker_1"
    api.answer = {"transcripts": [left, right]}
    channels = await lib.speech_to_text(stereo, options={"use_multi_channel": True})
    assert channels.describe().splitlines() == ["0.00-0.20 speaker_0: Hello.", "0.10-0.30 speaker_1: Hi."]
    await lib.speech_to_text(stereo, options={"file_format": "pcm_s16le_16"})
    uploaded = tmp_path / "uploaded.flac"
    uploaded.write_bytes(api.files[-2][1])
    assert b"16000 Hz, stereo" in _probe(uploaded)
    name, samples = api.files[-1]
    assert (name, len(samples) / 2 / 16000) == ("speech.pcm", pytest.approx(1, abs=0.05))

    # A link needs no file, and a token no key. A transcript that goes to a webhook is not taken for silence.
    api.answer = {"message": "Request accepted", "request_id": "r1"}
    sent = await lib.speech_to_text(options={"source_url": "https://example.test/a.mp3", "token": "t", "webhook": True})
    assert (sent.text, sent.describe(), sent.language) == ("", "Request accepted", None)
    assert (api.keys[-1], api.addresses[-1], len(api.files)) == (None, "/v1/speech-to-text?token=t", 4)
    assert api.forms[-1]["source_url"] == ["https://example.test/a.mp3"]


def _probe(audio: Path) -> bytes:
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(audio)]
    return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, check=False).stderr


async def test_what_cannot_be_written_down_says_why(
    api: FakeSpeechToText, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    speech = tone(tmp_path / "speech.wav")
    script = tmp_path / "script.txt"
    script.write_text("The harbor wakes.", encoding="utf-8")

    async def failure(path: Path | None, options: dict[str, JsonValue] | None = None) -> tuple[str | None, str]:
        with pytest.raises(AudioProductionError) as failed:
            await lib.speech_to_text(path, options=options)
        return failed.value.reason, str(failed.value)

    assert (await failure(tmp_path / "missing.wav"))[0] == "no-such-file"
    assert (await failure(script))[0] == "not-audio"
    assert (await failure(None))[0] == "bad-arguments"
    assert (await failure(speech, {"source_url": "https://example.test/a.mp3"}))[0] == "bad-arguments"
    unpaired = runner.invoke(app, ["speech-to-text", str(speech), "--option", "diarize"])
    assert isinstance(unpaired.exception, AudioProductionError)
    assert (unpaired.exception.reason, api.forms) == ("bad-arguments", [])

    api.status, api.answer = 401, {"detail": {"code": "invalid_api_key", "message": f"Invalid API key {KEY}."}}
    refused, why = await failure(speech)
    assert refused == "transcription-failed"
    assert "Invalid API key [key]." in why
    assert "ELEVENLABS_API_KEY" in why
    assert KEY not in why

    bad_value = {"type": "literal_error", "loc": ["body", "numbers_format"], "msg": "Input should be 'digits'"}
    api.status, api.answer = 422, {"detail": [bad_value]}
    assert "numbers_format: Input should be 'digits'." in (await failure(speech, {"numbers_format": "roman"}))[1]

    api.status, api.answer = 200, {"text": TEXT}
    assert (await failure(speech))[0] == "transcription-failed"

    monkeypatch.setattr(elevenlabs, "URL", "http://127.0.0.1:1/")
    assert (await failure(speech))[0] == "transfer-failed"


async def test_a_saved_key_is_used_when_the_environment_has_none_and_is_never_part_of_its_status(
    api: FakeSpeechToText, credential_store: MemoryKeyring, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    speech = tone(tmp_path / "speech.wav")
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    before = lib.elevenlabs_api_key_status()
    with pytest.raises(AudioProductionError) as none:
        await lib.speech_to_text(speech)
    with pytest.raises(AudioProductionError) as spaced:
        lib.save_elevenlabs_api_key("sk_test with a space")
    lib.save_elevenlabs_api_key("  sk_test_saved\n")
    saved = lib.elevenlabs_api_key_status()
    await lib.speech_to_text(speech)
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    both = lib.elevenlabs_api_key_status()
    await lib.speech_to_text(speech)
    lib.clear_elevenlabs_api_key()
    lib.clear_elevenlabs_api_key()

    assert before == ElevenLabsKeyStatus(source=None, saved=False)
    assert (none.value.reason, spaced.value.reason) == ("no-api-key", "bad-key")
    assert saved == ElevenLabsKeyStatus(source="saved", saved=True)
    assert both == ElevenLabsKeyStatus(source="environment", saved=True)
    assert api.keys == ["sk_test_saved", KEY]
    assert credential_store.kept == {}


def test_a_key_is_not_called_saved_on_a_machine_with_no_credential_store() -> None:
    with pytest.raises(AudioProductionError) as failed:
        lib.save_elevenlabs_api_key("sk_test_saved")

    assert failed.value.reason == "no-credential-store"
    assert lib.elevenlabs_api_key_status() == ElevenLabsKeyStatus(source=None, saved=False)
