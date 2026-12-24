"""ElevenLabs's hosted MCP server, the one way the tool reaches ElevenLabs. Each agent provider signs in to it once."""

from audio_production.intelligence.schemas import McpServer

ELEVENLABS = McpServer(name="elevenlabs", url="https://api.elevenlabs.io/v1/mcp")
