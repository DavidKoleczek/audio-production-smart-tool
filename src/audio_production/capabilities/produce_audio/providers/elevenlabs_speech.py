"""Make speech in ElevenLabs from a finished text, and save it. No model of the tool's runs: each take is one request to
ElevenLabs's API, which answers with the audio."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime
from http.client import HTTPException
import json
from pathlib import Path, PurePosixPath
import secrets
import shutil
import tempfile
from typing import Any, NamedTuple
import urllib.error
from urllib.parse import quote, urlencode
import urllib.request
import uuid

from pydantic import Field

from audio_production.capabilities.produce_audio.providers import elevenlabs_voices, generation
from audio_production.capabilities.produce_audio.storage import calls, records, transcripts
from audio_production.capabilities.produce_audio.storage.files import Located, located, speech_suffix
from audio_production.core.skill import DISTRIBUTION
from audio_production.schemas import (
    AUDIO_SUFFIXES,
    SPEECH_FORMATS,
    SPEECH_MODEL,
    AudioCall,
    AudioCreated,
    AudioProductionError,
    AudioRecord,
    AudioTake,
    RunRecord,
    Speech,
    SpeechBackground,
    SpeechFilter,
    SpeechFormat,
    SpeechParameters,
    SpeechRoom,
    Voice,
)
from audio_production.shared.audio.store import make_data_directory
from audio_production.shared.elevenlabs_api import refusal, require_key
from audio_production.shared.files import held
from audio_production.shared.runs import store
from audio_production.shared.runs.requests import invalid, validated

URL = "https://api.elevenlabs.io/v1/text-to-speech"
# What the API key needs access to, as ElevenLabs names it.
ACCESS = "Text to Speech"
COST_HEADER = "character-cost"
MAX_TEXT_CHARACTERS = 100_000
# It answers once the speech is made, which takes a small part of its length.
WAIT_SECONDS = 15 * 60
# ElevenLabs's own names for refusing a request because too many are going, before it makes anything of it.
BUSY = frozenset({"concurrent_limit_exceeded", "rate_limit_exceeded", "system_busy"})
# How long to wait before each further try of a request refused that way.
BUSY_WAITS = (2, 4, 8, 16, 30)
MAX_SEED = 2**32
# ElevenLabs's own defaults, sent with every request, since a voice can have others kept with it there.
DEFAULTS: dict[str, float] = {"stability": 0.5, "similarity": 0.75, "echo": 1, "distance": 0, "position": 0}
NOTHING = "none"


class CreateSpeechRequest(SpeechParameters):
    """Everything `create_elevenlabs_speech` was asked."""

    name: str
    text: str | None = None
    voice: str | None = None
    takes: int | None = Field(default=None, ge=1, le=4)
    replace: bool = False
    defaults: bool = False


class Asked(NamedTuple):
    """What a request comes to, with what it left out filled in."""

    name: str  # the path to save at, less the extension
    label: str  # what the speech goes by
    text: str
    speech: Speech
    takes: int
    seed: int | None  # the seed of the speech it changes, when only what is put on the voice changes
    files: list[str]  # what the speech was saved as before


async def create_elevenlabs_speech(
    name: str,
    drafted: generation.Drafted,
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
    replace: bool = False,
    defaults: bool = False,
    workspace: Path | None = None,
    begun: generation.Begun | None = None,
    draft: bool = False,
) -> AudioCreated:
    """Have the text spoken, and save its takes into the workspace's audio as `name`."""
    place = located(workspace)
    run = generation.parent_run(place.folder)
    request = validated(
        CreateSpeechRequest,
        name=name,
        text=(text or "").strip() or None,
        voice=voice,
        stability=stability,
        similarity=similarity,
        clone_strength=clone_strength,
        language=language,
        output_format=output_format,
        filter=filter,
        room=room,
        echo=echo,
        background=background,
        distance=distance,
        position=position,
        takes=takes,
        replace=replace,
        defaults=defaults,
    )
    asked = await resolved(place, request, run)
    call = AudioCall(
        id=uuid.uuid4().hex,
        kind="speech",
        run_id=run.id if run is not None else None,
        time=datetime.now(UTC),
        label=asked.label,
        prompt=asked.text,
        model=SPEECH_MODEL,
        speech=asked.speech,
        status="draft",
    )
    if generation.fills_in(run, draft):
        return generation.filled_in(call, asked.takes, asked.files, drafted)
    key = require_key("Speech", ACCESS)
    # Each take is delivered its own way, so only one of them can be close to the speech that is changed.
    seeds = [asked.seed if asked.seed is not None else _seed(), *(_seed() for _ in range(asked.takes - 1))]
    call.takes = [AudioTake(generation_id=uuid.uuid4().hex, status="running", seed=seed) for seed in seeds]
    call.status = "running"
    make_data_directory(place.data)
    call = calls.begun(place.folder, call, request.model_dump(mode="json"), name)
    try:
        if begun is not None:
            begun(asked.label, asked.text, asked.takes, asked.files)
        return await _made(place, asked, request.replace, call, key)
    finally:
        # A request is never sent again on its own, so nothing is left to go on with.
        calls.settled(place.folder, call.id)


