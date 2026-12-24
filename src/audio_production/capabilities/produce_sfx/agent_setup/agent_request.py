"""Everything the agent that makes sound effects is given: its prompt, this tool's command on its PATH, its skills, and its
MCP servers, in the one request either agent provider starts an agent from.

The `setup.py` of `intelligence/codex/` and of `intelligence/claude/` make each SDK's own options of it.
"""

import hashlib
from pathlib import Path
import secrets
import shlex
import shutil
import sys

import yaml

from audio_production.capabilities.produce_sfx.agent_setup import listening
from audio_production.capabilities.produce_sfx.storage.calls import RUN_VARIABLE
from audio_production.capabilities.produce_sfx.storage.files import Located
from audio_production.core.manifest import load_manifest
from audio_production.core.skill import DISTRIBUTION, skill
from audio_production.intelligence.schemas import AgentRequest
from audio_production.schemas import AudioProvider, ReasoningEffort
from audio_production.shared.config import state_directory
from audio_production.shared.elevenlabs import ELEVENLABS
from audio_production.shared.runs import store

# A skill for prompting each audio provider.
SKILLS = Path(__file__).parent / "skills"
FRONTMATTER = "---"
# How much of a content hash names a folder written for runs to share.
HASH_LENGTH = 16


def agent_request(
    prompt: str,
    model: str,
    reasoning_effort: ReasoningEffort,
    place: Located,
    run_id: str,
    audio_provider: AudioProvider,
    hears: bool,
    timeout_seconds: float | None,
    resume: str | None,
) -> AgentRequest:
    """What the agent of the run `run_id` is started with, in the session `resume` when it goes on in one."""
    return AgentRequest(
        prompt=prompt,
        model=model,
        reasoning_effort=reasoning_effort,
        # The workspace, so the agent can use the rest of the project, and its commands default to its audio.
        workspace=place.workspace,
        timeout_seconds=timeout_seconds,
        resume=resume,
        session_directory=place.folder / store.SESSIONS,
        skill_directories=skill_directories(),
        path_directories=[command_directory()],
        environment={RUN_VARIABLE: run_id},
        mcp_servers=([ELEVENLABS] if audio_provider == "elevenlabs" else [])
        + ([listening.server(place.workspace)] if hears else []),
    )


def command_directory() -> Path:
    """A folder holding only `audio-production`, which runs the CLI of the environment this process runs in.

    The agent's shell may find another installation, or none, on its own PATH. On Windows a .cmd serves PowerShell and
    cmd, and a script without an extension serves the POSIX shells, such as Git Bash, that Claude Code runs commands in.
    """
    python = Path(sys.executable)
    posix = f'#!/bin/sh\nexec {shlex.quote(python.as_posix())} -m audio_production.cli "$@"\n'
    files = {DISTRIBUTION: posix}
    if sys.platform == "win32":
        files[f"{DISTRIBUTION}.cmd"] = f'@echo off\r\n"{python}" -m audio_production.cli %*\r\nexit /b %errorlevel%\r\n'
    return _written("bin", files, executable=True)


def skill_directories() -> list[Path]:
    """The skills the agent is given: those for the audio providers, and the tool's own, as a host agent reads it."""
    manifest = load_manifest()
    frontmatter = yaml.safe_dump({"name": DISTRIBUTION, "description": manifest.description}, width=1000)
    tool = _written("skills", {f"{DISTRIBUTION}/SKILL.md": f"---\n{frontmatter}---\n\n{skill()}\n"})
    return [SKILLS, tool]


def prompting_skill_directory(provider: AudioProvider) -> Path:
    return SKILLS / f"prompting-{provider}-sounds"


def prompting_skill(provider: AudioProvider) -> str:
    """The text of the skill for prompting the audio provider, without its frontmatter, as a prompt gives it in full."""
    text = (prompting_skill_directory(provider) / "SKILL.md").read_text(encoding="utf-8")
    if text.startswith(FRONTMATTER):
        text = text.split(FRONTMATTER, 2)[2]
    return text.strip()


def _written(kind: str, files: dict[str, str], executable: bool = False) -> Path:
    """A folder of `kind` in the tool's state holding `files`, named by their content, so a folder once written never
    changes and runs at once can share it."""
    digest = hashlib.sha256()
    for name, text in sorted(files.items()):
        digest.update(f"{name}\0{text}\0".encode())
    folder = state_directory() / kind / digest.hexdigest()[:HASH_LENGTH]
    if folder.is_dir():
        return folder
    # Written aside and renamed, so a run never finds half of it.
    partial = folder.with_name(f"{folder.name}.{secrets.token_hex(3)}.tmp")
    for name, text in files.items():
        path = partial / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        if executable:
            path.chmod(0o755)
    try:
        partial.rename(folder)
    except OSError:
        # Another run wrote the same folder first.
        shutil.rmtree(partial, ignore_errors=True)
        if not folder.is_dir():
            raise
    return folder
