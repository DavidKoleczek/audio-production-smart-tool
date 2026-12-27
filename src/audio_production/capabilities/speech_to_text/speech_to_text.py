"""Transcribe an audio or video file using a speech-to-text provider."""

import asyncio
from collections.abc import Mapping
from pathlib import Path

from pydantic import JsonValue

from audio_production.capabilities.speech_to_text.providers import elevenlabs
from audio_production.schemas import AUDIO_FOLDER, AudioProductionError, SpeechToTextProvider, Transcript


async def speech_to_text(
    path: Path | None, audio_provider: SpeechToTextProvider, options: Mapping[str, JsonValue] | None
) -> Transcript:
    if path is not None and not path.is_file():
        raise AudioProductionError(
            f"{path} is not a file. Pass the path of an audio or a video file. A workspace's audio is in its "
            f"{AUDIO_FOLDER}.",
            "no-such-file",
        )
    match audio_provider:
        case "elevenlabs":
            return await asyncio.to_thread(elevenlabs.transcribe, path, options or {})
