"""The services the tool's agents make audio with, and whether each agent provider on this machine is signed in to
them."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

from audio_production.intelligence.interface import (
    mcp_sign_in,
    mcp_signed_in,
    not_signed_in,
    resolve_agent_provider,
    sign_in_to_mcp,
)
from audio_production.schemas import (
    AGENT_PROVIDERS,
    AgentProvider,
    AudioProductionError,
    AudioProvider,
    AudioProviders,
    AudioProviderSignIn,
    AudioProviderStatus,
)
from audio_production.shared import sound
from audio_production.shared.elevenlabs import ELEVENLABS


def list_audio_providers() -> AudioProviders:
    """Check each independent connection once, including the Codex connection shared by both agents."""
    with ThreadPoolExecutor(len(AGENT_PROVIDERS) + 1) as pool:
        chatgpt = pool.submit(chatgpt_status)
        elevenlabs = list(pool.map(signed_in, AGENT_PROVIDERS))
    return AudioProviders(
        audio_providers=[
            AudioProviderStatus(
                audio_provider="elevenlabs", mcp_server=str(ELEVENLABS.url), agent_providers=elevenlabs
            ),
            AudioProviderStatus(
                audio_provider="chatgpt", mcp_server=sound.CONNECTOR, agent_providers=[chatgpt.result()]
            ),
        ]
    )


def chatgpt_status() -> AudioProviderSignIn:
    try:
        asyncio.run(sound.check())
    except AudioProductionError as error:
        problem = str(error)
    else:
        problem = None
    return AudioProviderSignIn(
        agent_provider="codex", signed_in=problem is None, sign_in="codex login", problem=problem
    )


def sign_in_audio_provider(audio_provider: AudioProvider, agent_provider: AgentProvider | None) -> AgentProvider:
    """Sign the agent provider in to the audio provider's MCP server, and return which agent provider it was."""
    if audio_provider == "chatgpt":
        with ThreadPoolExecutor(1) as pool:
            status = pool.submit(chatgpt_status).result()
        if not status.signed_in:
            raise AudioProductionError(status.problem or sound.SETUP, "mcp-not-signed-in")
        return "codex"
    provider, server = resolve_agent_provider(agent_provider), ELEVENLABS
    sign_in_to_mcp(provider, server)
    if not mcp_signed_in(provider, server):
        raise not_signed_in(provider, server)
    return provider


def signed_in(agent_provider: AgentProvider) -> AudioProviderSignIn:
    """Whether the agent provider is signed in to the audio provider's MCP server, and the command that signs it in."""
    server = ELEVENLABS
    command = mcp_sign_in(agent_provider, server)
    try:
        resolve_agent_provider(agent_provider)
        found = mcp_signed_in(agent_provider, server)
    except AudioProductionError as error:
        return AudioProviderSignIn(agent_provider=agent_provider, signed_in=False, sign_in=command, problem=str(error))
    return AudioProviderSignIn(agent_provider=agent_provider, signed_in=found, sign_in=command, problem=None)
