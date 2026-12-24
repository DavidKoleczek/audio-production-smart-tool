"""What the app and the Windows app that started it have to do with each other, with a stand-in for the Windows app."""

from collections.abc import Iterator
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import threading
from typing import Any

from mcp import Client
from mcp.types import TextContent
import pytest
from test_app import fake_recordings

from audio_production import lib
from audio_production.capabilities.app import windows_app

TIMEOUT_SECONDS = 10
TOKEN = "0f1e2d3c4b5a"
STATE = {"version": "0.5.0", "update": None, "updating": False, "start_at_sign_in": False, "skill": None}
SKILL = {"agents": ["Claude Code", "Codex"], "mode": "copy"}
AGENTS = {
    "home": "C:\\Users\\me",
    "shared": "C:\\Users\\me\\.agents\\skills",
    "agents": [
        {
            "id": "claude-code",
            "name": "Claude Code",
            "folder": "C:\\Users\\me\\.claude\\skills",
            "shares": False,
            "detected": True,
        },
    ],
    "installed": [],
}
# Each tool only the Windows app can answer, with what it is sent, what the Windows app is asked, and what it answers.
ASKED: list[tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]] = [
    (
        "change_windows_app",
        {"start_at_sign_in": True},
        {"do": "set", "start_at_sign_in": True},
        {**STATE, "start_at_sign_in": True},
    ),
    # A setting that is not given is not sent, so the Windows app leaves it as it is.
    ("change_windows_app", {}, {"do": "set"}, STATE),
    ("check_for_update", {}, {"do": "check_for_update"}, {**STATE, "update": "0.6.0"}),
    ("install_update", {}, {"do": "install_update"}, {**STATE, "update": "0.6.0", "updating": True}),
    (
        "install_agent_provider",
        {"agent_provider": "claude"},
        {"do": "install_agent_provider", "agent_provider": "claude"},
        STATE,
    ),
    (
        "install_skill",
        {"agents": ["claude-code"], "mode": "copy"},
        {"do": "install_skill", "agents": ["claude-code"], "mode": "copy"},
        {**STATE, "skill": SKILL},
    ),
    ("remove_skill", {}, {"do": "remove_skill"}, STATE),
    ("list_skill_agents", {}, {"do": "list_agents"}, AGENTS),
]


class StandIn:
    """Listens as the Windows app does, keeps what it was asked, and answers with `answer`."""

    def __init__(self) -> None:
        self.asked: list[dict[str, Any]] = []
        self.answer: Any = {"ok": True, "state": STATE}
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = int(self._listener.getsockname()[1])
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                connection, _ = self._listener.accept()
            except OSError:
                return
            with connection, connection.makefile("rwb") as lines:
                self.asked.append(json.loads(lines.readline()))
                answer = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
                lines.write(answer.encode() + b"\n")

    def close(self) -> None:
        self._listener.close()


@pytest.fixture
def stand_in(monkeypatch: pytest.MonkeyPatch) -> Iterator[StandIn]:
    """A stand-in for the Windows app, told to the next app server made, as the Windows app tells the one it starts."""
    app = StandIn()
    monkeypatch.setenv(windows_app.PORT_VARIABLE, str(app.port))
    monkeypatch.setenv(windows_app.TOKEN_VARIABLE, TOKEN)
    yield app
    app.close()


async def refused(client: Client, tool: str, arguments: dict[str, Any]) -> tuple[str, Any]:
    result = await client.call_tool(tool, arguments)
    assert result.is_error
    message = result.content[0]
    assert isinstance(message, TextContent)
    return message.text, (result.structured_content or {})["reason"]