async def resolved(place: Located, request: CreateSpeechRequest, run: RunRecord | None) -> Asked:
    """What the request comes to: what it says, then what the person picked for the run, then what the speech of its name
    has now, then the defaults."""
    if request.replace and request.takes is not None and request.takes > 1:
        raise invalid("replace (--replace) saves over one file, so it goes with 1 take.")
    picked: dict[str, Any] = run.request if run is not None else {}
    stem, suffix = _named(request.name)
    label, before, files = _before(place, stem)
    text = _text(request, before, None if run is None else transcripts.of_run(store.run_folder(place.folder, run.id)))
    _require_length(text)
    has = before.speech if before is not None else None
    speech = await _speech(request, picked, has, suffix)
    return Asked(
        name=generation.label_of(stem, place, speech_suffix(speech.output_format)),
        label=label,
        text=text,
        speech=speech,
        takes=request.takes or (None if request.replace else picked.get("takes")) or 1,
        seed=before.seed if before is not None and _same_delivery(before, text, speech) else None,
        files=files,
    )


def _named(name: str) -> tuple[str, str | None]:
    """The path the name is, less an extension of audio, and that extension when it has one."""
    path = name.strip().replace("\\", "/")
    suffix = PurePosixPath(path).suffix.lower()
    if suffix not in AUDIO_SUFFIXES:
        return path, None
    offered = dict.fromkeys(speech_suffix(each) for each in SPEECH_FORMATS)
    if suffix not in offered:
        raise invalid(f"Speech is saved as {', '.join(offered)}, and {name!r} ends in {suffix}.")
    return path[: -len(suffix)], suffix


def _before(place: Located, stem: str) -> tuple[str, AudioRecord | None, list[str]]:
    """What the speech `stem` names goes by, the record of the take of it to start from, and its files: the take named,
    or the last one made."""
    label, _, files = generation.previous(place, stem, lambda call: call.kind == "speech")
    named = [f"{stem}{speech_suffix(each)}" for each in SPEECH_FORMATS]
    own = [file for file in files if file.casefold() in {each.casefold() for each in named}]
    # The records are kept with the project, so they know of speech made in another clone of it too.
    for file in [*(own if label.casefold() != stem.casefold() else []), *files, *named]:
        record = records.record_named(place.folder, file)
        if record is not None and record.speech is not None:
            return label, record, files
    return label, None, files


def _text(request: CreateSpeechRequest, before: AudioRecord | None, transcript: str | None) -> str:
    kept = before.prompt if before is not None else None
    if transcript is not None:
        if request.text is None:
            return kept if kept and transcripts.has(transcript, kept) else transcript
        if not transcripts.has(transcript, request.text):
            raise AudioProductionError(
                "The text is not in the transcript the user gave, so nothing was made. Pass a passage of the "
                "transcript word for word, with nothing added but [tags] for the delivery, or leave out text (--text) to "
                "have all of it spoken.",
                "not-in-transcript",
            )
    text = request.text or kept
    if not text:
        raise invalid(
            f"There is no speech named {request.name} yet, so it needs a text. Pass text (--text, or --text-file), or "
            "the name of speech that was made."
        )
    return text


def _require_length(text: str) -> None:
    if len(text) > MAX_TEXT_CHARACTERS:
        raise invalid(
            f"The text has {len(text):,} characters, and ElevenLabs takes at most {MAX_TEXT_CHARACTERS:,} at once. Make "
            "it in several files, a passage in each."
        )


