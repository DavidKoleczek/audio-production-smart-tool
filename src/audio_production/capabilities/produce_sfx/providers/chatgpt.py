"""Generate WAV takes with the Sound plugin through Codex, without an agent turn."""

import asyncio
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
import time
import uuid

from pydantic import BaseModel, Field

from audio_production.capabilities.produce_sfx.providers import generation
from audio_production.capabilities.produce_sfx.storage import calls, records
from audio_production.capabilities.produce_sfx.storage.files import Located, audio_name, located, sound_name, takes_of
from audio_production.schemas import AudioProductionError, SfxCall, SfxCreated, SfxParameters, SfxRecord, SfxTake
from audio_production.shared import sound
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.store import found, make_data_directory
from audio_production.shared.files import held
from audio_production.shared.files import replace as replace_file
from audio_production.shared.runs.requests import invalid, validated

SUFFIX = ".wav"
DEFAULT_SECONDS = 5
# How long a command an agent runs waits for its takes, which is less than an agent's shell waits for the command.
AGENT_WAIT_SECONDS = 90
LOOP = "\nMake a seamless loop with the same texture and level at the beginning and end."


class CreateChatGPTRequest(BaseModel):
    name: str
    prompt: str
    duration_seconds: float = Field(ge=0.1, le=180, multiple_of=0.1)
    loop: bool | None
    takes: int = Field(ge=1, le=4)
    replace: bool


def _previous(place: Located, name: str) -> tuple[str, SfxCall | None, list[str]]:
    """Find a sound by its label or one of its saved takes, including after a rename."""
    there = {file.casefold() for file in found(place.root, place.data).names}
    matching: list[SfxCall] = []
    files: list[str] = []
    for call in reversed(calls.load(place.folder).calls):
        if call.audio_provider != "chatgpt" or not call.label:
            continue
        saved = [file for take in call.takes for file in take.files if file.casefold() in there]
        if not saved:
            continue
        label = sound_name(call.label, saved, SUFFIX)
        if not matching and any(file.casefold() == (name + SUFFIX).casefold() for file in saved):
            if takes_of(label, SUFFIX).fullmatch(name + SUFFIX):
                name = label
            else:
                return name, call, [name + SUFFIX]
        if label.casefold() == name.casefold():
            matching.append(call)
            files.extend(saved)
    return name, matching[0] if matching else None, files


async def create_chatgpt_sfx(
    name: str,
    prompt: str | None = None,
    duration_seconds: float | None = None,
    loop: bool | None = None,
    takes: int | None = None,
    replace: bool = False,
    defaults: bool = False,
    workspace: Path | None = None,
    tab_started: generation.Begun | None = None,
) -> SfxCreated:
    """Make a sound or retake it, inheriting the last settings unless the request or its run supplies them, or
    `defaults` leaves them out."""
    place = located(workspace)
    named, name = name, generation.label_of(name, place, SUFFIX)
    run = generation.parent_run(place.folder)
    picked = run.request if run else {}
    label, previous, files = _previous(place, name)
    record = records.record_named(place.folder, name + SUFFIX)
    prior = previous or (record if record and record.audio_provider == "chatgpt" else None)
    parameters = prior.parameters if prior and not defaults else SfxParameters()
    if duration_seconds is None:
        duration_seconds = picked.get("duration_seconds") or parameters.duration_seconds or DEFAULT_SECONDS
    if loop is None:
        loop = picked.get("loop")
    prompt = (prompt or "").strip() or (prior.prompt if prior else None)
    if not prompt:
        raise invalid("A new sound needs a prompt. Pass prompt (--prompt) or name a previous ChatGPT sound.")
    request = validated(
        CreateChatGPTRequest,
        name=name,
        prompt=prompt,
        duration_seconds=duration_seconds,
        loop=parameters.loop if loop is None else loop,
        takes=takes if takes is not None else (1 if replace else picked.get("takes") or 1),
        replace=replace,
    )
    if replace and request.takes != 1:
        raise invalid("replace (--replace) saves over one file, so it goes with 1 take.")
    asked = request.model_dump(mode="json")
    call = generation.unfinished(place.folder, asked, run, "chatgpt", sound.WAIT_SECONDS * request.takes)
    if call is None:
        call = SfxCall(
            id=uuid.uuid4().hex,
            audio_provider="chatgpt",
            run_id=run.id if run else None,
            time=datetime.now(UTC),
            label=label,
            prompt=request.prompt,
            status="running",
            parameters=SfxParameters(duration_seconds=request.duration_seconds, loop=request.loop),
        )
    make_data_directory(place.data)
    folder = place.folder / "sound"
    folder.mkdir(parents=True, exist_ok=True)
    call = calls.begun(place.folder, call, asked, named)
    until = None if run is None else time.monotonic() + AGENT_WAIT_SECONDS
    return await _make(place, request, call, files, tab_started, until)