async def test_the_view_reads_and_changes_the_windows_app_that_started_the_server_with_its_token(
    stand_in: StandIn,
) -> None:
    app_server = lib.app_server()
    left = {windows_app.PORT_VARIABLE, windows_app.TOKEN_VARIABLE} & set(os.environ)
    # One started any other way, as by an agent session, or told half of where it listens.
    os.environ[windows_app.PORT_VARIABLE] = str(stand_in.port)
    alone = lib.app_server()
    answers = []
    async with Client(app_server.server) as client, Client(alone.server) as other:
        read = await client.call_tool("read_windows_app", {})
        nothing = await other.call_tool("read_windows_app", {})
        for tool, arguments, _, answer in ASKED:
            stand_in.answer = {"ok": True, "agents": answer} if answer is AGENTS else {"ok": True, "state": answer}
            answers.append((await client.call_tool(tool, arguments)).structured_content)
            message, reason = await refused(other, tool, arguments)
            assert ("is not what started this server" in message, reason) == (True, "no-windows-app")

    # Nothing the server starts inherits what reaches the Windows app.
    assert left == set()
    assert read.structured_content == {"windows_app": STATE}
    assert nothing.structured_content == {"windows_app": None}
    assert answers == [answer for *_, answer in ASKED]
    assert stand_in.asked == [{"token": TOKEN, "do": "state"}, *({"token": TOKEN, **asked} for _, _, asked, _ in ASKED)]


async def test_what_keeps_the_windows_app_from_answering_is_said(stand_in: StandIn) -> None:
    async with Client(lib.app_server().server) as client:
        stand_in.answer = {"ok": False, "error": "Stop the recording first."}
        refusal = await refused(client, "install_update", {})
        unread = []
        for answer in ("", "not json", "[]", '{"ok": true}', '{"ok": true, "state": {"version": 1}}'):
            stand_in.answer = answer
            unread += [await refused(client, "read_windows_app", {}), await refused(client, "list_skill_agents", {})]
        stand_in.close()
        gone, _ = await refused(client, "check_for_update", {})

    assert refusal == ("Stop the recording first.", None)
    assert unread == [(windows_app.UNREADABLE, None)] * len(unread)
    assert "did not answer" in gone


@pytest.mark.usefixtures("stand_in")
def test_the_windows_app_is_told_of_recordings_and_stops_them_until_it_has_the_server_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_server = lib.app_server(tmp_path)
    made = fake_recordings(app_server, monkeypatch)
    reading, writing = os.pipe()
    monkeypatch.setattr(windows_app, "take_commands", lambda: os.fdopen(reading, "rb"))
    monkeypatch.setattr(windows_app, "FOLLOW_SECONDS", 0.01)
    told: queue.Queue[str] = queue.Queue()
    waiting = threading.Thread(target=app_server.wait, args=(told.put,), daemon=True)
    waiting.start()
    with os.fdopen(writing, "wb", buffering=0) as commands:
        app_server.showing.press("record_computer")
        app_server.showing.press("record_microphone")
        began = json.loads(told.get(timeout=TIMEOUT_SECONDS))
        commands.write(b"stop-recording\n")
        ended = json.loads(told.get(timeout=TIMEOUT_SECONDS))
        app_server.showing.press("record_computer")
        again = json.loads(told.get(timeout=TIMEOUT_SECONDS))
        going = waiting.is_alive()
    waiting.join(TIMEOUT_SECONDS)
    app_server.close()

    assert [began, ended, again] == [{"recording": True}, {"recording": False}, {"recording": True}]
    assert (going, waiting.is_alive(), told.empty()) == (True, False, True)
    # The last was going when the Windows app had the server end.
    assert [each.stopped for each in made] == [True, True, True]


@pytest.mark.mcp_process
@pytest.mark.usefixtures("stand_in")
def test_the_app_ends_by_itself_once_the_windows_app_closes_its_stdin(tmp_path: Path) -> None:
    command = [sys.executable, "-m", "audio_production.cli", "app", "--workspace", str(tmp_path)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert process.stdout is not None
    assert process.stdin is not None
    with process:
        url = process.stdout.readline()
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(0.5)
        process.stdin.close()
        code = process.wait(TIMEOUT_SECONDS)

    assert (url.startswith("http://127.0.0.1:"), code) == (True, 0)
