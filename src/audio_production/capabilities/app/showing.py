"""What one app shows while it runs: its workspace, which the person switches, and what its tools work with."""

from collections.abc import Awaitable, Callable, Coroutine
import contextlib
from dataclasses import dataclass
from pathlib import Path
import threading
from typing import Any, NamedTuple

from mcp.types import BlobResourceContents

from audio_production.capabilities.app.hotkeys import RecordingHotkeys
from audio_production.capabilities.app.recordings import Recordings
from audio_production.capabilities.app.references import offered
from audio_production.capabilities.app.resources import (
    read_audio_resource,
    read_reference_resource,
    read_voice_preview_resource,
)
from audio_production.capabilities.app.settings import read_app_settings
from audio_production.capabilities.app.tabs import show_recording
from audio_production.capabilities.app.windows_app import WindowsAppAddress
from audio_production.capabilities.app.workspaces import (
    forget_workspace,
    last_workspace,
    read_app_workspaces,
    record_workspace,
)
from audio_production.schemas import (
    AgentProvider,
    AgentProviders,
    AppWorkspaces,
    AudioActivity,
    AudioCreated,
    AudioImports,
    AudioListing,
    AudioMove,
    AudioProductionError,
    AudioProviders,
    AudioRelinking,
    AudioView,
    ElevenLabsKeyStatus,
    HotkeyAction,
    IntelligenceModels,
    RecordingSource,
    Voices,
)
from audio_production.shared.audio.store import directories, resolve_workspace
from audio_production.shared.runs.runs import Run

HOTKEY_SOURCES: dict[HotkeyAction, RecordingSource] = {
    "record_computer": "computer",
    "record_microphone": "microphone",
}


class Shown(NamedTuple):
    """The workspace a call works in to its end, with its data directory."""

    workspace: Path
    data: Path


@dataclass(frozen=True)
class Chat:
    """The capabilities the app's chat works with: those that start, talk to, stop, name, and read the agents that
    make sounds, the ones that make a sound effect with no agent, those that list what the agents run on, and the one
    that signs an agent provider in to ElevenLabs."""

    produce_audio: Callable[..., Awaitable[Run]]
    create_elevenlabs_sfx: Callable[..., Coroutine[Any, Any, AudioCreated]]
    create_chatgpt_sfx: Callable[..., Coroutine[Any, Any, AudioCreated]]
    create_elevenlabs_speech: Callable[..., Coroutine[Any, Any, AudioCreated]]
    list_voices: Callable[[], Voices]
    steer_audio: Callable[..., None]
    cancel_audio: Callable[..., None]
    rename_chat: Callable[[str, str, Path], str]
    read_audio_activity: Callable[[Path, str | None], AudioActivity]
    used_references: Callable[[Path], list[Path]]
    list_intelligence_models: Callable[[], IntelligenceModels]
    list_agent_providers: Callable[[], AgentProviders]
    list_audio_providers: Callable[[], AudioProviders]
    sign_in_in_window: Callable[[AgentProvider], None]


@dataclass(frozen=True)
class Files:
    """The capabilities the app's file list works with, and the windows it asks the person in and shows them files in."""

    move_audio: Callable[[str, str, Path, bool], AudioMove]
    copy_audio: Callable[[str, str, Path, bool], AudioMove]
    delete_audio: Callable[[str, Path], None]
    create_folder: Callable[[str, Path, bool], str]
    move_folder: Callable[[str, str, Path, bool], AudioMove]
    delete_folder: Callable[[str, Path], list[str]]
    import_audio: Callable[[list[Path], str | None, Path], AudioImports]
    relink_audio: Callable[[list[str] | None, Path], AudioRelinking]
    choose_files: Callable[[Path, str, str], list[Path]]
    show_in_file_manager: Callable[[Path], None]


@dataclass(frozen=True)
class Key:
    """The capabilities the app's settings work with the ElevenLabs API key through, and the window the person types it
    in."""

    status: Callable[[], ElevenLabsKeyStatus]
    save: Callable[[str], None]
    clear: Callable[[], None]
    ask_secret: Callable[[str, str, str], str | None]


