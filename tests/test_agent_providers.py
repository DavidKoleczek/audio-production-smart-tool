"""Lists the agent providers, their models, and the audio providers they sign in to, with the runtimes faked, so it
needs no sign-in and starts no runtime."""

from importlib.machinery import ModuleSpec
from pathlib import Path
import subprocess
from typing import Any

from codex_cli_bin import bundled_codex_path
import pytest
from typer.testing import CliRunner

from audio_production import lib
from audio_production.capabilities.agent_providers import agent_providers
from audio_production.capabilities.audio_providers import audio_providers
from audio_production.capabilities.intelligence_models import intelligence_models
from audio_production.cli import app
from audio_production.intelligence import interface
from audio_production.intelligence.interface import select_intelligence
from audio_production.intelligence.schemas import McpServer
from audio_production.schemas import (
    AGENT_PROVIDERS,
    AgentProvider,
    AgentProviders,
    AudioProductionError,
    AudioProviders,
    AudioProviderSignIn,
    IntelligenceModel,
    IntelligenceModels,
)
from audio_production.shared.elevenlabs import ELEVENLABS

runner = CliRunner()
SIGN_IN = "audio-production sign-in-audio-provider --audio-provider elevenlabs --agent-provider"
HEARS = IntelligenceModel(
    agent_provider="codex", id="hears-1", label="Hears 1", reasoning_efforts=["low", "max"], hearing=True
)
READS = IntelligenceModel(
    agent_provider="claude", id="reads-1", label="Reads 1", reasoning_efforts=["low", "high"], hearing=False
)


def installed(monkeypatch: pytest.MonkeyPatch, *names: AgentProvider) -> None:
    modules = {interface.SDK_MODULES[name] for name in names}

    def find_spec(name: str) -> ModuleSpec | None:
        return ModuleSpec(name, None) if name in modules else None

    monkeypatch.setattr(interface, "find_spec", find_spec)


@pytest.fixture
def models(monkeypatch: pytest.MonkeyPatch) -> None:
    """Models of the tests' own in place of the tool's, whose list and defaults change as models come out."""
    for module in (intelligence_models, interface):
        monkeypatch.setattr(module, "AGENT_PROVIDERS", ("codex", "claude"))
        monkeypatch.setattr(module, "INTELLIGENCE_MODELS", (HEARS, READS))
        monkeypatch.setattr(module, "DEFAULT_INTELLIGENCE_MODELS", {"codex": HEARS.id, "claude": READS.id})
        monkeypatch.setattr(module, "DEFAULT_REASONING_EFFORTS", {"codex": "max", "claude": "high"})


@pytest.fixture
def signed_in(monkeypatch: pytest.MonkeyPatch) -> dict[AgentProvider, tuple[str | None, bool]]:
    """How each agent provider's runtime is signed in, None for not, and whether to ElevenLabs, which a test sets."""
    how: dict[AgentProvider, tuple[str | None, bool]] = dict.fromkeys(AGENT_PROVIDERS, (None, False))

    def signed_in_with(agent_provider: AgentProvider) -> str:
        account = how[agent_provider][0]
        if account is None:
            raise AudioProductionError(f"{agent_provider} has no credentials. Set them up.")
        return account

    def mcp_signed_in(agent_provider: AgentProvider, server: McpServer) -> bool:
        return how[agent_provider][1]

    monkeypatch.setattr(agent_providers, "agent_signed_in_with", signed_in_with)
    monkeypatch.setattr(audio_providers, "mcp_signed_in", mcp_signed_in)
    installed(monkeypatch, *AGENT_PROVIDERS)
    return how


def test_each_agent_provider_says_whether_it_is_installed_and_how_it_is_signed_in(
    signed_in: dict[AgentProvider, tuple[str | None, bool]], monkeypatch: pytest.MonkeyPatch
) -> None:
    signed_in["codex"] = ("ChatGPT", False)
    signed_in["claude"] = ("Claude account", True)
    listed = runner.invoke(app, ["list-agent-providers"])
    signed_in["codex"] = (None, False)
    installed(monkeypatch, "codex")
    as_json = runner.invoke(app, ["list-agent-providers", "--json"])

    assert set(listed.stdout.splitlines()) == {
        "- codex: signed in with ChatGPT",
        "- claude: signed in with Claude account",
    }
    statuses = AgentProviders.model_validate_json(as_json.stdout).agent_providers
    assert tuple(status.agent_provider for status in statuses) == AGENT_PROVIDERS
    by_name = {status.agent_provider: status for status in statuses}
    codex, claude = by_name["codex"], by_name["claude"]
    assert (codex.installed, codex.signed_in, codex.signed_in_with, codex.problem) == (
        True,
        False,
        None,
        "codex has no credentials. Set them up.",
    )
    assert (claude.installed, claude.signed_in) == (False, False)
    assert claude.problem is not None
    assert 'uv tool install "audio-production[claude] @ git+' in claude.problem