async def _make(
    place: Located,
    request: CreateChatGPTRequest,
    call: SfxCall,
    files: list[str],
    tab_started: generation.Begun | None,
    until: float | None,
) -> SfxCreated:
    """Make the takes the call does not have yet, one after another, waiting for them no later than `until` when it is
    given. The same request then goes on with those left."""
    tasks = calls.load(place.folder).unsaved[call.id].tasks
    saved: list[SfxRecord] = []
    active: SfxTake | None = None
    try:
        if tab_started:
            tab_started(call.label or request.name, request.prompt, request.takes, files)
        async with sound.connection() as generate:
            for index in range(request.takes):
                # One that was saved and then deleted is not brought back.
                if index < len(call.takes) and (call.takes[index].files or call.takes[index].status == "completed"):
                    continue
                if until is not None and saved and time.monotonic() > until:
                    raise AudioProductionError(
                        f"{index} of {request.takes} takes are made. Make the same request again to go on with the rest.",
                        "generation-unfinished",
                    )
                if index < len(call.takes):
                    active = call.takes[index]
                else:
                    active = SfxTake(generation_id=uuid.uuid4().hex, status="running")
                active.status = "running"
                call = calls.update_take(place.folder, call.id, active)
                key = uuid.UUID(hex=active.generation_id).hex
                wav = place.folder / "sound" / f"{key}.wav"
                await sound.generate(
                    generate,
                    request.prompt + (LOOP if request.loop else ""),
                    request.duration_seconds,
                    wav,
                    tasks.get(key),
                    partial(calls.submitted, place.folder, call.id, key),
                    sound.WAIT_SECONDS if until is None else until - time.monotonic(),
                )
                async with held(place.folder / generation.SAVING, generation.SAVING_SECONDS):
                    file = generation.file_name(place, request.name, request.replace, call, SUFFIX)
                    record = await asyncio.to_thread(_save, place, wav, file, request.replace, key)
                saved.append(record)
                active.duration_seconds = record.duration_seconds
                active.status = "completed"
                call = calls.update_take(place.folder, call.id, active)
                active = None
    except (AudioProductionError, asyncio.CancelledError, OSError) as error:
        why = str(error) or "Stopped waiting for Sound."
        if active is None:
            call = calls.refused(place.folder, call.id, why)
        else:
            failed = isinstance(error, AudioProductionError) and error.reason in (
                "generation-blocked",
                "generation-failed",
                "not-audio",
            )
            active.status = "failed" if failed else "unknown"
            call = calls.update_take(place.folder, call.id, active, why)
            if failed:
                calls.settled(place.folder, call.id)
            elif (
                isinstance(error, AudioProductionError)
                and error.reason == "generation-unknown"
                and active.generation_id in tasks
            ):
                calls.forgotten(place.folder, call.id, active.generation_id)
        if not saved or isinstance(error, asyncio.CancelledError):
            if isinstance(error, OSError):
                raise AudioProductionError(f"Could not save the sound: {why}", "save-failed") from error
            raise
        return SfxCreated(call=call, saved=saved, credits=None)
    finally:
        calls.left(place.folder, call.id)
    return SfxCreated(call=calls.settled(place.folder, call.id), saved=saved, credits=None)


def _save(place: Located, wav: Path, file: str, replace: bool, generation: str) -> SfxRecord:
    named = audio_name(file, SUFFIX, place.root, place.data, replace)
    with wav.open("rb") as stream:
        header = stream.read(12)
    if header[:4] != b"RIFF" or header[8:] != b"WAVE":
        raise AudioProductionError("Sound did not return WAV audio.", "not-audio")
    try:
        duration = ffmpeg.duration_seconds(wav)
    except AudioProductionError:
        raise AudioProductionError("Could not decode the WAV returned by Sound.", "not-audio") from None
    if duration <= 0:
        raise AudioProductionError("Sound returned an empty WAV.", "not-audio")
    target = place.root / named
    target.parent.mkdir(parents=True, exist_ok=True)
    replace_file(wav, target)
    made = calls.saved(place.folder, generation, named, calls.content_of(target))
    record = records.record_of(named, duration, made, None, generation)
    records.keep_record(place.folder, record)
    return record
