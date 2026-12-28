"""The user's voices in ElevenLabs: those they made, and those they saved from its library. Read from ElevenLabs each
time, so one made or saved there is among them at once."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import urllib.error
from urllib.parse import urlencode
import urllib.request

from pydantic import BaseModel, Field

from audio_production.core.skill import DISTRIBUTION
from audio_production.schemas import SPEECH_MODEL, AudioProductionError, Voice, Voices
from audio_production.shared.elevenlabs_api import refusal, require_key

URL = "https://api.elevenlabs.io/v2/voices"
# What the API key needs access to, as ElevenLabs names it.
ACCESS = "Voices"
# ElevenLabs's own names for the voices of the account, and for its copies of the library's.
MADE, LIBRARY = "non-community", "community"
PAGE_SIZE = 100
WAIT_SECONDS = 20
TRAINED = "fine_tuned"
# What a voice of the library is called starts with its name, then says what it is like.
SHORT_NAME_ENDS = " - "


class _Training(BaseModel):
    state: dict[str, str | None] | None = None


class _Sharing(BaseModel):
    rate: float | None = None
    disable_at_unix: int | None = None


class _Voice(BaseModel):
    voice_id: str
    name: str
    description: str | None = None
    labels: dict[str, str] | None = None
    preview_url: str | None = None
    fine_tuning: _Training | None = None
    sharing: _Sharing | None = None
    # A voice of the library that speech was only made with has a copy in the account too, which is not bookmarked.
    is_bookmarked: bool | None = None


class _Page(BaseModel):
    voices: list[_Voice] = Field(default_factory=list)
    has_more: bool = False
    next_page_token: str | None = None


def list_voices() -> Voices:
    key = require_key("Listing voices", ACCESS)
    with ThreadPoolExecutor(2) as pool:
        made, library = pool.map(lambda kind: _read(kind, key), (MADE, LIBRARY))
    saved = [voice for voice in library if voice.is_bookmarked]
    return Voices(voices=[*(_voice(each, True) for each in made), *(_voice(each, False) for each in saved)])


def named(voice: str) -> Voice:
    """The user's voice that `voice` names, by its ID, its name, or what its name starts with before a dash."""
    voices = list_voices().voices
    wanted = voice.strip().casefold()
    ways: tuple[Callable[[Voice], bool], ...] = (
        lambda each: each.id == voice.strip(),
        lambda each: each.name.strip().casefold() == wanted,
        lambda each: each.name.partition(SHORT_NAME_ENDS)[0].strip().casefold() == wanted,
    )
    for is_named in ways:
        found = [each for each in voices if is_named(each)]
        if len(found) == 1:
            return found[0]
        if found:
            raise AudioProductionError(
                f"{len(found)} of the voices are named {voice!r}. Pass the ID of one: {_listed(found)}.",
                "ambiguous-voice",
            )
    raise AudioProductionError(
        f"There is no voice {voice!r} among the user's in ElevenLabs. Theirs: {_listed(voices) or 'none'}. One they make "
        "there, or save from its library, can be used at once.",
        "no-such-voice",
    )


def _listed(voices: list[Voice]) -> str:
    return "; ".join(f"{voice.name} ({voice.id})" for voice in voices)


def _voice(voice: _Voice, made: bool) -> Voice:
    training = voice.fine_tuning.state if voice.fine_tuning is not None else None
    # The rate and the end of a voice the user shares are for those who use it from the library.
    sharing = voice.sharing if voice.sharing is not None and not made else _Sharing()
    return Voice(
        id=voice.voice_id,
        name=voice.name,
        description=voice.description,
        labels=voice.labels or {},
        made=made,
        takes_clone_strength=(training or {}).get(SPEECH_MODEL) == TRAINED,
        price=sharing.rate or 1,
        withdrawn=datetime.fromtimestamp(sharing.disable_at_unix, UTC) if sharing.disable_at_unix else None,
        preview_url=voice.preview_url,
    )


def _read(kind: str, key: str) -> list[_Voice]:
    voices: list[_Voice] = []
    token: str | None = None
    while True:
        asked = {"voice_type": kind, "page_size": PAGE_SIZE, "include_total_count": "false"}
        page = _page(asked | ({"next_page_token": token} if token else {}), key)
        voices += page.voices
        token = page.next_page_token
        if not page.has_more or token is None:
            return voices


def _page(asked: dict[str, str | int], key: str) -> _Page:
    request = urllib.request.Request(f"{URL}?{urlencode(asked)}", headers={"User-Agent": DISTRIBUTION})
    # Not sent on to where a redirect leads.
    request.add_unredirected_header("xi-api-key", key)
    try:
        with urllib.request.urlopen(request, timeout=WAIT_SECONDS) as response:
            return _Page.model_validate_json(response.read())
    except urllib.error.HTTPError as error:
        raise AudioProductionError(
            f"ElevenLabs did not list the voices: {refusal(error, key, ACCESS).why}", "listing-failed"
        ) from None
    except OSError as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        raise AudioProductionError(
            f"ElevenLabs could not be reached: {reason}. Check the connection and try again.", "transfer-failed"
        ) from None
    except ValueError:
        raise AudioProductionError(
            "ElevenLabs listed the voices in a form this version cannot read. Update audio-production.",
            "listing-failed",
        ) from None
