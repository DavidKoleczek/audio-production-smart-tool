"""The services the tool's agents make audio with, and whether each agent provider on this machine is signed in to
them."""

from concurrent.futures import ThreadPoolExecutor
from itertools import product

from audio_production.intelligence.interface import mcp_sign_in, mcp_signed_in, resolve_agent_provider
from audio_production.intelligence.schemas import McpServer
from audio_production.schemas import (
    AGENT_PROVIDERS,
    AUDIO_PROVIDERS,
    AgentProvider,
    AudioProductionError,
    AudioProvider,
    AudioProviders,
    AudioProviderSignIn,
    AudioProviderStatus,
)
from audio_production.shared.elevenlabs import ELEVENLABS

MCP_SERVERS: dict[AudioProvider, McpServer] = {"elevenlabs": ELEVENLABS}


def list_audio_providers() -> AudioProviders:
    """Each audio provider, its MCP server, and whether each agent provider is signed in to it."""
    pairs = list(product(AUDIO_PROVIDERS, AGENT_PROVIDERS))
    # Each agent provider's runtime is started and connects to the server to ask, which takes a few seconds, so they
    # are all asked at once.
    with ThreadPoolExecutor(len(pairs)) as pool:
        answers = dict(zip(pairs, pool.map(lambda pair: sign_in(*pair), pairs), strict=True))
    return AudioProviders(
        audio_providers=[
            AudioProviderStatus(
                audio_provider=audio_provider,
                mcp_server=str(MCP_SERVERS[audio_provider].url),
                agent_providers=[answers[audio_provider, agent_provider] for agent_provider in AGENT_PROVIDERS],
            )
            for audio_provider in AUDIO_PROVIDERS
        ]
    )


def sign_in(audio_provider: AudioProvider, agent_provider: AgentProvider) -> AudioProviderSignIn:
    """Whether the agent provider is signed in to the audio provider's MCP server, and the commands that sign it in."""
    server = MCP_SERVERS[audio_provider]
    commands = mcp_sign_in(agent_provider, server)
    try:
        resolve_agent_provider(agent_provider)
        signed_in = mcp_signed_in(agent_provider, server)
    except AudioProductionError as error:
        return AudioProviderSignIn(agent_provider=agent_provider, signed_in=False, sign_in=commands, problem=str(error))
    return AudioProviderSignIn(agent_provider=agent_provider, signed_in=signed_in, sign_in=commands, problem=None)
