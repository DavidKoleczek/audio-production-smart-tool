"""The contract every model-backed capability runs through, so the implementation is swappable."""

from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import AbstractAsyncContextManager
from importlib.util import find_spec
import json
import os
from pathlib import Path
from typing import Any, Protocol

from audio_production.core.skill import DISTRIBUTION, repository_url
from audio_production.intelligence.schemas import AgentEvent, AgentRequest, AgentResult, McpServer, Steering
from audio_production.schemas import (
    AGENT_PROVIDERS,
    DEFAULT_INTELLIGENCE_MODELS,
    DEFAULT_REASONING_EFFORTS,
    INTELLIGENCE_MODELS,
    PROVIDER_REASONING_EFFORTS,
    REASONING_EFFORTS,
    AgentProvider,
    AudioProductionError,
    ReasoningEffort,
)
from audio_production.shared import config

# Calls a tool of a connected MCP server by its name, with its arguments, and returns the JSON object it answers.
McpCall = Callable[[str, dict[str, Any]], Coroutine[Any, Any, dict[str, Any]]]

# The import each agent provider's SDK answers to; its extra is named after the agent provider.
SDK_MODULES: dict[AgentProvider, str] = {
    "codex": "openai_codex",
    "claude": "claude_agent_sdk",
}


class AgentRun(Protocol):
    """One running agent: what it does as it happens, a way to talk to it, and how it ended."""

    @property
    def session_id(self) -> str | None:
        """The session a later run resumes, once the agent provider has made it; None before."""
        ...

    def events(self) -> AsyncIterator[AgentEvent]:
        """Every event from the start, then live ones until the run ends with `terminal`."""
        ...

    async def steer(self, message: str) -> None:
        """Send a message to the agent while it works. The implementation's `steering` says how it lands."""
        ...

    async def cancel(self) -> None:
        """Stop the run at once, and everything it started; its session can still be resumed."""
        ...

    async def result(self) -> AgentResult:
        """Wait for the run to end."""
        ...


class Intelligence(Protocol):
    """Runs agents against models; the library depends on this contract, never on an SDK."""

    implementation: str
    steering: Steering

    def preflight(self) -> None:
        """Raise AudioProductionError naming exactly what to configure when the implementation cannot run."""
        ...

    async def start(self, request: AgentRequest) -> AgentRun:
        """Start one agent and return once it runs; failures after that end the run with `AgentResult.error`.

        Raises AudioProductionError when the run cannot start, such as when one of its MCP servers is not signed in.
        """
        ...


def installed(agent_provider: AgentProvider) -> bool:
    """Whether the agent provider's SDK is importable, without importing it."""
    return find_spec(SDK_MODULES[agent_provider]) is not None


def resolve_agent_provider(agent_provider: AgentProvider | None = None) -> AgentProvider:
    """The named agent provider when it is installed, else the first installed one in `AGENT_PROVIDERS` order."""
    if agent_provider is not None:
        if not installed(agent_provider):
            raise AudioProductionError(
                f"The {agent_provider} agent provider is not installed. Install audio-production with it: "
                f"`uv tool install {_install_source(agent_provider)}`, or `uv add {_install_source(agent_provider)}` "
                "in a project that uses the library.",
                "not-installed",
            )
        return agent_provider
    for candidate in AGENT_PROVIDERS:
        if installed(candidate):
            return candidate
    raise AudioProductionError(
        "Model-backed capabilities need an agent provider and none is installed. Install audio-production with every "
        f"one: `uv tool install {_install_source('all')}`, or put "
        + " or ".join(f"[{candidate}]" for candidate in AGENT_PROVIDERS)
        + " in place of [all] for just one. Use `uv add` instead of `uv tool install` in a project that uses the "
        "library.",
        "not-installed",
    )


def resolve_intelligence(agent_provider: AgentProvider | None = None) -> Intelligence:
    """The shipped implementation for the agent provider `resolve_agent_provider` picks."""
    match resolve_agent_provider(agent_provider):
        case "codex":
            from audio_production.intelligence.codex.run import CodexIntelligence

            return CodexIntelligence()
        case "claude":
            from audio_production.intelligence.claude.run import ClaudeIntelligence

            return ClaudeIntelligence()


def agent_signed_in_with(agent_provider: AgentProvider) -> str:
    """How the installed agent provider's runtime is signed in, in its own words; raises `AudioProductionError` naming
    what to configure when it is not, or why the runtime did not start."""
    match agent_provider:
        case "codex":
            from audio_production.intelligence.codex import connections

            return connections.signed_in_with()
        case "claude":
            from audio_production.intelligence.claude import connections

            return connections.signed_in_with()


def mcp_signed_in(agent_provider: AgentProvider, server: McpServer) -> bool:
    """Whether the installed agent provider has a sign-in for the remote MCP server, asked of its runtime."""
    match agent_provider:
        case "codex":
            from audio_production.intelligence.codex import connections

            return connections.mcp_signed_in(server)
        case "claude":
            from audio_production.intelligence.claude import connections

            return connections.mcp_signed_in(server)


def mcp_connection(agent_provider: AgentProvider, server: McpServer) -> AbstractAsyncContextManager[McpCall]:
    """The remote MCP server for code to call, connected with the installed agent provider's sign-in. No model runs.

    Entering raises AudioProductionError when the runtime does not start or the server does not connect, and a call
    raises it with reason `mcp-call-failed` when the tool fails.
    """
    match agent_provider:
        case "codex":
            from audio_production.intelligence.codex import connections

            return connections.mcp_connection(server)
        case "claude":
            from audio_production.intelligence.claude import connections

            return connections.mcp_connection(server)