def test_each_audio_provider_says_which_agent_providers_are_signed_in_to_it_and_how_to_sign_in(
    signed_in: dict[AgentProvider, tuple[str | None, bool]], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def available() -> None:
        pass

    monkeypatch.setattr(audio_providers.sound, "check", available)
    signed_in["claude"] = (None, True)
    listed = runner.invoke(app, ["list-audio-providers"])
    installed(monkeypatch, "codex")
    elevenlabs, chatgpt = lib.list_audio_providers().audio_providers
    as_json = AudioProviders.model_validate_json(runner.invoke(app, ["list-audio-providers", "--json"]).stdout)

    first, *under, connector, ready = listed.stdout.splitlines()
    assert connector == "- chatgpt: MCP server connector_openai_audiogen"
    assert ready == "  - codex: signed in"
    assert lib.sign_in_audio_provider(audio_provider="chatgpt") == "codex"
    assert first == f"- elevenlabs: MCP server {ELEVENLABS.url}"
    assert set(under) == {f"  - codex: not signed in. Sign in with `{SIGN_IN} codex`", "  - claude: signed in"}
    assert (elevenlabs.audio_provider, elevenlabs.mcp_server) == ("elevenlabs", ELEVENLABS.url)
    by_name = {status.agent_provider: status for status in elevenlabs.agent_providers}
    codex, claude = by_name["codex"], by_name["claude"]
    assert codex == AudioProviderSignIn(
        agent_provider="codex", signed_in=False, sign_in=f"{SIGN_IN} codex", problem=None
    )
    assert claude.sign_in == f"{SIGN_IN} claude"
    assert (claude.signed_in, claude.problem is not None) == (False, True)
    assert "[claude]" in str(claude.problem)
    assert as_json.audio_providers == [elevenlabs, chatgpt]
    assert "\n  - claude: not asked. The claude agent provider is not" in as_json.describe()


def test_an_agent_provider_signs_in_to_elevenlabs_with_the_runtime_its_sdk_comes_with(
    signed_in: dict[AgentProvider, tuple[str | None, bool]], monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[list[str]] = []
    signs_in = True

    def run(command: list[Any], **options: Any) -> None:
        ran.append([str(part) for part in command])
        if "login" in command and signs_in:
            signed_in["claude" if "claude" in Path(command[0]).name else "codex"] = (None, True)

    monkeypatch.setattr(subprocess, "run", run)
    codex = runner.invoke(app, ["sign-in-audio-provider"])
    claude = runner.invoke(app, ["sign-in-audio-provider", "--agent-provider", "claude"])
    signed_in["claude"], signs_in = (None, False), False
    with pytest.raises(AudioProductionError) as left:
        lib.sign_in_audio_provider(agent_provider="claude")

    codex_login, claude_add, claude_login, *_ = ran
    assert (codex.stdout, claude.stdout) == (
        "codex is signed in to elevenlabs.\n",
        "claude is signed in to elevenlabs.\n",
    )
    assert codex_login[0] == str(bundled_codex_path())
    assert f"mcp_servers.elevenlabs.url={ELEVENLABS.url}" in codex_login
    assert codex_login[-3:] == ["mcp", "login", "elevenlabs"]
    assert claude_add[1:] == ["mcp", "add", "--transport", "http", "elevenlabs", ELEVENLABS.url]
    assert (claude_login[0], claude_login[1:]) == (claude_add[0], ["mcp", "login", "elevenlabs"])
    assert (left.value.reason, f"`{SIGN_IN} claude`" in str(left.value)) == ("mcp-not-signed-in", True)


@pytest.mark.usefixtures("models")
def test_the_models_are_those_of_the_installed_agent_providers_with_the_first_one_s_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed(monkeypatch, "claude")
    claude_only = lib.list_intelligence_models()
    installed(monkeypatch)
    nothing = runner.invoke(app, ["list-intelligence-models"])
    installed(monkeypatch, *AGENT_PROVIDERS)
    every = IntelligenceModels.model_validate_json(runner.invoke(app, ["list-intelligence-models", "--json"]).stdout)

    assert claude_only.models == [READS]
    assert claude_only.default.model_dump() == {
        "agent_provider": "claude",
        "model": "reads-1",
        "reasoning_effort": "high",
    }
    assert nothing.stdout.splitlines() == [
        "Default: --agent-provider codex --model hears-1 --reasoning-effort max",
        "",
        "No agent provider is installed, so no models are listed.",
    ]
    assert every.models == [HEARS, READS]
    assert every.default_reasoning_efforts == {"codex": "max", "claude": "high"}
    assert every.describe().splitlines() == [
        "Default: --agent-provider codex --model hears-1 --reasoning-effort max",
        "",
        "- codex hears-1 (Hears 1): low, max; hearing",
        "- claude reads-1 (Reads 1): low, high",
    ]


@pytest.mark.usefixtures("models")
def test_a_capability_runs_with_the_agent_provider_s_default_model_and_effort_unless_it_names_ones_the_model_takes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed(monkeypatch, *AGENT_PROVIDERS)
    injected = interface.resolve_intelligence("codex")

    codex = select_intelligence(None, None, None, None)
    claude = select_intelligence(None, "claude", None, None)
    picked = select_intelligence(injected, "codex", HEARS.id, "low")

    assert (codex[0].implementation.split()[0], codex[1:]) == ("openai-codex", (HEARS.id, "max"))
    assert (claude[0].implementation.split()[0], claude[1:]) == ("claude-agent-sdk", (READS.id, "high"))
    assert picked == (injected, HEARS.id, "low")
    with pytest.raises(AudioProductionError, match=r"not a reasoning effort hears-1 takes"):
        select_intelligence(None, "codex", HEARS.id, "high")
    with pytest.raises(AudioProductionError, match=r"Pass one of: low, high\."):
        select_intelligence(None, "claude", None, "max")
