"""How the Claude Agent SDK is set up for an agent: the options its Claude Code process starts with, and the tools,
shell, skills, MCP servers, and session store in them."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
from typing import Any

from claude_agent_sdk import (
    ClaudeAgentOptions,
    McpServerConfig,
    SessionKey,
    SessionListSubkeysKey,
    SessionStore,
    SessionStoreEntry,
    SessionStoreListEntry,
    SessionSummaryEntry,
    fold_session_summary,
)

from audio_production.core.skill import DISTRIBUTION
from audio_production.intelligence.interface import agent_environment, state_directory
from audio_production.intelligence.schemas import AgentRequest, McpServer
from audio_production.schemas import AudioProductionError

# Claude Code's own tools an agent gets. AskUserQuestion is ommitted intentionally.
# MCP servers, the request's and the person's own, come on top.
# Without ToolSearch every one of their tools is loaded in full from the start
TOOLS = ["Read", "Glob", "Grep", "Bash", "WebSearch", "WebFetch", "Edit", "Write", "ToolSearch"]
# Claude Code runs Bash through Git Bash on Windows, and runs commands through this one in its place without it.
POWERSHELL_TOOL = "PowerShell"
# Where Claude Code looks for Git Bash, in its order, before it looks beside the git on PATH.
GIT_BASH_INSTALLS = (Path("C:/Program Files/Git/bin/bash.exe"), Path("C:/Program Files (x86)/Git/bin/bash.exe"))
GIT_BASH_NAMES = ("bash.exe", "sh.exe", "bash", "sh")
# Claude Code otherwise reports usage, errors, and other nonessential traffic to Anthropic.
TELEMETRY_OFF = {
    "DISABLE_TELEMETRY": "1",
    "DISABLE_ERROR_REPORTING": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}
# A command that makes a sound can take minutes, and one stopped before the audio provider answers loses the sound.
COMMAND_TIMEOUT = {"BASH_DEFAULT_TIMEOUT_MS": "600000"}
# The plugin the request's skills are loaded as, so the agent sees them as `audio-production:<name>`.
PLUGIN_NAME = DISTRIBUTION
PLUGIN_HASH_LENGTH = 16
# Every source the CLI loads by default, which setting skills would narrow to the user's and the project's.
SETTING_SOURCES: list[Any] = ["user", "project", "local"]
# A file the agent reads back can come as one base64 JSON line, well past the SDK's 1 MB default for a line.
MAX_MESSAGE_BYTES = 64 * 1024 * 1024


def claude_options(request: AgentRequest) -> ClaudeAgentOptions:
    """The options one run's Claude Code process starts with."""
    effort = request.reasoning_effort
    if effort in ("ultra", "persistent"):
        raise AudioProductionError(
            f"Claude models do not take {effort!r} reasoning effort. Pass --reasoning-effort max "
            f"(reasoning_effort='max'), or pick a Codex model that takes {effort!r}."
        )
    tools = [*TOOLS, "Skill"] if request.skill_directories else list(TOOLS)
    environment = {**COMMAND_TIMEOUT, **agent_environment(request), **TELEMETRY_OFF}
    if sys.platform == "win32" and git_bash() is None:
        # Through the SDK, Claude Code offers PowerShell only once it is both named and switched on.
        tools = [POWERSHELL_TOOL if tool == "Bash" else tool for tool in tools]
        environment["CLAUDE_CODE_USE_POWERSHELL_TOOL"] = "1"
    # The shell is not sandboxed to the workspace; the caller's prompt bounds the agent and the caller validates
    # before anything the agent wrote is kept.
    options = ClaudeAgentOptions(
        cwd=request.workspace.resolve(),
        model=request.model,
        tools=tools,
        # Nobody is there to approve what an agent does, so Claude Code refuses what it judges risky.
        permission_mode="auto",
        effort=effort,
        # Newer models leave their reasoning out unless asked; its summary is what the events show of it.
        thinking={"type": "adaptive", "display": "summarized"},
        resume=request.resume,
        extra_args={"replay-user-messages": None},
        max_buffer_size=MAX_MESSAGE_BYTES,
        env=environment,
        mcp_servers={server.name: mcp_config(server) for server in request.mcp_servers},
        disallowed_tools=[
            *(f"mcp__{server.name}__{tool}" for server in request.mcp_servers for tool in server.disabled_tools),
            # A server's name alone stands for all its tools.
            *(f"mcp__{server.name}" for server in request.denied_mcp_servers),
        ],
    )
    if request.session_directory is not None:
        options.session_store = FolderSessionStore(request.session_directory)
        options.session_store_flush = "eager"
    if request.skill_directories:
        options.plugins = [{"type": "local", "path": str(skills_plugin(request.skill_directories))}]
        options.skills = "all"
        options.setting_sources = SETTING_SOURCES
    return options