class Showing:
    """The workspace an app shows, and what goes with it: the last listing its view was given, the capabilities its
    tools call, and where its settings and the workspaces opened in it are kept.

    Every surface of one app shares it, so the browser host page and the agent's session show the same workspace.
    The capabilities are passed in, so this stays a surface.
    """

    def __init__(
        self,
        workspace: Path | None,
        list_audio: Callable[[Path], AudioListing],
        view_audio: Callable[[str, int, Path, str | None], AudioView],
        choose_folder: Callable[[Path, str, str, bool], Path | None],
        files: Files,
        chat: Chat,
        recordings: Recordings,
        key: Key,
        settings_path: Path,
        workspaces_path: Path,
        windows_app: WindowsAppAddress | None,
    ) -> None:
        # None until one is picked, when none was given and none opened before is still a folder.
        self.workspace = resolve_workspace(workspace) if workspace is not None else last_workspace(workspaces_path)
        self.view_audio = view_audio
        self.choose_folder = choose_folder
        self.files = files
        self.chat = chat
        self.recordings = recordings
        self.key = key
        self.settings_path = settings_path
        self.workspaces_path = workspaces_path
        # Where the Windows app that started this process listens; None when something else started it.
        self.windows_app = windows_app
        self.hotkeys = RecordingHotkeys(self.press, settings_path)
        self._list = list_audio
        # The last listing the view was given, which the files it then reads are checked against while the app shows
        # its workspace.
        self._listing: AudioListing | None = None
        # The files that sounds moved outside the tool were last looked for among, and the likely ones that left.
        self._looked: tuple[Path, list[tuple[str, int]]] | None = None
        self.likely: list[AudioMove] = []
        # The files chosen to attach in the file dialog since the app started, from anywhere on this machine.
        self.chosen: set[Path] = set()
        # Preview URLs of the user's ElevenLabs voices last listed, by voice ID, so previews never take a client URL.
        self._voice_previews: dict[str, str] = {}
        self._lock = threading.Lock()
        # Held while a folder dialog is showing, so a second click does not show another.
        self._asking = threading.Lock()

    def for_call(self, sent: str | None) -> Path | None:
        """The workspace the app shows as a call arrives, which the call works in to its end, refusing a call sent for
        another, as one on its way while the app switched."""
        current = self.workspace
        if sent is not None and (current is None or Path(sent) != current):
            raise AudioProductionError(
                f"The app now shows {current or 'no workspace'}, so this call, sent for {sent}, was not made. Read "
                "`read_app_workspaces`, and call again for the workspace it shows.",
                "workspace-changed",
            )
        return current

    def switch(self, workspace: Path) -> None:
        """Show the audio in `workspace`, or in the workspace of the audio directory it names."""
        # Listed first, so a path the app cannot show is refused before the app switches to it.
        self.workspace = self._list(workspace).workspace
        # The last workspace's listing names none of this one's audio.
        self._listing = None

    def record(self) -> None:
        """Keep the workspace the app shows as the one opened last, for the next app to open on and to offer."""
        workspace = self.workspace
        if workspace is None:
            return
        # Losing it costs only an entry in what the app offers to switch to, so an app that cannot keep it still opens.
        with self._lock, contextlib.suppress(OSError):
            record_workspace(workspace, self.workspaces_path)

    def workspaces(self) -> AppWorkspaces:
        return read_app_workspaces(self.workspace, self.workspaces_path)

    def forget(self, workspace: Path) -> AppWorkspaces:
        try:
            with self._lock:
                forget_workspace(workspace.resolve(), self.workspaces_path)
        except OSError as error:
            raise AudioProductionError(
                f"Could not forget {workspace} in {self.workspaces_path}: {error}. Check that the folder can be "
                "written."
            ) from None
        return self.workspaces()

    def list_audio(self, shown: Shown) -> AudioListing:
        listing = self._list(shown.workspace)
        if self._looked != _files_of(listing):
            # Kept before looking, so a listing asked for meanwhile does not look again.
            self._looked = _files_of(listing)
            # The audio lists as it is when what is kept for it cannot be read or written.
            with contextlib.suppress(AudioProductionError, OSError):
                self.likely = self.files.relink_audio(None, shown.workspace).likely
        # A listing that took long enough for the app to switch workspace is not the one to read files by.
        if shown.workspace == self.workspace:
            self._listing = listing
        return listing

    def audio_resource(self, uri: str, current: Path | None) -> BlobResourceContents:
        """The audio the view asked for at `uri`, of the workspace `current`."""
        shown = shown_for(current)
        listing = self._listing
        if listing is not None and listing.workspace == shown.workspace:
            try:
                return read_audio_resource(uri, listing)
            except AudioProductionError:
                # The file may be newer than that listing.
                pass
        return read_audio_resource(uri, self.list_audio(shown))

    def reference_resource(self, uri: str, current: Path | None) -> BlobResourceContents:
        """The audio the view asked for at `uri`, of a file the app offers to attach in the workspace `current`."""
        workspace = shown_for(current).workspace
        return read_reference_resource(uri, lambda path: offered(path, self.chosen, workspace))

    def list_voices(self) -> Voices:
        """The user's ElevenLabs voices, caching their preview URLs for `voice_preview_resource`."""
        listed = self.chat.list_voices()
        with self._lock:
            self._voice_previews = {voice.id: voice.preview_url for voice in listed.voices if voice.preview_url}
        return listed

    def voice_preview_resource(self, uri: str) -> BlobResourceContents:
        """The preview clip of one of the user's ElevenLabs voices at `uri`."""

        def url_of(voice_id: str) -> str | None:
            with self._lock:
                found = self._voice_previews.get(voice_id)
            if found is not None:
                return found
            self.list_voices()
            with self._lock:
                return self._voice_previews.get(voice_id)

        return read_voice_preview_resource(uri, url_of)

    def press(self, action: HotkeyAction) -> None:
        """Do what a hotkey is for: record into the workspace shown, unless that is being recorded, or stop."""
        try:
            source = HOTKEY_SOURCES.get(action)
            if source is None:
                self.recordings.stop_going()
            elif not self.recordings.going(source):
                workspace = shown_for(self.workspace).workspace
                device = read_app_settings(self.settings_path).recording_device if source == "microphone" else None
                recording = self.recordings.start(source, device.id if device else None, workspace)
                show_recording(recording.name, workspace)
        except Exception as error:  # the next press still works, and the app says what went wrong
            self.recordings.hotkey_failed(error)

    def in_dialog[Chosen](self, ask: Callable[[], Chosen]) -> Chosen:
        """What the person answered in the window `ask` shows, one window at a time."""
        if not self._asking.acquire(blocking=False):
            raise AudioProductionError(
                "A window asking for something is already open. Answer it first; it may be behind another window.",
                "dialog-open",
            )
        try:
            return ask()
        finally:
            self._asking.release()


def _files_of(listing: AudioListing) -> tuple[Path, list[tuple[str, int]]]:
    return listing.workspace, [(audio.name, audio.size_bytes) for audio in listing.audio]


def shown_for(workspace: Path | None) -> Shown:
    """The workspace a call needs, with its data directory, refusing a call that needs one before one is picked, or
    once its folder is gone, which a write there would make again, empty."""
    if workspace is None:
        raise AudioProductionError(
            "The app shows no workspace yet. Pick one in it, or open it with `workspace` naming the project's "
            "top-level directory.",
            "no-workspace",
        )
    if not workspace.is_dir():
        raise AudioProductionError(
            f"The workspace {workspace} is no longer a folder. Pick another in the app, or open it with `workspace`.",
            "no-such-workspace",
        )
    return Shown(workspace, directories(workspace)[1])
