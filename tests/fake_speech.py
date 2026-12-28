"""ElevenLabs's API for voices and speech, a server on this machine that answers in the shapes the real one does."""

from collections.abc import Generator
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from typing import Any
from urllib.parse import parse_qs, urlsplit

from conftest import tone
import pytest

from audio_production.capabilities.produce_audio.providers import elevenlabs_speech, elevenlabs_voices

KEY = "sk_test_environment"
HARBOR, ADA, ADA_TOO, BORROWED = "HARBOR1", "ADA1", "ADA2", "BORROWED1"
CREDITS_PER_CHARACTER = 0.5


def voice(voice_id: str, name: str, **more: Any) -> dict[str, Any]:
    """A voice as ElevenLabs lists one, less what the tool does not read."""
    return {
        "voice_id": voice_id,
        "name": name,
        "description": f"What {name} is like.",
        "labels": {"gender": "female", "accent": "en-british"},
        "preview_url": f"https://example.test/{voice_id}.mp3",
        "fine_tuning": {"state": {}},
        "sharing": None,
        "is_bookmarked": None,
        **more,
    }


class FakeSpeech(ThreadingHTTPServer):
    """The voices of an account, and the speech asked for."""

    def __init__(self, folder: Path) -> None:
        trained = {"state": {"eleven_v4": "fine_tuned", "eleven_flash_v2": "failed"}}
        self.voices: dict[str, list[dict[str, Any]]] = {
            "non-community": [voice(HARBOR, "Harbor Master")],
            "community": [
                voice(BORROWED, "Borrowed Once", is_bookmarked=False),
                voice(
                    ADA,
                    "Ada - Warm and Clear",
                    is_bookmarked=True,
                    fine_tuning=trained,
                    sharing={"rate": 2.5, "disable_at_unix": 1830000000},
                ),
            ],
        }
        self.keys: set[str | None] = set()
        # What was asked for: the voice, the format, and the body.
        self.asked: list[tuple[str, str, dict[str, Any]]] = []
        # What the next requests for speech are refused with, and how many bytes the one after them is short of.
        self.refusals: list[tuple[int, dict[str, Any] | list[dict[str, Any]]]] = []
        self.short = 0
        self.audio = {each: tone(folder / f"speech.{each}").read_bytes() for each in ("mp3", "wav", "opus")}
        super().__init__(("127.0.0.1", 0), _Handler)
        preview = f"http://127.0.0.1:{self.server_port}/preview"
        for group in self.voices.values():
            for each in group:
                each["preview_url"] = f"{preview}/{each['voice_id']}.mp3"

    def said(self) -> list[str]:
        """The texts spoken since this was last asked."""
        said = [body["text"] for _, _, body in self.asked]
        self.asked.clear()
        return said


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        api = self.server
        assert isinstance(api, FakeSpeech)
        address = urlsplit(self.path)
        if address.path.startswith("/preview/"):
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(api.audio["mp3"])))
            self.end_headers()
            self.wfile.write(api.audio["mp3"])
            return
        api.keys.add(self.headers["xi-api-key"])
        asked = parse_qs(address.query)
        voices = api.voices[asked["voice_type"][0]]
        # A page for each voice.
        at = int(asked.get("next_page_token", ["0"])[0])
        more = at + 1 < len(voices)
        page = {"voices": voices[at : at + 1], "has_more": more, "next_page_token": str(at + 1) if more else None}
        self._answer(200, json.dumps(page).encode())

    def do_POST(self) -> None:
        api = self.server
        assert isinstance(api, FakeSpeech)
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        address = urlsplit(self.path)
        [output_format] = parse_qs(address.query)["output_format"]
        api.asked.append((address.path.rpartition("/")[2], output_format, body))
        if api.refusals:
            status, detail = api.refusals.pop(0)
            self._answer(status, json.dumps({"detail": detail}).encode())
            return
        self._answer(200, api.audio[output_format.partition("_")[0]], len(body["text"]), api.short)

    def _answer(self, status: int, content: bytes, characters: int = 0, short: int = 0) -> None:
        self.send_response(status)
        self.send_header("character-cost", str(characters * CREDITS_PER_CHARACTER))
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content[: len(content) - short])

    def log_message(self, format: str, *args: Any) -> None:
        pass


@contextlib.contextmanager
def fake_speech(monkeypatch: pytest.MonkeyPatch, folder: Path) -> Generator[FakeSpeech]:
    """ElevenLabs's API faked while the block runs, with a key for it."""
    with FakeSpeech(folder) as api:
        threading.Thread(target=api.serve_forever, daemon=True).start()
        address = f"http://127.0.0.1:{api.server_port}"
        monkeypatch.setattr(elevenlabs_voices, "URL", f"{address}/v2/voices")
        monkeypatch.setattr(elevenlabs_speech, "URL", f"{address}/v1/text-to-speech")
        monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
        yield api
        api.shutdown()
