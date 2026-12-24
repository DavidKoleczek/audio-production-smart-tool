"""The Sound connector in Codex. Signed download links stay in memory for the duration of the call."""

import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, suppress
from http.client import HTTPException
from pathlib import Path
import re
import tempfile
import time
from typing import Any
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from audio_production.intelligence.interface import McpCall, chatgpt_connection
from audio_production.schemas import AudioProductionError
from audio_production.shared.files import replace

CONNECTOR = "connector_openai_audiogen"
TOOLS = frozenset(
    {
        "sound.generate_audio",
        "sound.extend_audio",
        "sound.get_audio_result",
        "sound.list_generations",
        "sound.create_voice",
        "sound.get_voice",
        "sound.list_voices",
    }
)
SETUP = "Sign in to Codex with ChatGPT and enable the Sound plugin."
WAIT_SECONDS = 16 * 60
# How long Sound has to answer how a take is doing, and how many answers in a row can be errors before it is given up.
CHECK_SECONDS = 60
CHECKS_FAILED = 5
POLL_SECONDS = 5
RESUBMIT_SECONDS = 10 * 60
TASK = re.compile(r"\baudiogen_[a-zA-Z0-9_-]+\b")
UNKNOWN = "Sound did not confirm that it made the take. Make the same request again to look for it, or to make it anew."
UNFINISHED = "Sound is still generating this take. Make the same request again: it goes on waiting for the same take."
WAV = "audio/wav"
CONTINUATION = "application/octet-stream"
# The most each file can hold, by its type.
LIMITS = {WAV: 116_000_000, CONTINUATION: 10 * 1024 * 1024}


def connection() -> AbstractAsyncContextManager[McpCall]:
    return chatgpt_connection(CONNECTOR, TOOLS, SETUP)


async def check() -> None:
    """Check sign-in and tool availability without generating anything."""
    async with connection():
        pass


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        raise ValueError("Unexpected redirect")


def _download(resource: dict[str, Any], path: Path, limit: int) -> None:
    """Save a complete file only from the signed storage host Sound uses."""
    try:
        link = resource["_meta"]["openai/downloadUrl"]
        url = urlsplit(link)
        size = resource["size"]
        if (
            url.scheme != "https"
            or not re.fullmatch(r"sdmnt[a-z0-9]+\.oaiusercontent\.com", url.netloc)
            or type(size) is not int
            or not 0 < size <= limit
        ):
            raise ValueError("Unexpected resource")
        with build_opener(_NoRedirects()).open(link, timeout=60) as response:
            data = response.read(size + 1)
            if response.status != 200 or len(data) != size:
                raise ValueError("Incomplete file")
        with tempfile.TemporaryDirectory(dir=path.parent) as staging:
            partial = Path(staging) / path.name
            partial.write_bytes(data)
            replace(partial, path)
    except (HTTPException, OSError, LookupError, ValueError, TypeError, AttributeError):
        raise AudioProductionError(
            f"Could not save the complete Sound {path.suffix} file.", "download-failed"
        ) from None


async def generate(
    call: McpCall,
    description: str,
    seconds: float,
    wav: Path,
    task: str | None,
    remember: Callable[[str], None],
    wait: float,
) -> None:
    """Save one clip to `wav`: a new one, or the one `task` names from an earlier submission. It is waited for up to
    `wait` seconds, and a submission until Sound answers. Its continuation is saved beside it when Sound has one."""
    continuation = wav.with_suffix(".dat")
    if wav.is_symlink() or continuation.is_symlink():
        raise AudioProductionError("A Sound file path is a symbolic link.", "download-failed")
    if wav.exists():
        return
    arguments: dict[str, Any] = {"caption": {"description": description}, "seconds": seconds}
    deadline = time.monotonic() + wait
    task, files = await _made(call, arguments, task, remember, deadline)
    if WAV not in files and task is not None:
        task, files = await _made(call, arguments, task, remember, deadline)
    if WAV not in files:
        raise AudioProductionError("Sound did not return a WAV file.", "download-failed")
    await asyncio.to_thread(_download, files[WAV], wav, LIMITS[WAV])
    # The clip is whole without its continuation, so it is kept whatever goes wrong with that.
    with suppress(AudioProductionError):
        if CONTINUATION not in files and task is not None:
            _, files = await _made(call, arguments, task, remember, time.monotonic())
        if CONTINUATION in files:
            await asyncio.to_thread(_download, files[CONTINUATION], continuation, LIMITS[CONTINUATION])


async def _made(
    call: McpCall, arguments: dict[str, Any], task: str | None, remember: Callable[[str], None], deadline: float
) -> tuple[str | None, dict[str, dict[str, Any]]]:
    """Submit a clip, or check on `task`, until it is made. Return its task and the links to its files, by their type."""
    started = time.monotonic()
    checking = task is not None
    resumed = False
    errors = 0
    while True:
        try:
            async with asyncio.timeout(CHECK_SECONDS if checking else WAIT_SECONDS):
                if checking:
                    answer = await call("sound.get_audio_result", {"task_id": task})
                else:
                    answer = await call("sound.generate_audio", arguments)
        except TimeoutError:
            if task is None:
                raise AudioProductionError(UNKNOWN, "generation-unknown") from None
            raise AudioProductionError(UNFINISHED, "generation-unfinished") from None
        content = [block for block in answer.get("content", []) if isinstance(block, dict)]
        info = answer.get("structuredContent")
        if not isinstance(info, dict):
            info = {}
        message = "\n".join(block.get("text", "") for block in content if block.get("type") == "text")
        code = info.get("error_code")
        status = info.get("status", code)
        if code == "moderation_blocked" or "Sound blocked this clip." in message:
            raise AudioProductionError("Sound blocked this clip.", "generation-blocked")
        if task is None:
            match = TASK.search(message)
            received = info.get("task_id")
            task = received if isinstance(received, str) else (match.group() if match else None)
            if task:
                remember(task)
        fresh = not checking and not resumed and time.monotonic() - started < RESUBMIT_SECONDS
        if status == "unconfirmed" and task and fresh:
            arguments = {**arguments, "retry_task_id": task}
            resumed = True
            continue
        if status == "pending" and task:
            errors = 0
            checking = True
            await _rest(info, deadline)
            continue
        if status == "unknown" and task and not checking:
            checking = True
            continue
        if status in ("unknown", "unconfirmed"):
            raise AudioProductionError(UNKNOWN, "generation-unknown")
        if answer.get("isError") or status == "failed" or code:
            busy = code == "resource_exhausted"
            # A check that fails says nothing of the take, which Sound may still be making.
            if checking and status != "failed":
                errors += not busy
                if errors >= CHECKS_FAILED:
                    raise AudioProductionError(UNKNOWN, "generation-unknown")
                await _rest(info, deadline)
                continue
            problem = "Sound is busy or rate limited." if busy else "Sound could not return this clip."
            raise AudioProductionError(problem, "generation-failed")
        return task, {str(block.get("mimeType")): block for block in content if block.get("type") == "resource_link"}


async def _rest(info: dict[str, Any], deadline: float) -> None:
    """Wait as long as Sound asks before the next check, unless that is past the deadline."""
    delay = info.get("retry_after_seconds") or info.get("poll_after_seconds")
    wait = max(1, delay if isinstance(delay, int | float) and delay > 0 else POLL_SECONDS)
    if time.monotonic() + wait > deadline:
        raise AudioProductionError(UNFINISHED, "generation-unfinished")
    await asyncio.sleep(wait)
