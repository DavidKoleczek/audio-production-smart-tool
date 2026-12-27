"""ElevenLabs hosted MCP server configuration for sound effect generation."""

from audio_production.intelligence.schemas import McpServer

ELEVENLABS = McpServer(
    name="elevenlabs",
    url="https://api.elevenlabs.io/v1/mcp",
    # It makes nothing, and only tells ElevenLabs what the agent was trying to do.
    disabled_tools=["get_more_tools"],
)