def server_options(server: McpServer) -> ClaudeAgentOptions:
    """Options for a Claude Code process that is only asked about, or for, the MCP server."""
    directory = scratch_directory()
    directory.mkdir(parents=True, exist_ok=True)
    return ClaudeAgentOptions(
        cwd=directory,
        tools=[],
        env=dict(TELEMETRY_OFF),
        max_buffer_size=MAX_MESSAGE_BYTES,
        mcp_servers={server.name: mcp_config(server)},
        # Only this server, so the person's own are not started to answer.
        strict_mcp_config=True,
    )


def mcp_config(server: McpServer) -> McpServerConfig:
    """The server as Claude Code takes it. One of the same name in the person's settings gives way to it."""
    if server.url is not None:
        return {"type": "http", "url": server.url}
    return {"type": "stdio", "command": server.command[0], "args": server.command[1:]}


def git_bash() -> Path | None:
    """The Git Bash Claude Code runs Bash with on Windows, found as it finds it, or None when it would find none."""
    named = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if named and Path(named).name.lower() in GIT_BASH_NAMES and Path(named).exists():
        return Path(named)
    for install in GIT_BASH_INSTALLS:
        if install.exists():
            return install
    git = shutil.which("git")
    if git is not None and (beside := Path(git).parents[1] / "bin" / "bash.exe").exists():
        return beside
    return None


def skills_plugin(skill_directories: list[Path]) -> Path:
    """A local plugin holding a copy of every skill in the directories, since Claude Code loads skills only from plugins.

    Named by the skills' content, so a written plugin never changes and runs at once can share it. Of two skills with
    one name, the one in the earlier directory is kept.
    """
    skills: dict[str, Path] = {}
    for directory in skill_directories:
        for found in sorted(directory.glob("*/SKILL.md")):
            skills.setdefault(found.parent.name, found.parent)
    digest = hashlib.sha256()
    for name, folder in sorted(skills.items()):
        digest.update(f"{name}\0".encode())
        for path in sorted(each for each in folder.rglob("*") if each.is_file()):
            digest.update(f"{path.relative_to(folder).as_posix()}\0".encode())
            digest.update(path.read_bytes())
    root = scratch_directory() / "plugins" / digest.hexdigest()[:PLUGIN_HASH_LENGTH]
    plugin = root / PLUGIN_NAME
    if plugin.is_dir():
        return plugin
    # Written aside and renamed, so a run never loads half a plugin.
    partial = root.with_name(f"{root.name}.{secrets.token_hex(3)}.tmp")
    for name, folder in skills.items():
        shutil.copytree(folder, partial / PLUGIN_NAME / "skills" / name)
    (partial / PLUGIN_NAME / "skills").mkdir(parents=True, exist_ok=True)
    try:
        partial.rename(root)
    except OSError:
        # Another run wrote the same plugin first.
        shutil.rmtree(partial, ignore_errors=True)
        if not plugin.is_dir():
            raise
    return plugin


def scratch_directory() -> Path:
    """Where Claude Code is asked about itself, and where the skills it loads are kept, apart from any workspace."""
    return state_directory("claude")


class FolderSessionStore(SessionStore):
    """A copy of every transcript of a session in one directory, from which the session can also be resumed."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    async def append(self, key: SessionKey, entries: list[SessionStoreEntry]) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as transcript:
            transcript.writelines(json.dumps(entry) + "\n" for entry in entries)

    async def load(self, key: SessionKey) -> list[SessionStoreEntry] | None:
        path = self._path(key)
        if not path.is_file():
            return None
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]

    async def list_sessions(self, project_key: str) -> list[SessionStoreListEntry]:
        return [
            {"session_id": path.stem, "mtime": path.stat().st_mtime_ns // 1_000_000}
            for path in sorted(self.directory.glob("*.jsonl"))
        ]

    async def list_session_summaries(self, project_key: str) -> list[SessionSummaryEntry]:
        summaries: list[SessionSummaryEntry] = []
        for session in await self.list_sessions(project_key):
            key: SessionKey = {"project_key": project_key, "session_id": session["session_id"]}
            summary = fold_session_summary(None, key, await self.load(key) or [])
            summary["mtime"] = session["mtime"]
            summaries.append(summary)
        return summaries

    async def delete(self, key: SessionKey) -> None:
        self._path(key).unlink(missing_ok=True)
        if not key.get("subpath"):
            shutil.rmtree(self.directory / key["session_id"], ignore_errors=True)

    async def list_subkeys(self, key: SessionListSubkeysKey) -> list[str]:
        folder = self.directory / key["session_id"]
        return sorted(path.relative_to(folder).with_suffix("").as_posix() for path in folder.rglob("*.jsonl"))

    def _path(self, key: SessionKey) -> Path:
        # The directory belongs to one run's session, so the project key Claude Code scopes sessions by is left out.
        subpath = key.get("subpath")
        if subpath:
            return self.directory / key["session_id"] / f"{subpath}.jsonl"
        return self.directory / f"{key['session_id']}.jsonl"
