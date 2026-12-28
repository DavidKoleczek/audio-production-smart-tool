"""The MCP adapter on the wire, spoken to over stdio the way Claude Code and MCP Apps hosts speak to it."""

from collections.abc import Callable, Iterator
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
from typing import Any

from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID
import pytest

from audio_production.capabilities.app.tools import AUDIO_FILE, REFERENCE_FILE, VIEW_URI, VOICE_PREVIEW
from audio_production.capabilities.app.view_tools import VIEW_TOOLS
from audio_production.schemas import AUDIO_FOLDER

pytestmark = pytest.mark.mcp_process

TIMEOUT_SECONDS = 10
# What Claude Code 2.1 asks for in `initialize`.
PROTOCOL_VERSION = "2025-11-25"
MCP_APPS_HOST = {"extensions": {EXTENSION_ID: {"mimeTypes": [APP_MIME_TYPE]}}}
VIEW_TOOL_NAMES = [each.tool.name for each in VIEW_TOOLS]


class Wire:
    """One `audio-production mcp` process, spoken to in newline-delimited JSON-RPC on the initialize handshake."""

    def __init__(self, cwd: Path) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", "audio_production.cli", "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=cwd,
        )
        self.messages: queue.Queue[dict[str, Any]] = queue.Queue()
        self.next_id = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.messages.put(json.loads(line))

    def send(self, message: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def receive(self, matches: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
        while True:
            message = self.messages.get(timeout=TIMEOUT_SECONDS)
            if matches(message):
                return message

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.next_id += 1
        request_id = self.next_id
        self.send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        return self.receive(lambda message: message.get("id") == request_id and "method" not in message)["result"]

    def initialize(self, capabilities: dict[str, Any] | None = None) -> dict[str, Any]:
        result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": capabilities or {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        )
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def close(self) -> int:
        assert self.process.stdin is not None
        self.process.stdin.close()
        return self.process.wait(timeout=TIMEOUT_SECONDS)


@pytest.fixture
def wire(tmp_path: Path) -> Iterator[Wire]:
    server = Wire(tmp_path)
    yield server
    if server.process.poll() is None:
        server.process.kill()


def text_of(result: dict[str, Any]) -> str:
    return "\n".join(block["text"] for block in result["content"])


def test_a_client_without_mcp_apps_gets_open_app_and_a_url_and_the_server_exits_when_left(wire: Wire) -> None:
    initialized = wire.initialize()
    tools = {tool["name"]: tool for tool in wire.request("tools/list", {})["tools"]}
    resources = wire.request("resources/list", {})["resources"]
    templates = wire.request("resources/templates/list", {})["resourceTemplates"]
    opened = text_of(wire.call_tool("open_app", {}))
    unknown = wire.call_tool("draw", {})

    assert set(tools) == {"open_app"}
    assert tools["open_app"]["_meta"] == {"ui": {"resourceUri": VIEW_URI}}
    assert initialized["instructions"]
    assert (resources, templates) == ([], [])
    assert "http://127.0.0.1:" in opened
    assert (unknown["isError"], unknown["structuredContent"]) == (True, {"reason": "no-such-tool"})
    assert wire.close() == 0


def test_an_mcp_apps_host_gets_the_view_and_the_tools_it_calls_on_the_workspace_the_server_started_in(
    wire: Wire, tmp_path: Path
) -> None:
    wire.initialize(MCP_APPS_HOST)
    tools = {tool["name"]: tool for tool in wire.request("tools/list", {})["tools"]}
    resources = wire.request("resources/list", {})["resources"]
    templates = wire.request("resources/templates/list", {})["resourceTemplates"]
    listed = wire.call_tool("list_audio", {})["structuredContent"]
    opened = text_of(wire.call_tool("open_app", {}))

    assert set(tools) == {"open_app", *VIEW_TOOL_NAMES}
    assert all(tools[name]["_meta"]["ui"]["visibility"] == ["app"] for name in VIEW_TOOL_NAMES)
    assert [resource["uri"] for resource in resources] == [VIEW_URI]
    assert [template["uriTemplate"] for template in templates] == [
        AUDIO_FILE.uri_template,
        REFERENCE_FILE.uri_template,
        VOICE_PREVIEW.uri_template,
    ]
    assert (listed["workspace"], listed["directory"]) == (str(tmp_path), str(tmp_path / AUDIO_FOLDER))
    assert "http://127.0.0.1:" in opened
