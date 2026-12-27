"""Everything the agent that makes sound effects is given: its prompt, this tool's command on its PATH, its skills, and its
MCP servers, in the one request either agent provider starts an agent from.

The `setup.py` of `intelligence/codex/` and of `intelligence/claude/` make each SDK's own options of it.
"""

import hashlib
from pathlib import Path
import re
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

if sys.platform == "win32":
    import winreg

# A skill for prompting each audio provider.
SKILLS = Path(__file__).parent / "skills"
FRONTMATTER = "---"
# How much of a content hash names a folder written for runs to share.
HASH_LENGTH = 16
# PowerShell gives a script its arguments as they were written. Before 7.3 it puts one with quotes on a program's command
# line without escaping them, which loses them, so the script escapes them itself. The rules are those Python and other
# programs read a command line by: https://learn.microsoft.com/cpp/c-language/parsing-c-command-line-arguments
POWERSHELL_COMMAND = r"""Set-StrictMode -Off
$escape = $PSNativeCommandArgumentPassing -notin 'Windows', 'Standard'
$passed = @(foreach ($arg in $args) {
    if ($null -eq $arg) { continue }
    $text = if ($arg -is [array]) { $arg -join ',' } else { [string]$arg }
    if ($escape) {
        $text = $text -replace '(\\*)"', '$1$1\"'
        if ($text -eq '') { $text = '""' }
        elseif ($text -match '\s') { $text = $text -replace '(\\+)\z', '$1$1' }
    }
    $text
})
& 'PYTHON' -m audio_production.cli @passed
exit $LASTEXITCODE
"""
# The characters PowerShell ends a single-quoted string at, each written twice to stand for itself.
POWERSHELL_QUOTES = re.compile("(['\u2018-\u201b])")
# Windows PowerShell reads a script without this in the computer's legacy encoding.
BYTE_ORDER_MARK = "\ufeff"
# Where an administrator's policy on scripts is kept, for Windows PowerShell and for PowerShell 7.
POWERSHELL_POLICIES = (r"SOFTWARE\Policies\Microsoft\Windows\PowerShell", r"SOFTWARE\Policies\Microsoft\PowerShellCore")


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
        environment={RUN_VARIABLE: run_id, **command_environment()},
        mcp_servers=([ELEVENLABS] if audio_provider == "elevenlabs" else [])
        + ([listening.server(place.workspace)] if hears else []),
    )


def command_directory() -> Path:
    """A folder holding only `audio-production`, which runs the CLI of the environment this process runs in.

    The agent's shell may find another installation, or none, on its own PATH. On Windows a script serves PowerShell,
    which takes one over a program, and a copy of the environment's own launcher serves the rest. A .cmd would lose
    quotes and all after a line break in a prompt, and run what follows an &. A script without an extension serves the
    POSIX shells, such as Git Bash, that Claude Code runs commands in.
    """
    python = Path(sys.executable)
    files = {DISTRIBUTION: f'#!/bin/sh\nexec {shlex.quote(python.as_posix())} -m audio_production.cli "$@"\n'.encode()}
    if sys.platform == "win32":
        launcher = python.with_name(f"{DISTRIBUTION}.exe")
        if launcher.is_file():
            files[launcher.name] = launcher.read_bytes()
        else:
            command = f'@echo off\r\n"{python}" -m audio_production.cli %*\r\nexit /b %errorlevel%\r\n'
            files[f"{DISTRIBUTION}.cmd"] = command.encode()
        if not _scripts_blocked():
            script = POWERSHELL_COMMAND.replace("PYTHON", POWERSHELL_QUOTES.sub(r"\1\1", str(python)))
            files[f"{DISTRIBUTION}.ps1"] = (BYTE_ORDER_MARK + script).encode()
    return _written("bin", files, executable=True)


def command_environment() -> dict[str, str]:
    """The variables the command needs in the agent's shell. Windows PowerShell runs no scripts by default, and this
    lets it and the processes it starts run those written on the computer."""
    return {"PSExecutionPolicyPreference": "RemoteSigned"} if sys.platform == "win32" else {}


def skill_directories() -> list[Path]:
    """The skills the agent is given: those for the audio providers, and the tool's own, as a host agent reads it."""
    manifest = load_manifest()
    frontmatter = yaml.safe_dump({"name": DISTRIBUTION, "description": manifest.description}, width=1000)
    tool = _written("skills", {f"{DISTRIBUTION}/SKILL.md": f"---\n{frontmatter}---\n\n{skill()}\n".encode()})
    return [SKILLS, tool]


def prompting_skill_directory(provider: AudioProvider) -> Path:
    return SKILLS / f"prompting-{provider}-sounds"


def prompting_skill(provider: AudioProvider) -> str:
    """The text of the skill for prompting the audio provider, without its frontmatter, as a prompt gives it in full."""
    text = (prompting_skill_directory(provider) / "SKILL.md").read_text(encoding="utf-8")
    if text.startswith(FRONTMATTER):
        text = text.split(FRONTMATTER, 2)[2]
    return text.strip()


def _scripts_blocked() -> bool:
    """Whether an administrator's policy keeps PowerShell from running the command's script, which no variable changes."""
    for key in POWERSHELL_POLICIES:
        if _policy(key, "EnableScripts") == 0 or _policy(key, "ExecutionPolicy") in ("Restricted", "AllSigned"):
            return True
    return False


def _policy(key: str, name: str) -> str | int | None:
    """A value of the policy at `key`, the computer's before the user's, or None when it is not set."""
    if sys.platform == "win32":
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, key) as opened:
                    return winreg.QueryValueEx(opened, name)[0]
            except OSError:
                continue
    return None


def _written(kind: str, files: dict[str, bytes], executable: bool = False) -> Path:
    """A folder of `kind` in the tool's state holding `files`, named by their content, so a folder once written never
    changes and runs at once can share it."""
    digest = hashlib.sha256()
    for name, content in sorted(files.items()):
        digest.update(name.encode() + b"\0" + content + b"\0")
    folder = state_directory() / kind / digest.hexdigest()[:HASH_LENGTH]
    if folder.is_dir():
        return folder
    # Written aside and renamed, so a run never finds half of it.
    partial = folder.with_name(f"{folder.name}.{secrets.token_hex(3)}.tmp")
    for name, content in files.items():
        path = partial / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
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
