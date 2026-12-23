"""ElevenLabs's hosted MCP server, the one way the tool reaches ElevenLabs. Each agent provider signs in to it once."""

from audio_production.intelligence.schemas import McpServer

ELEVENLABS = McpServer(
    name="elevenlabs",
    url="https://api.elevenlabs.io/v1/mcp",
    # What code calls to make a sound effect: the flow, a node for each sound, its runs, and the account's credits.
    enabled_tools=[
        "creative_create_flow",
        "creative_get_flow",
        "creative_get_flow_node",
        "creative_add_flow_node",
        "creative_update_node",
        "creative_duplicate_flow_nodes",
        "creative_delete_flow_nodes",
        "creative_run_flow_nodes",
        "creative_get_flow_run_status",
        "account_get_usage",
    ],
)
# As an agent gets it: connected, with no tool to see. The agent makes sounds only with the tool's own command, whatever
# server of this name the person set up for the agent provider, and a run that is not signed in fails as it starts.
HIDDEN_ELEVENLABS = ELEVENLABS.model_copy(update={"enabled_tools": []})