async def _speech(
    request: CreateSpeechRequest, picked: dict[str, Any], has: Speech | None, suffix: str | None
) -> Speech:
    def values(field: str) -> Iterator[Any]:
        kept = None if request.defaults or has is None else getattr(has, field)
        return (value for value in (getattr(request, field), picked.get(field), kept) if value is not None)

    fields: dict[str, Any] = {
        field: next(values(field), DEFAULTS.get(field)) for field in SpeechParameters.model_fields
    }
    fields["output_format"] = _format(request, [*values("output_format"), *SPEECH_FORMATS], suffix)
    if request.echo is not None and fields["room"] in (None, NOTHING):
        raise invalid("echo (--echo) is how much of a room is heard, so it needs a room (--room).")
    # Checked again, since speech made with an earlier version can have what this one no longer offers.
    parameters = validated(SpeechParameters, **fields)
    voice_id, name, voice = await _voice(request, picked, has)
    clone_strength = parameters.clone_strength
    if clone_strength is not None:
        voice = voice or await asyncio.to_thread(elevenlabs_voices.named, voice_id)
        if not voice.takes_clone_strength:
            if request.clone_strength is not None:
                raise invalid(
                    f"{voice.name} takes no clone strength, which is for a professional voice clone trained for Eleven "
                    "v4. Leave out clone_strength (--clone-strength)."
                )
            clone_strength = None
    chosen = {field: None if value == NOTHING else value for field, value in parameters.model_dump().items()}
    if chosen["room"] is None:
        chosen["echo"] = None
    return Speech.model_validate({**chosen, "clone_strength": clone_strength, "voice_id": voice_id, "voice": name})


def _format(request: CreateSpeechRequest, wanted: list[str], suffix: str | None) -> str:
    """The first of the formats `wanted`, or the first that the extension the name has goes with."""
    if suffix is None:
        return wanted[0]
    if request.output_format is not None and speech_suffix(request.output_format) != suffix:
        raise invalid(
            f"The name {request.name!r} ends in {suffix}, and the format is {request.output_format}. Leave out one of "
            "them."
        )
    return next(each for each in wanted if speech_suffix(each) == suffix)


async def _voice(
    request: CreateSpeechRequest, picked: dict[str, Any], has: Speech | None
) -> tuple[str, str, Voice | None]:
    """The ID and the name of the voice, and all of it when it had to be looked up."""
    if request.voice is not None:
        voice = await asyncio.to_thread(elevenlabs_voices.named, request.voice)
        return voice.id, voice.name, voice
    if picked.get("voice_id"):
        return picked["voice_id"], picked["voice"], None
    if has is not None:
        return has.voice_id, has.voice, None
    raise invalid("New speech needs a voice. Pass voice (--voice), one that list_voices (list-voices) has.")


def _same_delivery(before: AudioRecord, text: str, speech: Speech) -> bool:
    """Whether what is said, and how, is as it was, and only what is put on the voice or the format changes. Speech that
    changes in nothing is asked for again to hear it delivered another way."""
    if before.speech is None or before.speech == speech or before.prompt != text:
        return False
    delivery = {"voice_id", "stability", "similarity", "clone_strength", "language"}
    return before.speech.model_dump(include=delivery) == speech.model_dump(include=delivery)


def _seed() -> int:
    return secrets.randbelow(MAX_SEED)


async def _made(place: Located, asked: Asked, replace: bool, call: AudioCall, key: str) -> AudioCreated:
    """Make the call's takes at once, and save each as it comes."""
    # A request that was let go of can still be writing there.
    with tempfile.TemporaryDirectory(prefix="speech-", dir=place.folder, ignore_cleanup_errors=True) as folder:
        making = (_take(place, asked, replace, call, take, Path(folder), key) for take in call.takes)
        results = await asyncio.gather(*making, return_exceptions=True)
    saved: list[AudioRecord] = []
    problems: list[AudioProductionError] = []
    for result in results:
        if isinstance(result, AudioRecord):
            saved.append(result)
        elif isinstance(result, AudioProductionError):
            problems.append(result)
        else:
            raise result
    if problems:
        call = calls.refused(place.folder, call.id, str(problems[0]))
        if not saved:
            raise problems[0]
    return AudioCreated(call=calls.load_call(place.folder, call.id), saved=saved, credits=None)


