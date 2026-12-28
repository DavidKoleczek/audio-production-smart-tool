import asyncio
import base64
from collections.abc import Callable, Iterator
import ctypes
import dataclasses
import os
from pathlib import Path
import queue
import re
import sys
import time
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from conftest import MemoryKeyring, SystemHotkeys, tone
from fake_sfx import FLOW, FakeSfxRun, fake_elevenlabs, hangs, makes_a_door_slam, waits_for_a_message
from fake_speech import ADA, HARBOR, fake_speech
from mcp import Client, MCPError
from mcp.types import BlobResourceContents, TextContent, TextResourceContents
import pytest
from typer.testing import CliRunner

from audio_production import lib
from audio_production.capabilities.app import hotkeys, resources, uploads
from audio_production.capabilities.app import references as app_references
from audio_production.capabilities.app import server as server_module
from audio_production.capabilities.app import settings as app_settings
from audio_production.capabilities.app.tools import (
    AUDIO_FILE_PREFIX,
    REFERENCE_PREFIX,
    VIEW_META,
    VIEW_URI,
    VOICE_PREVIEW_PREFIX,
)
from audio_production.capabilities.produce_audio.storage.files import FOLDER
from audio_production.cli import app as cli
from audio_production.schemas import (
    AUDIO_FOLDER,
    SFX_MODELS,
    AppAudio,
    AppHotkeys,
    AppLayout,
    AppRecording,
    AppRecordings,
    AppSettings,
    AppSfxPicks,
    AppSpeechPicks,
    AppState,
    AppTab,
    AppTabs,
    AppWorkspaces,
    AudioActivity,
    AudioCreated,
    AudioImports,
    AudioListing,
    AudioProductionError,
    AudioProviders,
    AudioProviderSignIn,
    AudioProviderStatus,
    AudioView,
    DialogSize,
    HotkeyProblems,
    Hotkeys,
    IntelligenceModels,
    PaneLayout,
    RecentWorkspace,
    RecordedAudio,
    RecordingDevice,
    RecordingDevices,
    RecordingProgress,
    RecordingSource,
    ReferenceSorts,
    SavedTrack,
    SpeechTagGroup,
    Voices,
)
from audio_production.shared.audio.store import DATA_FOLDER
from audio_production.shared.audio.tracks import RecordingTracks, Track, write_index
from audio_production.shared.elevenlabs import ELEVENLABS
from audio_production.shared.runs import references as run_references
from audio_production.shared.runs import store
from audio_production.shared.runs.runs import Run

TIMEOUT_SECONDS = 5
runner = CliRunner()


@pytest.fixture
def open_app(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Callable[..., lib.AppServer]]:
    # Pages of the test's own stand for the compiled ones, so what the server does with them is tested without Node.
    host = tmp_path / "static" / "host"
    host.mkdir(parents=True)
    (host / "index.html").write_text('<meta name="sandbox-port" content="{{sandbox_port}}">', encoding="utf-8")
    (host / "sandbox.html").write_text('<meta name="host-port" content="{{host_port}}">', encoding="utf-8")
    view = tmp_path / "static" / "mcp_app.html"
    view.write_text('<meta name="version" content="{{version}}">', encoding="utf-8")
    monkeypatch.setattr(server_module, "HOST_STATIC", host)
    monkeypatch.setattr(server_module, "VIEW", view)
    monkeypatch.setattr(resources, "PLAYBACK", tmp_path / "playback")
    opened: list[lib.AppServer] = []

    def open_with(workspace: Path | None = None) -> lib.AppServer:
        app_server = lib.app_server(workspace)
        app_server.open()
        opened.append(app_server)
        return app_server

    yield open_with
    for app_server in opened:
        app_server.close()


class FakeRecording:
    """A recording that goes on until it is stopped, or until its `error` is set."""

    def __init__(self, source: RecordingSource, device: str | None, workspace: Path) -> None:
        self.name = f"recordings/{source}.flac"
        self.source: RecordingSource = source
        self.device = device
        self.workspace = workspace
        self.error: str | None = None
        self.paused = self.stopped = False

    def progress(self) -> RecordingProgress:
        return RecordingProgress(seconds=2, paused=self.paused, peaks=[0.25, 0.5])

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    def wait(self, seconds: float | None = None) -> bool:
        return self.stopped or self.error is not None

    def stop(self) -> RecordedAudio:
        self.stopped = True
        return RecordedAudio(name=self.name, duration_seconds=2, error=self.error)


def fake_recordings(app_server: lib.AppServer, monkeypatch: pytest.MonkeyPatch) -> list[FakeRecording]:
    """Have the app make `FakeRecording`s, from any device but {gone}, and return the list they are added to."""
    made: list[FakeRecording] = []

    def record_audio(source: RecordingSource, device: str | None, workspace: Path) -> FakeRecording:
        if device == "{gone}":
            raise AudioProductionError("It is not connected.", "no-such-device")
        made.append(FakeRecording(source, device, workspace))
        return made[-1]

    monkeypatch.setattr(app_server.showing.recordings, "record_audio", record_audio)
    return made


def get(url: str, origin: str | None = None) -> tuple[int, dict[str, str], str]:
    request = Request(url, headers={"Origin": origin} if origin else {})
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read().decode("utf-8")
    except HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read().decode("utf-8")


def text_of(result: Any) -> str:
    return "\n".join(block.text for block in result.content if isinstance(block, TextContent))


