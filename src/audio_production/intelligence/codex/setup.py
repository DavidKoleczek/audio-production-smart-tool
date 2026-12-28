"""How the Codex SDK is set up for an agent: the configuration its runtime starts with, the options of its thread, and
the skills and MCP servers it gets."""

import json
from pathlib import Path
from typing import Any

from openai_codex import ApprovalMode, AsyncCodex, CodexConfig, Sandbox
from openai_codex.generated.v2_all import SkillsExtraRootsSetResponse
from openai_codex.types import ReasoningEffort, ReasoningSummary

from audio_production.intelligence.interface import agent_environment
from audio_production.intelligence.schemas import AgentRequest, McpServer

TELEMETRY_OFF = ("analytics.enabled=false", 'otel.metrics_exporter="none"', "feedback.enabled=false")
THREAD_CONFIG: dict[str, Any] = {
    # Without it the runtime leaves reasoning summaries out, and they are what the activity shows of reasoning.
    "model_reasoning_summary": "detailed",
    # Nobody answers a question while a run works, so its agent is not offered the tool for asking one. Codex only
    # takes it in Plan mode, but still lists it in the Default mode runs use.
    "tools.experimental_request_user_input.enabled": False,
}
SUMMARY = ReasoningSummary.model_validate("detailed")
SKILL_ROOTS_METHOD = "skills/extraRoots/set"
# A run given skills of its own goes without the ones bundled with Codex, which point at tools the run is not about.
NO_BUNDLED_SKILLS = ("skills.bundled.enabled=false",)


def codex_config(request: AgentRequest) -> CodexConfig:
    """The configuration one run's Codex runtime starts with. Its commands inherit the runtime's environment."""
    overrides = TELEMETRY_OFF + (NO_BUNDLED_SKILLS if request.skill_directories else ())
    overrides += server_overrides(request.mcp_servers)
    for server in request.denied_mcp_servers:
        # With its address, since Codex refuses a server that has none, on or off.
        overrides += (*_transport(server), f"mcp_servers.{server.name}.enabled=false")
    return CodexConfig(config_overrides=overrides, env=agent_environment(request) or None)


def thread_options(request: AgentRequest) -> dict[str, Any]:
    """What the run's thread is started or resumed with."""
    cwd = str(request.workspace.resolve())
    return {
        "cwd": cwd,
        "model": request.model,
        # The shell and file tools are not sandboxed to the workspace; the caller's prompt bounds the agent and the
        # caller validates before anything the agent wrote is kept. Nothing asks for approval.
        "sandbox": Sandbox.full_access,
        "approval_mode": ApprovalMode.deny_all,
        # Otherwise a thread in an untrusted project records it as trusted in ~/.codex/config.toml.
        "config": {**THREAD_CONFIG, "projects": {cwd: {"trust_level": "trusted"}}},
    }


def turn_options(request: AgentRequest) -> dict[str, Any]:
    """What each of the run's turns begins with, beside its message."""
    return {"effort": ReasoningEffort(request.reasoning_effort), "summary": SUMMARY}


async def give_skills(codex: AsyncCodex, directories: list[Path]) -> None:
    """Have the runtime offer the skills in `directories`.

    Codex takes extra skill directories only for its whole runtime, and the SDK starts one for each run, so nothing is
    written into the workspace. The SDK has no method for it, so it goes through the client the SDK keeps.
    """
    if directories:
        await codex._client.request(
            SKILL_ROOTS_METHOD,
            {"extraRoots": [str(path.resolve()) for path in directories]},
            response_model=SkillsExtraRootsSetResponse,
        )


def server_overrides(servers: list[McpServer]) -> tuple[str, ...]:
    """Each server as Codex's config takes it, over the person's own settings for a server of that name.

    Its tools run without asking, as nobody is there to approve them. JSON's strings and arrays of strings are
    TOML's too.
    """
    overrides: list[str] = []
    for server in servers:
        key = f"mcp_servers.{server.name}"
        overrides += [*_transport(server), f"{key}.enabled=true", f'{key}.default_tools_approval_mode="approve"']
        if server.disabled_tools:
            overrides.append(f"{key}.disabled_tools={json.dumps(server.disabled_tools)}")
    return tuple(overrides)


def _transport(server: McpServer) -> list[str]:
    key = f"mcp_servers.{server.name}"
    if server.url is not None:
        return [f"{key}.url={json.dumps(server.url)}"]
    return [f"{key}.command={json.dumps(server.command[0])}", f"{key}.args={json.dumps(server.command[1:])}"]
