"""The tool a model that hears listens to a workspace's audio with: an MCP server of the agent's own, over stdio.

A model hears only audio a tool returns as audio content, never a file it reads.
"""

from pathlib import Path
import sys
import tempfile

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.utilities.types import Audio

from audio_production.capabilities.produce_audio.storage.files import located
from audio_production.intelligence.schemas import McpServer
from audio_production.schemas import AGENT_PROVIDERS, INTELLIGENCE_MODELS, AgentProvider
from audio_production.shared.audio import ffmpeg
from audio_production.shared.audio.store import audio_named, found
from audio_production.shared.runs.references import is_copy

SERVER = "listen"
# How much of a file the model is played, so a long one does not fill its context.
LISTEN_SECONDS = 60


def hears(agent_provider: AgentProvider | None, model: str) -> bool:
    """Whether the model hears audio a tool returns, which only the models the tool lists are known to."""
    provider = agent_provider or AGENT_PROVIDERS[0]
    return any(each.hearing for each in INTELLIGENCE_MODELS if each.agent_provider == provider and each.id == model)


def server(workspace: Path) -> McpServer:
    """The server as an agent starts it, for the audio of `workspace`."""
    # Isolated, so nothing in the workspace the agent works in is imported in place of the tool.
    return McpServer(name=SERVER, command=[sys.executable, "-I", "-m", __name__, str(workspace)])


def heard(name: str, workspace: Path) -> bytes:
    """The audio file `name` of the workspace, or the reference at that path, as a small MP3, which is what the model is
    played."""
    source = _source(name, workspace)
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / "heard.mp3"
        ffmpeg.write_small_mp3(source, output, LISTEN_SECONDS)
        return output.read_bytes()


def _source(name: str, workspace: Path) -> Path:
    place = located(workspace)
    path = Path(name).resolve()
    if is_copy(path, place.folder) and path.is_file():
        return path
    return place.root / audio_named(name, found(place.root, place.data).names, place.root)


def main() -> int:
    workspace = Path(sys.argv[1])
    served = MCPServer(SERVER)

    @served.tool()
    def listen(name: str) -> Audio:
        """Play an audio file of the workspace to you, so you hear it. `name` is its path in .audio-production, as
        `audio-production list-audio` prints it, or the whole path of a reference the user attached. A file longer than a
        minute is played for its first minute."""
        return Audio(data=heard(name, workspace), format="mpeg")

    served.run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