async def test_the_host_page_renders_the_view_behind_a_sandbox_on_another_origin_and_only_its_own_pages_reach_mcp(
    open_app: Callable[..., lib.AppServer], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_server = open_app(tmp_path)
    app = app_server.open()
    port = int(app.url.rsplit(":", 1)[1])
    sandbox_port = re.search(r'content="(\d+)"', get(app.url)[2])
    assert sandbox_port is not None
    sandbox = f"http://127.0.0.1:{sandbox_port[1]}"
    status, headers, page = get(f"{sandbox}/sandbox.html")

    async with Client(f"{app.url}/mcp") as client:
        view = (await client.read_resource(VIEW_URI)).contents[0]
        tools = (await client.list_tools()).tools
    with pytest.raises(AudioProductionError) as held:
        lib.app_server(tmp_path).open(port)
    monkeypatch.setattr(server_module, "VIEW", tmp_path / "missing.html")
    with pytest.raises(AudioProductionError) as not_compiled:
        lib.app_view()

    assert app_server.open().url == app.url
    assert (sandbox != app.url, status) == (True, 200)
    assert (held.value.reason, not_compiled.value.reason) == ("port-held", "not-compiled")
    assert "content-security-policy" in headers
    assert str(port) in page
    assert get(f"{sandbox}/")[0] == 404
    assert get(f"{app.url}/mcp", origin="https://example.com")[0] == 403
    assert isinstance(view, TextResourceContents)
    assert lib.version() in view.text
    assert view.meta == VIEW_META
    assert [tool.name for tool in tools] == ["open_app"]


async def test_the_view_lists_views_and_plays_the_audio_of_the_app_s_workspace_and_keeps_what_was_picked_there(
    open_app: Callable[..., lib.AppServer], tmp_path: Path
) -> None:
    root = tmp_path / AUDIO_FOLDER
    step = tone(root / "foot steps" / "step.wav")
    tone(root / "theme.aiff", seconds=2)
    tone(tmp_path / "outside.wav")
    # A recording of the computer, with what one program played in it.
    recording = tone(root / "pc.flac", seconds=2)
    tracks = root / DATA_FOLDER / "tracks" / "20260101-000000-abcdef"
    track = tone(tracks / "1.flac", seconds=1, silence=1)
    index = RecordingTracks(
        recording="pc.flac",
        size_bytes=recording.stat().st_size,
        tracks=[Track(program="Edge & Co", file="1.flac", start_seconds=0, end_seconds=1)],
    )
    write_index(tracks, index)
    app_server = open_app(tmp_path)
    settings = AppSettings(
        theme="dark",
        wide=AppLayout(files=PaneLayout(open=False), chat=PaneLayout(size=420)),
        left_pane="chats",
        chat_sort="name",
        reference_sorts=ReferenceSorts(folders="latest"),
        dialogs={"references": DialogSize(width=900)},
        recording_device=RecordingDevice(id="{1}", name="Yeti"),
    )
    state = AppState(
        closed_folders=["foot steps"],
        closed_reference_folders=["foot steps"],
        closed_chats=["20260101-000000-abcdef"],
        tabs=[AppTab(id="a1", name="Footsteps", audio=["foot steps/step.wav", "theme.aiff"])],
        active="a1",
        sfx=AppSfxPicks(duration_seconds=2, takes=2, model="a-model-of-later"),
    )

    async def read(uri: str) -> BlobResourceContents:
        [contents] = (await client.read_resource(uri)).contents
        assert isinstance(contents, BlobResourceContents)
        return contents

    async with Client(f"{app_server.open().url}/mcp") as client:
        listed = await client.call_tool("list_audio", {})
        viewed = await client.call_tool("view_audio", {"name": "theme.aiff", "bins": 8})
        missing = await client.call_tool("view_audio", {"name": "gone.wav"})
        played = await client.call_tool("view_audio", {"name": "pc.flac", "bins": 2, "track": "Edge & Co"})
        program = await read(f"{AUDIO_FILE_PREFIX}pc.flac?offset=0&track=Edge%20%26%20Co")
        saved_track = await client.call_tool("save_track", {"recording": "pc.flac", "track": "Edge & Co"})
        no_track = await client.call_tool("save_track", {"recording": "theme.aiff", "track": "Edge & Co"})
        file = await read(f"{AUDIO_FILE_PREFIX}foot%20steps/step.wav")
        rest = await read(f"{AUDIO_FILE_PREFIX}foot%20steps/step.wav?offset=1000")
        converted = await read(f"{AUDIO_FILE_PREFIX}theme.aiff")
        # Put there since the view last listed the audio, as a file an agent just made is.
        tone(root / "new.wav")
        fresh = await read(f"{AUDIO_FILE_PREFIX}new.wav")
        # Nothing but the audio the listing has is read: not a file outside it, the tool's own, or another resource.
        for uri in (
            f"{AUDIO_FILE_PREFIX}../outside.wav",
            f"{AUDIO_FILE_PREFIX}{DATA_FOLDER}/.gitignore",
            "audio-production://elsewhere/step.wav",
        ):
            with pytest.raises(MCPError):
                await client.read_resource(uri)
        before = await client.call_tool("read_app_state", {})
        read_only = not (root / DATA_FOLDER / "app").exists()
        saved = await client.call_tool("save_app_state", {"state": state.model_dump(mode="json")})
        bad = await client.call_tool("save_app_state", {"state": {"tabs": [{"name": "No id"}]}})
        kept = await client.call_tool("read_app_state", {})
        await client.call_tool("save_app_settings", {"settings": settings.model_dump(mode="json")})
        bad_settings = await client.call_tool("save_app_settings", {"settings": {"wide": {"files": {"size": -1}}}})
        unknown = await client.call_tool("draw", {})
    async with Client(f"{open_app(root).open().url}/mcp") as client:
        elsewhere = await client.call_tool("read_app_settings", {})

    listing = AudioListing.model_validate(listed.structured_content)
    view = AudioView.model_validate(viewed.structured_content)
    assert (listing.workspace, listing.folders) == (tmp_path, ["foot steps"])
    assert [audio.name for audio in listing.audio] == ["foot steps/step.wav", "pc.flac", "theme.aiff"]
    assert [audio.tracks for audio in listing.audio] == [[], ["Edge & Co"], []]
    of_track = AudioView.model_validate(played.structured_content)
    assert (of_track.track, of_track.peaks) == ("Edge & Co", [pytest.approx(0.125, abs=0.01), 0])
    assert base64.b64decode(program.blob) == track.read_bytes()
    beside = SavedTrack.model_validate(saved_track.structured_content)
    assert (beside.name, beside.duration_seconds) == ("pc - Edge & Co.flac", pytest.approx(1, abs=0.01))
    assert (root / beside.name).is_file()
    assert no_track.structured_content == {"reason": "no-such-track"}
    assert (view.name, view.duration_seconds, len(view.peaks)) == ("theme.aiff", pytest.approx(2, abs=0.01), 8)
    assert missing.structured_content == {"reason": "no-such-audio"}
    assert (file.mime_type, base64.b64decode(file.blob)) == ("audio/wav", step.read_bytes())
    # A long file is read in parts, each from an offset, and every part says how long the whole is.
    assert (base64.b64decode(rest.blob), rest.meta) == (step.read_bytes()[1000:], {"size": step.stat().st_size})
    # A browser does not play AIFF, so the view is sent a FLAC made from it, which is kept to send again.
    assert (converted.mime_type, base64.b64decode(converted.blob)[:4]) == ("audio/flac", b"fLaC")
    assert [path.suffix for path in (tmp_path / "playback").iterdir()] == [".flac"]
    assert fresh.mime_type == "audio/wav"
    assert (AppState.model_validate(before.structured_content), read_only) == (AppState(), True)
    # Each save is kept at the next revision.
    state.revision = 1
    assert AppState.model_validate(saved.structured_content) == state
    assert bad.structured_content == {"reason": "bad-arguments"}
    assert AppState.model_validate(kept.structured_content) == state
    data = root / DATA_FOLDER
    assert AppState.model_validate_json(app_settings.state_path(data).read_text(encoding="utf-8")) == state
    # The data directory's .gitignore comes with it, so what the app keeps there stays out of a project's commits.
    assert (data / ".gitignore").is_file()
    assert bad_settings.structured_content == {"reason": "bad-arguments"}
    assert AppSettings.model_validate(elsewhere.structured_content) == settings
    assert app_settings.settings_path().is_file()
    assert unknown.structured_content == {"reason": "no-such-tool"}
    # A folder closed in either list stays closed under another name.
    lib.move_folder("foot steps", "steps", tmp_path)
    followed = AppState.model_validate_json(app_settings.state_path(data).read_text(encoding="utf-8"))
    assert (followed.closed_folders, followed.closed_reference_folders) == (["steps"], ["steps"])


async def test_the_app_opens_on_the_workspace_opened_last_and_the_view_switches_makes_and_forgets_workspaces(
    open_app: Callable[..., lib.AppServer], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    projects = tmp_path / "projects"
    game, film, radio = projects / "game", projects / "film", projects / "radio"
    tone(game / AUDIO_FOLDER / "step.wav")
    tone(film / AUDIO_FOLDER / "score.wav")
    (projects / "notes.txt").write_text("", encoding="utf-8")
    unopened = open_app()
    app_server = open_app(game)
    asked: list[tuple[Path, bool]] = []

    def choose_folder(directory: Path, title: str, instead: str, must_exist: bool) -> Path:
        asked.append((directory, must_exist))
        return film if must_exist else radio

    monkeypatch.setattr(app_server.showing, "choose_folder", choose_folder)

    async def workspaces(tool: str, arguments: dict[str, Any]) -> AppWorkspaces:
        return AppWorkspaces.model_validate((await client.call_tool(tool, arguments)).structured_content)

    async with Client(f"{unopened.open().url}/mcp") as client:
        nowhere = await client.call_tool("list_audio", {})
    async with Client(f"{app_server.open().url}/mcp") as client:
        started = await workspaces("read_app_workspaces", {})
        chosen = await client.call_tool("choose_app_workspace", {})
        switched = await workspaces("open_app_workspace", {"path": str(film / AUDIO_FOLDER)})
        there = await client.call_tool("list_audio", {"workspace": str(film)})
        # Sent for the workspace the app showed before it switched.
        stale = await client.call_tool("save_app_state", {"state": {}, "workspace": str(game)})
        not_a_folder = await client.call_tool("open_app_workspace", {"path": str(projects / "notes.txt")})
        named = await client.call_tool("choose_app_workspace", {"new": True})
        made = await workspaces("open_app_workspace", {"path": str(radio)})
        forgotten = await workspaces("forget_app_workspace", {"path": str(film)})
        opened = await client.call_tool("open_app", {"workspace": str(game)})
        last = lib.app_server().workspace
        game.rename(projects / "moved")
        gone = await client.call_tool("list_audio", {})
        after = await workspaces("read_app_workspaces", {})

    assert (unopened.workspace, nowhere.structured_content) == (None, {"reason": "no-workspace"})
    assert started == AppWorkspaces(current=game, recent=[RecentWorkspace(path=game, missing=False)])
    assert chosen.structured_content == {"path": str(film)}
    # Each dialog opens beside the workspace shown, and only the one for a new workspace takes a folder not there yet.
    assert asked == [(projects, True), (projects, False)]
    assert (switched.current, [recent.path for recent in switched.recent]) == (film, [film, game])
    assert [audio.name for audio in AudioListing.model_validate(there.structured_content).audio] == ["score.wav"]
    assert stale.structured_content == {"reason": "workspace-changed"}
    assert not (game / AUDIO_FOLDER / DATA_FOLDER).exists()
    assert not_a_folder.structured_content == {"reason": "no-such-workspace"}
    assert named.structured_content == {"path": str(radio)}
    assert (made.current, [recent.path for recent in made.recent]) == (radio, [radio, film, game])
    assert list(radio.iterdir()) == []
    assert [recent.path for recent in forgotten.recent] == [radio, game]
    assert film.is_dir()
    assert str(game) in text_of(opened)
    assert last == game
    assert gone.structured_content == {"reason": "no-such-workspace"}
    assert (after.current, [(recent.path, recent.missing) for recent in after.recent]) == (
        None,
        [(game, True), (radio, False)],
    )
    assert lib.app_server().workspace == radio


async def test_tabs_opened_changed_and_closed_outside_the_view_reach_it_and_its_save_of_what_it_read_before_is_refused(
    open_app: Callable[..., lib.AppServer], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    root = tmp_path / AUDIO_FOLDER
    with pytest.raises(AudioProductionError) as nothing_open:
        lib.close_tab("1")
    read_only = not root.exists()
    tone(root / "doors" / "Slam.wav")
    tone(root / "theme.wav")
    app_server = open_app(tmp_path)
    picked = AppState(tabs=[AppTab(id="1", name="Tab 1", audio=["theme.wav"])], active="1")

    async def state(tool: str, arguments: dict[str, Any]) -> AppState:
        return AppState.model_validate((await client.call_tool(tool, arguments)).structured_content)

    async with Client(f"{app_server.open().url}/mcp") as client:
        read = await state("save_app_state", {"state": picked.model_dump(mode="json")})
        slams = lib.open_tab(audio=["DOORS/slam.wav", "doors/Slam.wav"], name=" Door slams ")
        behind = lib.open_tab(focus=False)
        listed = await client.call_tool("list_audio", {})
        # The view saves what it read before the tabs were opened.
        stale = await client.call_tool("save_app_state", {"state": read.model_dump(mode="json")})
        followed = await state("read_app_state", {})
        renamed = lib.open_tab(tab=behind.id, audio=["theme.wav"], name="Theme", focus=False)
        added = runner.invoke(cli, ["open-tab", "--tab", "2", "--add", "--audio", "theme.wav", "--no-focus"]).output
        slams = lib.open_tab(tab=slams.id, audio=slams.audio)
        printed = runner.invoke(cli, ["list-tabs"]).output
        shown = runner.invoke(cli, ["open-tab", "--tab", "1"]).output
        closed = lib.close_tab("1")
        after = lib.list_tabs()
        closed_last = runner.invoke(cli, ["close-tab", "--tab", behind.id]).output
        with pytest.raises(AudioProductionError) as no_audio:
            lib.open_tab(audio=["gone.wav"])
        with pytest.raises(AudioProductionError) as no_tab:
            lib.open_tab(tab=behind.id)
        left = await state("read_app_state", {})

    assert (nothing_open.value.reason, read_only) == ("no-such-tab", True)
    assert (read.tabs, read.sfx.takes) == (picked.tabs, 1)
    # A new tab takes the first number no tab has, opens after the one shown, and is shown unless told otherwise.
    assert slams == AppTab(id="2", name="Door slams", audio=["doors/Slam.wav"])
    assert behind == AppTab(id="3", name="Tab 3", audio=[])
    assert AppAudio.model_validate(listed.structured_content).revision == 3
    assert stale.structured_content == {"reason": "state-changed"}
    assert ([tab.id for tab in followed.tabs], followed.active, followed.revision) == (["1", "2", "3"], "2", 3)
    assert renamed == AppTab(id="3", name="Theme", audio=["theme.wav"])
    assert added.strip() == "2: Door slams: doors/Slam.wav, theme.wav"
    assert "- 2: Door slams (shown): doors/Slam.wav" in printed
    assert "- 3: Theme: theme.wav" in printed
    assert shown.strip() == "1: Tab 1: theme.wav"
    # Closing the tab shown brings the one after it into view.
    assert closed == picked.tabs[0]
    assert after == AppTabs(tabs=[slams, renamed], active="2")
    assert closed_last.strip() == "3: Theme: theme.wav"
    assert (no_audio.value.reason, no_tab.value.reason) == ("no-such-audio", "no-such-tab")
    assert (left.tabs, left.active) == ([slams], "2")


async def test_the_chat_starts_agents_in_the_app_s_workspace_follows_what_they_make_and_tells_and_stops_the_one_named(
    open_app: Callable[..., lib.AppServer],
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = fake_elevenlabs(monkeypatch, tmp_path_factory.mktemp("elevenlabs"))
    monkeypatch.setattr(uploads, "UPLOADS", tmp_path / "uploads")
    app_server = open_app(tmp_path)
    door = tmp_path / "door.png"
    door.write_bytes(b"A door.")
    theme = tone(tmp_path / AUDIO_FOLDER / "music" / "theme.wav")
    files = dataclasses.replace(app_server.showing.files, choose_files=lambda directory, title, instead: [door])
    monkeypatch.setattr(app_server.showing, "files", files)
    dropped = "0123456789abcdef"
    asked: list[dict[str, Any]] = []
    signed_in = AudioProviders(
        audio_providers=[
            AudioProviderStatus(
                audio_provider="elevenlabs",
                mcp_server=str(ELEVENLABS.url),
                agent_providers=[
                    AudioProviderSignIn(
                        agent_provider="codex",
                        signed_in=False,
                        sign_in="audio-production sign-in-audio-provider",
                        problem=None,
                    )
                ],
            )
        ]
    )

    async def produce_audio(**request: Any) -> Run:
        asked.append(request)
        # The agent is faked, so its run is this process's and not one of its own.
        here: dict[str, Any] = {**request, "detach": False}
        return await lib.produce_audio(**here, intelligence=agent)

    chat = dataclasses.replace(
        app_server.showing.chat, produce_audio=produce_audio, list_audio_providers=lambda: signed_in
    )
    monkeypatch.setattr(app_server.showing, "chat", chat)

    async def start(arguments: dict[str, Any]) -> str:
        return (await client.call_tool("produce_audio", arguments)).structured_content["run_id"]

    async def ended(run_id: str) -> AudioActivity:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            while True:
                read = await client.call_tool("read_audio_activity", {})
                activity = AudioActivity.model_validate(read.structured_content)
                if any(run.id == run_id and run.status != "running" for run in activity.runs):
                    return activity
                await asyncio.sleep(0.01)

    async with Client(f"{app_server.open().url}/mcp") as client:
        sfx_models = await client.call_tool("list_sfx_models", {})
        models = await client.call_tool("list_intelligence_models", {})
        providers = await client.call_tool("list_audio_providers", {})
        agent.behavior = makes_a_door_slam
        [chosen] = (await client.call_tool("choose_references", {})).structured_content["references"]
        note = {"upload": dropped, "name": "note.txt", "offset": 0, "data": base64.b64encode(b"Oak.").decode("ascii")}
        await client.call_tool("upload_file", note)
        attached = {"references": [{"path": chosen["path"]}, {"upload": dropped}, {"path": str(theme)}]}
        refused = await client.call_tool("produce_audio", {"prompt": " ", **attached})
        # A file of this machine that the app never offered is not sent to an agent.
        note_path = {"path": str(tmp_path / "private.txt")}
        private = await client.call_tool("produce_audio", {"prompt": "A door.", "references": [note_path]})
        both = await client.call_tool(
            "produce_audio", {"prompt": "A door.", "references": [{**note_path, "upload": dropped}]}
        )
        first = await start({"prompt": "A heavy door slam.", "duration_seconds": 1, "takes": 1, **attached})
        made = await ended(first)
        used_up = await client.call_tool("produce_audio", {"prompt": "A door.", **attached})
        since = await client.call_tool("read_audio_activity", {"after": made.cursor})
        tabs = await client.call_tool("read_app_state", {})
        # With no agent, a sound is made as the person sees it, and says why when it cannot be.
        sound = {"name": "doors/slam", "prompt": "Deeper slam", "duration_seconds": None, "tab": "Door slam"}
        again = await client.call_tool("create_elevenlabs_sfx", {**sound, "loop": True, "sfx_model": SFX_MODELS[0]})
        agent.elevenlabs.limit = agent.elevenlabs.used
        poor = await client.call_tool("create_elevenlabs_sfx", sound)
        shown = await client.call_tool("read_app_state", {})
        session = made.runs[0].session_id
        agent.behavior = waits_for_a_message
        second = await start({"prompt": "Deeper.", "chat": first})
        busy = await client.call_tool("produce_audio", {"prompt": "And a knock.", "chat": first})
        agent.behavior = hangs
        beside = await start(
            {
                "prompt": "A knock.",
                "model": "gpt-6.2-sol",
                "reasoning_effort": "low",
                "audio_provider": "chatgpt",
                "duration_seconds": 31.2,
            }
        )
        await client.call_tool("upload_file", note)
        lib.move_folder("music", "score", tmp_path)
        steer = {"message": "Longer.", "run_id": second, "references": [{"upload": dropped}]}
        await client.call_tool("steer_audio", steer)
        heard = await ended(second)
        library = (await client.call_tool("read_reference_library", {})).structured_content
        await client.call_tool("rename_chat", {"name": "Door slams", "run_id": second})
        await client.call_tool("cancel_audio", {"run_id": beside})
        stopped = await ended(beside)
        over = await client.call_tool("cancel_audio", {"run_id": beside})
        bad = await client.call_tool("produce_audio", {"prompt": "A door.", "takes": 0})
        elsewhere = await client.call_tool("read_audio_activity", {"workspace": str(tmp_path / "other")})

    assert sfx_models.structured_content == {"models": list(SFX_MODELS), "default": SFX_MODELS[0]}
    assert IntelligenceModels.model_validate(models.structured_content) == lib.list_intelligence_models()
    assert AudioProviders.model_validate(providers.structured_content) == signed_in
    # A request from the chat names the app's workspace and the app, and runs in a process of its own. With no chat it
    # starts an agent in a new one.
    [_, *asked] = asked
    assert {key: asked[0][key] for key in ("workspace", "origin", "detach", "resume_session")} == {
        "workspace": tmp_path,
        "origin": "app",
        "detach": True,
        "resume_session": False,
    }
    assert (asked[0]["prompt"], asked[0]["duration_seconds"], asked[0]["takes"]) == ("A heavy door slam.", 1, 1)
    assert [(each["chat"], each["resume_session"]) for each in asked] == [
        (None, False),
        (first, True),
        (first, True),
        (None, False),
    ]
    assert asked[3]["model"] == "gpt-6.2-sol"
    assert (asked[3]["audio_provider"], asked[3]["duration_seconds"]) == ("chatgpt", 31.2)
    # The files chosen or dropped go with the request, or a message, and wait only until one that has them is not
    # refused.
    assert (chosen["name"], refused.structured_content) == ("door.png", {"reason": "invalid-request"})
    assert (private.structured_content, both.structured_content) == (
        {"reason": "not-offered"},
        {"reason": "bad-arguments"},
    )
    kept = made.runs[0].request["references"]
    assert kept == ["door.png", "note.txt", f"{AUDIO_FOLDER}/music/theme.wav"]
    runs = tmp_path / AUDIO_FOLDER / DATA_FOLDER / FOLDER
    [door_given, note_given, _] = run_references.files(store.run_folder(runs, first), kept, tmp_path)
    assert (door_given.read_bytes(), note_given.read_bytes()) == (b"A door.", b"Oak.")
    assert used_up.structured_content == {"reason": "bad-upload"}
    assert not list((tmp_path / "uploads").iterdir())
    # The view reads what the agent did, the call it made with the file saved from its take, and what it opened.
    assert ([run.status for run in made.runs], made.runs[0].origin) == (["done"], "app")
    assert [event.kind for event in made.events][:: len(made.events) - 1] == ["started", "finished"]
    [call] = made.calls
    assert (call.run_id, call.node_id, call.takes[0].files) == (first, "NODE1", ["doors/slam.mp3"])
    assert (made.flow is not None and made.flow.id, made.credits is not None and made.credits.used) == (FLOW, 260)
    assert AudioActivity.model_validate(since.structured_content).events == []
    assert [tab.name for tab in AppState.model_validate(tabs.structured_content).tabs] == ["Door slam"]
    created = AudioCreated.model_validate(again.structured_content)
    assert (created.call.run_id, created.call.prompt, created.call.model) == (None, "Deeper slam", SFX_MODELS[0])
    assert created.call.parameters.model_dump() == {"duration_seconds": None, "prompt_influence": 0.3, "loop": True}
    assert poor.structured_content == {"reason": "not-enough-credits"}
    state = AppState.model_validate(shown.structured_content)
    assert ([tab.audio for tab in state.tabs], state.making) == ([["doors/slam.mp3", "doors/slam-2.mp3"]], [])
    # A chat takes one request at a time, and another agent works beside it in a chat of its own.
    assert busy.structured_content == {"reason": "already-running"}
    told = next(event for event in heard.events if event.kind == "steered")
    assert (told.run_id, told.data["message"], told.data["origin"]) == (second, "Longer.", "app")
    assert told.data["references"] == ["note.txt"]
    # What was given is offered again, the latest first and a file given twice once, and audio by the name it has now.
    assert [(used["name"], used["audio"]) for used in library["used"]] == [
        ("note.txt", False),
        ("score/theme.wav", True),
        ("door.png", False),
    ]
    assert library["used"][0]["path"] == str(store.run_folder(runs, second) / run_references.REFERENCES / "note.txt")
    assert [(run.id, run.status, run.session_id == session) for run in heard.runs] == [
        (first, "done", True),
        (second, "done", True),
        (beside, "running", False),
    ]
    assert stopped.runs[-1].status == "cancelled"
    # A chat named by any of its runs goes by the first.
    assert (heard.chat_names, stopped.chat_names) == ({}, {first: "Door slams"})
    assert over.structured_content == {"reason": "not-running"}
    assert bad.structured_content == {"reason": "bad-arguments"}
    assert elsewhere.structured_content == {"reason": "workspace-changed"}


async def test_the_view_offers_files_to_attach_from_what_is_pinned_and_its_dialogs_open_where_the_person_last_chose(
    open_app: Callable[..., lib.AppServer], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, library = tmp_path / "game", tmp_path / "library"
    root = workspace / AUDIO_FOLDER
    workspace.mkdir()
    rain = tone(library / "weather" / "rain.aiff")
    for name in ("take 10.txt", "take 2.txt", ".hidden.txt", "node_modules/left-out.txt"):
        (library / name).parent.mkdir(exist_ok=True)
        (library / name).write_text(name, encoding="utf-8")
    for age, name in enumerate(("take 10.txt", "weather/rain.aiff", "take 2.txt")):
        os.utime(library / name, (1_700_000_000 - age, 1_700_000_000 - age))
    elsewhere = tone(tmp_path / "elsewhere.wav")
    monkeypatch.setattr(app_references, "FOLDER_ENTRIES", 2)
    app_server = open_app(workspace)
    opened: list[Path] = []
    answers: list[list[Path]] = [[], [rain], []]

    def choose_files(directory: Path, title: str, instead: str) -> list[Path]:
        opened.append(directory)
        return answers.pop(0)

    def choose_folder(directory: Path, title: str, instead: str, must_exist: bool) -> Path:
        opened.append(directory)
        return library

    monkeypatch.setattr(
        app_server.showing, "files", dataclasses.replace(app_server.showing.files, choose_files=choose_files)
    )
    monkeypatch.setattr(app_server.showing, "choose_folder", choose_folder)

    async def call(tool: str, **arguments: Any) -> Any:
        return (await client.call_tool(tool, arguments)).structured_content

    async def play(path: Path) -> BlobResourceContents:
        [contents] = (await client.read_resource(f"{REFERENCE_PREFIX}{quote(str(path), safe='')}?offset=0")).contents
        assert isinstance(contents, BlobResourceContents)
        return contents

    async with Client(f"{app_server.open().url}/mcp") as client:
        await call("choose_references")
        step = tone(root / "steps" / "step.wav")
        with pytest.raises(MCPError):
            await play(rain)
        [chosen] = (await call("choose_references"))["references"]
        played = await play(rain)
        await call("choose_references")
        folder = await call("pin_reference_folder")
        first = await call("list_reference_folder", path=folder["path"])
        rest = await call("list_reference_folder", path=folder["path"], after=first["after"])
        latest = await call("list_reference_folder", path=folder["path"], sort="latest")
        oldest = await call("list_reference_folder", path=folder["path"], sort="latest", after=latest["after"])
        bad_page = await call("list_reference_folder", path=folder["path"], after="take 2.txt")
        not_pinned = await call("list_reference_folder", path=str(tmp_path))
        for path in (step, rain):
            await call("pin_reference", path=str(path), pinned=True)
        refused = await call("pin_reference", path=str(elsewhere), pinned=True)
        with pytest.raises(MCPError):
            await play(library / ".." / "elsewhere.wav")
        with pytest.raises(MCPError):
            await play(library / "take 2.txt")
        lib.move_audio("steps/step.wav", "steps/gravel.wav", workspace)
        pinned = await call("read_reference_library")
        await call("pin_reference", path=str(rain), pinned=False)
        await call("pin_reference", path=folder["path"], pinned=False)
        left = await call("read_reference_library")

    # The dialogs open in the workspace until it has audio, then in its audio, then where the person last chose from.
    assert opened == [workspace, root, rain.parent, rain.parent]
    assert (chosen, folder) == ({"name": "rain.aiff", "path": str(rain), "audio": True}, {"path": str(library)})
    assert played.mime_type == "audio/flac"
    # A pinned folder lists its files, then those of the folders in it, a page at a time.
    assert [each["name"] for each in first["entries"]] == ["take 2.txt", "take 10.txt"]
    assert [(each["folder"], each["name"]) for each in rest["entries"]] == [("weather", "rain.aiff")]
    assert rest["entries"][0]["modified"].startswith("2023-11-14")
    # By the latest, each folder's own files are, so the first page has the latest of a folder of thousands.
    assert [each["name"] for each in latest["entries"]] == ["take 10.txt", "take 2.txt"]
    assert ([each["name"] for each in oldest["entries"]], oldest["after"]) == (["rain.aiff"], None)
    assert bad_page == {"reason": "bad-arguments"}
    assert (rest["after"], not_pinned, refused) == (None, {"reason": "missing-folder"}, {"reason": "not-offered"})
    # The workspace's audio is by its name, and stays pinned once it is renamed.
    assert [each["name"] for each in pinned["pinned"]] == ["steps/gravel.wav", "rain.aiff"]
    assert (pinned["used"], pinned["folders"]) == ([], [str(library)])
    assert ([each["name"] for each in left["pinned"]], left["folders"]) == (["steps/gravel.wav"], [])
    assert rain.is_file()


async def test_the_view_adds_renames_and_deletes_audio_and_follows_a_sound_that_is_renamed_outside_it(
    open_app: Callable[..., lib.AppServer],
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_elevenlabs(monkeypatch, tmp_path_factory.mktemp("elevenlabs"))
    monkeypatch.setattr(uploads, "UPLOADS", tmp_path / "uploads")
    workspace, root = tmp_path / "game", tmp_path / "game" / AUDIO_FOLDER
    workspace.mkdir()
    rain = tone(tmp_path / "samples" / "rain.wav")
    app_server = open_app(workspace)
    fake_recordings(app_server, monkeypatch)
    shown_there: list[Path] = []
    opened: list[Path] = []

    def choose_files(directory: Path, title: str, instead: str) -> list[Path]:
        opened.append(directory)
        return [rain, tmp_path / "gone.wav"]

    def choose_folder(directory: Path, title: str, instead: str, must_exist: bool) -> None:
        opened.append(directory)

    files = dataclasses.replace(
        app_server.showing.files, choose_files=choose_files, show_in_file_manager=shown_there.append
    )
    monkeypatch.setattr(app_server.showing, "files", files)
    monkeypatch.setattr(app_server.showing, "choose_folder", choose_folder)
    upload = "0123456789abcdef"

    async def call(tool: str, **arguments: Any) -> Any:
        return (await client.call_tool(tool, arguments)).structured_content

    async def send(offset: int, piece: bytes, name: str = "drop.wav") -> Any:
        return await call(
            "upload_file", upload=upload, name=name, offset=offset, data=base64.b64encode(piece).decode("ascii")
        )

    async with Client(f"{app_server.open().url}/mcp") as client:
        content = rain.read_bytes()
        await send(1000, content[1000:])
        await send(0, content[:1000])
        dropped = AudioImports.model_validate(await call("import_audio", upload=upload, folder="weather"))
        used_up = await call("import_audio", upload=upload)
        bad = await send(0, b"", name="../drop.wav")
        chosen = AudioImports.model_validate(await call("choose_audio", folder="weather"))
        cancelled = AudioImports.model_validate(await call("choose_audio", folders=True))
        made = await call("create_folder", name="weather")
        moved = await call("move_audio", name="weather/drop.wav", new_name="weather/rain.wav")
        copied = await call("copy_audio", name="weather/rain.wav", new_name="storm.wav")
        folder = await call("move_folder", name="weather", new_name="sky")
        recording = AppRecording.model_validate(await call("record_audio", source="microphone"))
        tone(root / recording.name)
        busy = [await call("move_audio", name=recording.name, new_name="voice.flac")]
        busy.append(await call("delete_folder", name="recordings"))
        await call("stop_recording", id=recording.id)
        voice = await call("move_audio", name=recording.name, new_name="voice.flac")
        await call("show_in_file_manager", name="sky")
        outside = await call("show_in_file_manager", name="../samples")
        await lib.create_elevenlabs_sfx(name="slam", prompt="A slam", tab="Doors", workspace=workspace)
        await call("list_audio")
        (root / "slam.mp3").rename(root / "thud.mp3")
        listed = AppAudio.model_validate(await call("list_audio"))
        state = AppState.model_validate(await call("read_app_state"))
        # Moved and changed, so only the person can say it is the sound.
        (root / "thud.mp3").unlink()
        tone(root / "sky" / "thud.mp3", seconds=2)
        unsure = AppAudio.model_validate(await call("list_audio"))
        await call("relink_audio", name="thud.mp3")
        sure = AppAudio.model_validate(await call("list_audio"))
        activity = AudioActivity.model_validate(await call("read_audio_activity"))
        await call("delete_audio", name="sky/thud.mp3")
        left = await call("delete_folder", name="sky")
        after = AppAudio.model_validate(await call("list_audio"))
        deleted = AudioActivity.model_validate(await call("read_audio_activity"))
        closed = AppState.model_validate(await call("read_app_state"))

    # A file dropped in arrives in pieces, whatever their order, and is taken once.
    assert (dropped.audio, used_up, bad) == (["weather/drop.wav"], {"reason": "bad-upload"}, {"reason": "bad-upload"})
    assert not list((tmp_path / "uploads").iterdir())
    assert (chosen.audio, [refusal.name for refusal in chosen.refused]) == (["weather/rain.wav"], ["gone.wav"])
    # The dialogs open beside the workspace, and once files were chosen, where those are.
    assert (cancelled, opened) == (AudioImports(), [workspace.parent, rain.parent])
    # A name that is taken is numbered, as a file manager does when it keeps both.
    assert [each["name"] for each in (made, moved, copied, folder, voice)] == [
        "weather (2)",
        "weather/rain (2).wav",
        "storm.wav",
        "sky",
        "voice.flac",
    ]
    assert busy == [{"reason": "being-recorded"}] * 2
    assert (shown_there, outside) == ([root / "sky"], {"reason": "no-such-audio"})
    # The listing the view asks for every second finds the sound, so its tab and its call have the name it has.
    assert "thud.mp3" in [audio.name for audio in listed.audio]
    assert [tab.audio for tab in state.tabs] == [["thud.mp3"]]
    assert [(move.name, move.new_name) for move in unsure.likely] == [("thud.mp3", "sky/thud.mp3")]
    assert (sure.likely, activity.calls[0].takes[0].files) == ([], ["sky/thud.mp3"])
    assert (left, [audio.name for audio in after.audio]) == ({"left": []}, ["storm.wav", "voice.flac"])
    assert (deleted.calls[0].takes[0].files, deleted.calls[0].takes[0].deleted) == ([], True)
    assert [tab.audio for tab in closed.tabs] == [[]]


async def test_recordings_started_in_the_app_go_on_whatever_it_shows_until_each_is_stopped_or_the_app_closes(
    open_app: Callable[..., lib.AppServer], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game, film = tmp_path / "game", tmp_path / "film"
    game.mkdir()
    film.mkdir()
    app_server = open_app(game)
    made = fake_recordings(app_server, monkeypatch)
    yeti = RecordingDevice(id="{1}", name="Yeti")
    devices = RecordingDevices(devices=[yeti], default=yeti.id)
    monkeypatch.setattr(app_server.showing.recordings, "list_recording_devices", lambda: devices)

    async def call(tool: str, arguments: dict[str, Any]) -> list[AppRecording]:
        return AppRecordings.model_validate((await client.call_tool(tool, arguments)).structured_content).recordings

    async with Client(f"{app_server.open().url}/mcp") as client:
        connected = await client.call_tool("list_recording_devices", {})
        gone = await client.call_tool("record_audio", {"source": "microphone", "device": "{gone}"})
        bad = await client.call_tool("record_audio", {"source": "radio"})
        started = await client.call_tool("record_audio", {"source": "microphone", "device": yeti.id})
        voice = AppRecording.model_validate(started.structured_content)
        await client.call_tool("record_audio", {"source": "computer"})
        await client.call_tool("open_app_workspace", {"path": str(film)})
        going = await call("read_recordings", {})
        [paused, _] = await call("pause_recording", {"id": voice.id})
        [resumed, computer] = await call("resume_recording", {"id": voice.id})
        # The microphone is unplugged, which shows until the person has seen it.
        made[0].error = "The microphone stopped."
        [ended, _] = await call("read_recordings", {})
        left = await call("stop_recording", {"id": voice.id})
        again = await client.call_tool("stop_recording", {"id": voice.id})
        await client.call_tool("record_audio", {"source": "microphone"})
        # What goes wrong as it is stopped was not seen before.
        monkeypatch.setattr(made[2], "wait", lambda seconds: False)
        made[2].error = "The disk is full."
        unsaved = await client.call_tool("stop_recording", {"id": "3"})
        last = await call("read_recordings", {})
        # One that ended by itself with nothing wrong is saved, and is not shown.
        await client.call_tool("record_audio", {"source": "microphone"})
        made[3].stopped = True
        saved = await call("read_recordings", {})
    before_close = made[1].stopped
    app_server.close()

    assert RecordingDevices.model_validate(connected.structured_content) == devices
    assert (gone.structured_content, bad.structured_content) == (
        {"reason": "no-such-device"},
        {"reason": "bad-arguments"},
    )
    assert (voice.name, voice.device, voice.workspace, voice.seconds, voice.peaks) == (
        "recordings/microphone.flac",
        yeti.id,
        game,
        2,
        [0.25, 0.5],
    )
    # Both go on in the workspace they were started in, once the app shows another.
    assert [(each.id, each.source, each.workspace, each.error) for each in going] == [
        (voice.id, "microphone", game, None),
        (computer.id, "computer", game, None),
    ]
    assert (paused.paused, resumed.paused) == (True, False)
    assert (ended.error, [each.id for each in left]) == ("The microphone stopped.", [computer.id])
    assert again.structured_content == {"reason": "not-recording"}
    assert (unsaved.structured_content, text_of(unsaved)) == ({"reason": "recording-failed"}, "The disk is full.")
    assert (made[2].workspace, [each.id for each in last]) == (film, [computer.id])
    assert [each.id for each in saved] == [computer.id]
    assert (before_close, made[1].stopped) == (False, True)


async def test_the_hotkeys_in_the_settings_record_into_the_tab_shown_and_stop_and_those_that_do_not_work_say_why(
    open_app: Callable[..., lib.AppServer],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    system_hotkeys: SystemHotkeys,
) -> None:
    monkeypatch.setattr(hotkeys, "HOLD_SECONDS", 0.05)
    press = system_hotkeys.press
    app_server = open_app(tmp_path)
    made = fake_recordings(app_server, monkeypatch)
    kept = Hotkeys()
    saving: list[AppRecordings] = []

    async def save(changed: Hotkeys, device: str = "{1}") -> None:
        settings = AppSettings(hotkeys=changed, recording_device=RecordingDevice(id=device, name="Yeti"))
        await client.call_tool("save_app_settings", {"settings": settings.model_dump(mode="json")})

    async def problems(hold: bool = False) -> HotkeyProblems:
        read = await client.call_tool("read_hotkeys", {"hold": hold})
        return AppHotkeys.model_validate(read.structured_content).problems

    async def recordings() -> AppRecordings:
        return AppRecordings.model_validate((await client.call_tool("read_recordings", {})).structured_content)

    async with Client(f"{app_server.open().url}/mcp") as client:
        await save(kept)
        fine = await problems()
        # The second press of one that records finds it going.
        pressed = [press("Ctrl+Alt+F9"), press("Ctrl+Alt+F9"), press("Ctrl+Alt+F8")]
        going = await recordings()
        tabs = lib.list_tabs(tmp_path)
        end = made[0].stop

        def stop() -> RecordedAudio:
            saving.append(app_server.showing.recordings.read())
            return end()

        monkeypatch.setattr(made[0], "stop", stop)
        press("Ctrl+Alt+F10")
        stopped = await recordings()
        await save(kept, device="{gone}")
        press("Ctrl+Alt+F9")
        failed = await recordings()

        # While the person types other keys, the ones they have do nothing. They come back by themselves.
        await problems(hold=True)
        held_off = press("Ctrl+Alt+F10")
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while not press("Ctrl+Alt+F10"):
            assert time.monotonic() < deadline
            await asyncio.sleep(0.01)
        system_hotkeys.others = {"Alt+F7"}
        await save(Hotkeys(record_computer="Ctrl+C", record_microphone="Alt+F7", stop_recording="F7"))
        refused = await problems()
        let_go, taken = press("Ctrl+Alt+F10"), press("F7")
        # The other program closes.
        system_hotkeys.others = set()
        freed = await problems()
        await save(Hotkeys(record_computer="Ctrl+Shift+R", record_microphone="Ctrl+Shift+R", stop_recording=None))
        twice = await problems()
    app_server.close()

    assert (fine, pressed) == (HotkeyProblems(), [True, True, True])
    assert [(each.source, each.device, each.workspace) for each in made] == [
        ("microphone", "{1}", tmp_path),
        ("computer", None, tmp_path),
    ]
    assert (len(going.recordings), going.hotkey_failure) == (2, None)
    assert [tab.audio for tab in tabs.tabs] == [["recordings/microphone.flac", "recordings/computer.flac"]]
    assert [[each.stopping for each in read.recordings] for read in (going, *saving)] == [[False, False], [True, False]]
    assert (stopped.recordings, [each.stopped for each in made]) == ([], [True, True])
    assert failed.hotkey_failure is not None
    assert (failed.hotkey_failure.number, failed.hotkey_failure.reason) == (1, "no-such-device")
    assert held_off is False
    assert refused == HotkeyProblems(record_computer="not-a-hotkey", record_microphone="taken")
    assert (let_go, taken) == (False, True)
    assert freed == HotkeyProblems(record_computer="not-a-hotkey")
    assert twice == HotkeyProblems(record_microphone="used-twice")
    assert press("Ctrl+Shift+R") is False


@pytest.mark.system_hotkeys
@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows gives hotkeys")
def test_windows_gives_keys_to_the_first_that_takes_them_and_sends_it_each_press_until_it_lets_go() -> None:
    assert sys.platform == "win32"
    from audio_production.capabilities.app.windows_hotkeys import WindowsListening

    # Keys no keyboard has, pressed with no modifiers, so nothing the person is doing is disturbed.
    keys = hotkeys.parsed("F24")
    assert keys is not None
    pressed: queue.Queue[str] = queue.Queue()
    first = WindowsListening({"stop_recording": keys}, pressed.put)
    second = WindowsListening({"record_computer": keys}, pressed.put)
    for released in (0, 2):
        ctypes.WinDLL("user32").keybd_event(keys.key, 0, released, 0)
    heard = pressed.get(timeout=TIMEOUT_SECONDS)
    second.close()
    first.close()
    third = WindowsListening({"record_computer": keys}, pressed.put)
    third.close()

    assert (heard, pressed.empty()) == ("stop_recording", True)
    assert (first.refused, second.refused, third.refused) == (set(), {"record_computer"}, set())


async def test_the_view_has_the_key_typed_on_the_machine_and_never_sees_it(
    open_app: Callable[..., lib.AppServer], credential_store: MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_server = open_app()
    answers: list[str | None] = [None, "sk_test_typed"]
    asking = dataclasses.replace(app_server.showing.key, ask_secret=lambda title, label, instead: answers.pop(0))
    monkeypatch.setattr(app_server.showing, "key", asking)

    async with Client(f"{app_server.open().url}/mcp") as client:
        results = [
            await client.call_tool("read_elevenlabs_key", {}),
            await client.call_tool("enter_elevenlabs_key", {}),
            await client.call_tool("enter_elevenlabs_key", {}),
        ]
        kept = list(credential_store.kept.values())
        results.append(await client.call_tool("clear_elevenlabs_key", {}))

    assert [result.structured_content for result in results] == [
        {"source": None, "saved": False},
        {"source": None, "saved": False, "entered": False},
        {"source": "saved", "saved": True, "entered": True},
        {"source": None, "saved": False},
    ]
    assert kept == ["sk_test_typed"]
    assert credential_store.kept == {}
    assert not any("sk_test" in result.model_dump_json() for result in results)


async def test_the_view_lists_and_previews_voices_makes_speech_and_sends_speech_and_draft_requests(
    open_app: Callable[..., lib.AppServer],
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = fake_elevenlabs(monkeypatch, tmp_path_factory.mktemp("elevenlabs"))
    app_server = open_app(tmp_path)
    asked: list[dict[str, Any]] = []

    async def produce_audio(**request: Any) -> Run:
        asked.append(request)
        here: dict[str, Any] = {**request, "detach": False}
        return await lib.produce_audio(**here, intelligence=agent)

    chat = dataclasses.replace(app_server.showing.chat, produce_audio=produce_audio)
    monkeypatch.setattr(app_server.showing, "chat", chat)

    async def draft_speech(fake: FakeSfxRun) -> None:
        await fake.speaks("speech/greeting", tab="Lines")
        fake.finishes("Filled in the greeting.")

    with fake_speech(monkeypatch, tmp_path_factory.mktemp("speech")) as api:
        async with Client(f"{app_server.open().url}/mcp") as client:
            listed = Voices.model_validate((await client.call_tool("list_voices", {})).structured_content)
            [preview] = (await client.read_resource(f"{VOICE_PREVIEW_PREFIX}{ADA}?offset=0")).contents
            assert isinstance(preview, BlobResourceContents)
            with pytest.raises(MCPError):
                await client.read_resource(f"{VOICE_PREVIEW_PREFIX}UNKNOWN?offset=0")

            # Direct speech generation from a form or editor, with effects and defaults=True.
            spoken = await client.call_tool(
                "create_elevenlabs_speech",
                {
                    "name": "speech/welcome",
                    "text": "[whispers] Welcome aboard.",
                    "voice": HARBOR,
                    "stability": 0.35,
                    "similarity": 0.8,
                    "language": "en",
                    "output_format": "wav_48000",
                    "filter": "old_radio",
                    "room": "hall",
                    "echo": 0.6,
                    "distance": 0.2,
                    "position": -0.5,
                    "takes": 1,
                    "tab": "Lines",
                },
            )
            created = AudioCreated.model_validate(spoken.structured_content)

            # Speech picks, kind, and custom delivery tags persist in workspace state and global settings.
            state = AppState.model_validate((await client.call_tool("read_app_state", {})).structured_content)
            state.kind = "speech"
            state.speech = AppSpeechPicks(
                voice_id=ADA, voice="Ada - Warm and Clear", stability=0.4, filter="phone", takes=2
            )
            saved_state = AppState.model_validate(
                (await client.call_tool("save_app_state", {"state": state.model_dump(mode="json")})).structured_content
            )
            saved_settings = AppSettings.model_validate(
                (
                    await client.call_tool(
                        "save_app_settings",
                        {
                            "settings": AppSettings(
                                speech_tag_groups=[
                                    SpeechTagGroup(label="Saved", tags=["radio announcer", "soft sigh"])
                                ],
                                composer_height=260,
                            ).model_dump(mode="json")
                        },
                    )
                ).structured_content
            )

            # Chat speech request with empty prompt, exact transcript, and fill-in-only mode.
            agent.behavior = draft_speech
            started = await client.call_tool(
                "produce_audio",
                {
                    "prompt": "",
                    "kind": "speech",
                    "transcript": "Good evening, everyone.",
                    "voice": ADA,
                    "clone_strength": 0.5,
                    "draft": True,
                    "takes": 2,
                },
            )
            run_id = started.structured_content["run_id"]
            async with asyncio.timeout(TIMEOUT_SECONDS):
                while True:
                    read = await client.call_tool("read_audio_activity", {})
                    activity = AudioActivity.model_validate(read.structured_content)
                    if any(run.id == run_id and run.status != "running" for run in activity.runs):
                        break
                    await asyncio.sleep(0.01)
            drafted_state = AppState.model_validate((await client.call_tool("read_app_state", {})).structured_content)

        # Without a key, list_voices reports no-api-key cleanly.
        monkeypatch.delenv("ELEVENLABS_API_KEY")
        async with Client(f"{app_server.open().url}/mcp") as client:
            no_key = await client.call_tool("list_voices", {})

    assert [voice.id for voice in listed.voices] == [HARBOR, ADA]
    assert (preview.mime_type, base64.b64decode(preview.blob)) == ("audio/mpeg", api.audio["mp3"])
    assert created.call.kind == "speech"
    assert [record.name for record in created.saved] == ["speech/welcome.wav"]
    assert created.call.speech is not None
    assert (created.call.speech.voice_id, created.call.speech.filter, created.call.speech.room) == (
        HARBOR,
        "old_radio",
        "hall",
    )
    assert (saved_state.kind, saved_state.speech.voice_id, saved_state.speech.takes) == ("speech", ADA, 2)
    assert saved_settings.speech_tag_groups == [SpeechTagGroup(label="Saved", tags=["radio announcer", "soft sigh"])]
    assert saved_settings.composer_height == 260
    assert asked[0]["kind"] == "speech"
    assert (asked[0]["transcript"], asked[0]["voice"], asked[0]["draft"]) == ("Good evening, everyone.", ADA, True)
    assert len(drafted_state.drafts) == 1
    assert (drafted_state.drafts[0].call.kind, drafted_state.drafts[0].call.prompt, drafted_state.drafts[0].takes) == (
        "speech",
        "Good evening, everyone.",
        2,
    )
    assert no_key.structured_content == {"reason": "no-api-key"}