def chatgpt_connection(connector: str, tools: frozenset[str], setup: str) -> AbstractAsyncContextManager[McpCall]:
    """Call the named tools of a ChatGPT app through Codex, without an agent turn."""
    resolve_agent_provider("codex")
    from audio_production.intelligence.codex import connections

    return connections.app_connection(connector, tools, setup)


def mcp_answer(server: McpServer, tool: str, text: str, failed: bool) -> dict[str, Any]:
    """What a tool called by code answered, from its text; raises with the tool's own words when it failed."""
    try:
        answer: object = json.loads(text)
    except ValueError:
        answer = None
    if failed or not isinstance(answer, dict):
        said = answer.get("error") if isinstance(answer, dict) else None
        raise AudioProductionError(
            f"{tool} of the MCP server {server.name} failed: {said or text.strip() or 'it gave no reason.'}",
            "mcp-call-failed",
        )
    return answer


def mcp_sign_in(agent_provider: AgentProvider, server: McpServer) -> str:
    """The command a person runs once in a terminal to sign the agent provider in to the remote MCP server."""
    return f"{DISTRIBUTION} sign-in-audio-provider --audio-provider {server.name} --agent-provider {agent_provider}"


def sign_in_to_mcp(agent_provider: AgentProvider, server: McpServer) -> None:
    """Have the installed agent provider's own runtime sign in to the remote MCP server, in this process's terminal
    and the person's browser, and return once it has ended, signed in or not. Each agent provider keeps the sign-in
    by the server's name and URL, for every directory."""
    match agent_provider:
        case "codex":
            from audio_production.intelligence.codex import connections

            connections.sign_in_to_mcp(server)
        case "claude":
            from audio_production.intelligence.claude import connections

            connections.sign_in_to_mcp(server)


def select_intelligence(
    intelligence: Intelligence | None,
    agent_provider: AgentProvider | None,
    model: str | None,
    reasoning_effort: str | None,
) -> tuple[Intelligence, str, ReasoningEffort]:
    """The intelligence a capability runs through, the model it asks for, and the reasoning effort.

    An injected intelligence wins over `agent_provider`, which then only picks the defaults; with neither named, they
    are the first agent provider's, since nothing about an injected implementation says which agent provider it speaks
    for.
    """
    provider = (agent_provider or AGENT_PROVIDERS[0]) if intelligence else resolve_agent_provider(agent_provider)
    model = DEFAULT_INTELLIGENCE_MODELS[provider] if model is None else model
    effort = (
        DEFAULT_REASONING_EFFORTS[provider]
        if reasoning_effort is None
        else require_reasoning_effort(reasoning_effort, provider, model)
    )
    return intelligence or resolve_intelligence(provider), model, effort


def reasoning_efforts(agent_provider: AgentProvider, model: str) -> tuple[ReasoningEffort, ...]:
    """What `model` takes: its own efforts when the tool lists it, else every one its agent provider has."""
    listed = next(
        (
            candidate
            for candidate in INTELLIGENCE_MODELS
            if candidate.agent_provider == agent_provider and candidate.id == model
        ),
        None,
    )
    if listed is not None:
        return tuple(listed.reasoning_efforts)
    return PROVIDER_REASONING_EFFORTS[agent_provider]


def require_reasoning_effort(
    reasoning_effort: str, agent_provider: AgentProvider | None = None, model: str | None = None
) -> ReasoningEffort:
    """`reasoning_effort` as its literal type; raises unless `model` takes it, or any model does when none is named."""
    if agent_provider is None or model is None:
        efforts, what = REASONING_EFFORTS, "a reasoning effort"
    else:
        efforts, what = reasoning_efforts(agent_provider, model), f"a reasoning effort {model} takes"
    for effort in efforts:
        if effort == reasoning_effort:
            return effort
    raise AudioProductionError(
        f"{reasoning_effort!r} is not {what}. Pass one of: {', '.join(efforts)}. "
        "`audio-production list-intelligence-models` lists each model's."
    )


def agent_environment(request: AgentRequest) -> dict[str, str]:
    """The variables the agent's processes get over this process's: the request's, and PATH with its directories
    first."""
    environment = dict(request.environment)
    if request.path_directories:
        directories = [str(directory) for directory in request.path_directories]
        inherited = os.environ.get("PATH")
        environment["PATH"] = os.pathsep.join([*directories, inherited] if inherited else directories)
    return environment


def not_signed_in(agent_provider: AgentProvider, server: McpServer) -> AudioProductionError:
    """The failure of a run whose remote MCP server the agent provider has no sign-in for."""
    return AudioProductionError(
        f"{agent_provider} is not signed in to the MCP server {server.name} at {server.url}. Sign in once in a "
        f"terminal with `{mcp_sign_in(agent_provider, server)}`, which opens a browser, then try again.",
        "mcp-not-signed-in",
    )


def state_directory(agent_provider: AgentProvider) -> Path:
    """The platform's per-user state location for the agent provider, where what a later run needs again lives."""
    return config.state_directory() / agent_provider


def _install_source(extra: str) -> str:
    url = repository_url()
    return f'"{DISTRIBUTION}[{extra}] @ git+{url}"' if url else f'"{DISTRIBUTION}[{extra}]"'