async def _take(
    place: Located, asked: Asked, replace: bool, call: AudioCall, take: AudioTake, folder: Path, key: str
) -> AudioRecord:
    suffix = speech_suffix(asked.speech.output_format)
    audio = folder / f"{take.generation_id}{suffix}"
    try:
        take.credits = await _spoken(asked, take.seed, audio, key)
        calls.update_take(place.folder, call.id, take)
        async with held(place.folder / generation.SAVING, generation.SAVING_SECONDS):
            file = generation.file_name(place, asked.name, replace, call, suffix)
            record = await asyncio.to_thread(generation.save, place, audio, file, suffix, replace, take.generation_id)
        take.status, take.duration_seconds = "completed", record.duration_seconds
        return record
    except AudioProductionError as error:
        take.status = "unknown" if error.reason == "generation-unknown" else "failed"
        raise
    except asyncio.CancelledError:
        take.status = "unknown"
        raise
    except OSError as error:
        take.status = "failed"
        raise AudioProductionError(f"The speech could not be saved: {error}.", "save-failed") from None
    finally:
        calls.update_take(place.folder, call.id, take)


async def _spoken(asked: Asked, seed: int | None, audio: Path, key: str) -> float | None:
    """Have ElevenLabs speak one take into the file `audio`, waiting for its turn while too many requests are going, and
    return the credits it cost."""
    for wait in BUSY_WAITS:
        try:
            return await asyncio.to_thread(_speak, asked, seed, audio, key)
        except AudioProductionError as error:
            if error.reason != "provider-busy":
                raise
        await asyncio.sleep(wait)
    return await asyncio.to_thread(_speak, asked, seed, audio, key)


def _speak(asked: Asked, seed: int | None, audio: Path, key: str) -> float | None:
    speech = asked.speech
    request = urllib.request.Request(
        f"{URL}/{quote(speech.voice_id, safe='')}?{urlencode({'output_format': speech.output_format})}",
        data=json.dumps(_body(asked.text, speech, seed)).encode(),
        headers={"Content-Type": "application/json", "User-Agent": DISTRIBUTION},
        method="POST",
    )
    # Not sent on to where a redirect leads.
    request.add_unredirected_header("xi-api-key", key)
    try:
        with urllib.request.urlopen(request, timeout=WAIT_SECONDS) as response, audio.open("wb") as file:
            shutil.copyfileobj(response, file)
            left, cost = response.length, response.headers.get(COST_HEADER)
    except urllib.error.HTTPError as error:
        refused = refusal(error, key, ACCESS)
        if error.code >= 500:
            raise _unknown(refused.why) from None
        reason = "provider-busy" if refused.code in BUSY else "generation-failed"
        raise AudioProductionError(f"ElevenLabs did not make the speech: {refused.why}", reason) from None
    except urllib.error.URLError as error:
        # Raised only until the request is sent, and ElevenLabs makes nothing of part of one.
        raise AudioProductionError(
            f"ElevenLabs could not be reached: {error.reason}. Check the connection and try again.", "transfer-failed"
        ) from None
    except (OSError, HTTPException) as error:
        raise _unknown(str(error) or type(error).__name__) from None
    if left:
        raise _unknown(f"the connection closed with {left} bytes to go")
    return float(cost) if cost else None


def _unknown(why: str) -> AudioProductionError:
    return AudioProductionError(
        f"The speech did not all come from ElevenLabs: {why}. It may have been charged, so it was not asked for again. The "
        "History page in ElevenLabs shows whether it was made. Making it again is charged again.",
        "generation-unknown",
    )


def _body(text: str, speech: Speech, seed: int | None) -> dict[str, Any]:
    settings = {"stability": speech.stability, "similarity_boost": speech.similarity}
    if speech.clone_strength is not None:
        settings["clone_strength"] = speech.clone_strength
    body: dict[str, Any] = {"text": text, "model_id": SPEECH_MODEL, "seed": seed, "voice_settings": settings}
    if speech.language is not None:
        body["language_code"] = speech.language
    effects: dict[str, str | float | None] = {
        "filter_preset_id": speech.filter,
        "environment_id": speech.room,
        "send_level": speech.echo,
        "background_noise_id": speech.background,
        "distance": speech.distance or None,
        "pan": speech.position or None,
    }
    if used := {name: value for name, value in effects.items() if value is not None}:
        body["audio_effects"] = used
    return body
