from collections.abc import Mapping
from contextlib import AbstractContextManager
from pathlib import Path

from pydantic import JsonValue

from audio_production.capabilities.agent_providers import agent_providers
from audio_production.capabilities.app import folders as app_folders
from audio_production.capabilities.app import mcp_server as app_server_module
from audio_production.capabilities.app import recordings as app_recordings
from audio_production.capabilities.app import references as app_references
from audio_production.capabilities.app import server as app_module
from audio_production.capabilities.app import settings as app_settings
from audio_production.capabilities.app import showing as app_showing
from audio_production.capabilities.app import sign_in as app_sign_in
from audio_production.capabilities.app import tabs as app_tabs
from audio_production.capabilities.app import windows_app as app_windows_app
from audio_production.capabilities.app import workspaces as app_workspaces
from audio_production.capabilities.app.mcp_server import AppServer
from audio_production.capabilities.audio_providers import audio_providers
from audio_production.capabilities.intelligence_models import intelligence_models
from audio_production.capabilities.manage_audio import files as audio_files
from audio_production.capabilities.manage_audio import folders as audio_folders
from audio_production.capabilities.manage_audio import imports as audio_imports
from audio_production.capabilities.manage_audio import manage_audio
from audio_production.capabilities.manage_audio import relink as audio_relink
from audio_production.capabilities.produce_audio import activity as audio_activity
from audio_production.capabilities.produce_audio import chats as audio_chats
from audio_production.capabilities.produce_audio import produce as audio_produce
from audio_production.capabilities.produce_audio.providers import chatgpt as sfx_chatgpt
from audio_production.capabilities.produce_audio.providers import elevenlabs as sfx_elevenlabs
from audio_production.capabilities.produce_audio.providers import elevenlabs_saving as sfx_elevenlabs_saving
from audio_production.capabilities.produce_audio.providers import elevenlabs_speech, elevenlabs_voices
from audio_production.capabilities.produce_audio.storage import records as audio_records
from audio_production.capabilities.record_audio import capturing
from audio_production.capabilities.record_audio import record_audio as record_audio_module
from audio_production.capabilities.record_audio import save_track as save_track_module
from audio_production.capabilities.speech_to_text import speech_to_text as speech_to_text_module
from audio_production.core import manifest
from audio_production.core import skill as skill_module
from audio_production.intelligence.interface import Intelligence
from audio_production.schemas import (
    DEFAULT_BINS,
    AgentProvider,
    AgentProviders,
    AppTab,
    AppTabs,
    AudioActivity,
    AudioCreated,
    AudioImports,
    AudioListing,
    AudioMove,
    AudioProvider,
    AudioProviders,
    AudioRecord,
    AudioRelinking,
    AudioView,
    ElevenLabsKeyStatus,
    IntelligenceModels,
    Manifest,
    ReasoningEffort,
    RecordingDevices,
    RecordingSource,
    RequestKind,
    SavedTrack,
    SfxModel,
    SpeechBackground,
    SpeechFilter,
    SpeechFormat,
    SpeechRoom,
    SpeechToTextProvider,
    Transcript,
    Voices,
)
from audio_production.shared import elevenlabs_key
from audio_production.shared.audio import moves as audio_moves
from audio_production.shared.audio import tracks as audio_tracks
from audio_production.shared.audio.recording import Recording
from audio_production.shared.audio.store import directories
from audio_production.shared.runs import runs
from audio_production.shared.runs.runs import Run


def list_audio(workspace: Path | None = None) -> AudioListing:
    """Every audio file in the workspace, in name order, with its size and when it was last written, and every folder.

    The workspace is the top-level directory of the user's project, the working directory when None, and its audio is
    in its `.audio-production`. A file's name is its path there, with forward slashes. No file is decoded, so a viewer
    can list a workspace over and over. A workspace with no `.audio-production` yet lists as empty.
    """
    return manage_audio.list_audio(workspace)


def view_audio(
    name: str, bins: int = DEFAULT_BINS, workspace: Path | None = None, track: str | None = None
) -> AudioView:
    """One audio file's duration, and its waveform as peaks. The file is decoded with the ffmpeg that comes with the
    tool.

    Args:
        name: The audio file's path in the workspace's audio.
        bins: How many peaks to return, each the loudest sample of one slice of the file, the slices all as long as
            each other.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.
        track: A program in the file's `tracks`, as `list_audio` returns them, to view what that program played in
            place of the whole recording. It is as long as the recording, and silent where the program was.

    Returns:
        The file's name, its duration in seconds, and in `peaks` a number from 0 to 1 for each slice, in order.
    """
    return manage_audio.view_audio(name, bins, workspace, track)


def move_audio(name: str, new_name: str, workspace: Path | None = None, numbered: bool = False) -> AudioMove:
    """Rename an audio file, or move it to another folder of the workspace's audio.

    What the tool keeps for the file goes with it: the chat and the prompt a sound was made with, its record, the tracks
    of a recording, and the tabs it is in. A take of the sound made from now on is saved under the new name, and an
    agent that made it is told of the name with its next request.

    Args:
        name: The audio file's path in the workspace's audio.
        new_name: The path to give it. It keeps its extension, which can be left out. A path that ends in a slash is a
            folder to move it into under the name it has.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.
        numbered: Take the first free one of `name (2)`, `name (3)`, and on when the name is taken, which is refused
            otherwise.

    Returns:
        The path it had and the one it has now.
    """
    with audio_files.changing(workspace):
        moved = audio_files.move_audio(name, new_name, workspace, numbered)
        _follow_move(moved, workspace)
    return moved


def copy_audio(name: str, new_name: str, workspace: Path | None = None, numbered: bool = False) -> AudioMove:
    """Copy an audio file to another path in the workspace's audio, taking the arguments of `move_audio`.

    A copy of a sound is linked to the same chat and prompt, with a record of its own, and a copy of a recording has its
    tracks. Returns the path that was copied and the copy's as `new_name`.
    """
    copied = audio_files.copy_audio(name, new_name, workspace, numbered)
    audio_records.follow_copy(copied.name, copied.new_name, workspace)
    return copied


def delete_audio(name: str, workspace: Path | None = None) -> None:
    """Move an audio file to the system's trash, the Recycle Bin on Windows, with the tracks of a recording.

    It leaves the tabs it is in and the chat that made it. The chat keeps what was said. A sound put back from the trash
    is linked to its chat again by `relink_audio`, which an open app calls itself.
    """
    with audio_files.changing(workspace):
        _follow_delete(audio_files.delete_audio(name, workspace), workspace)


def create_folder(name: str, workspace: Path | None = None, numbered: bool = False) -> str:
    """Make a folder in the workspace's audio, and any above it, and return its path there.

    A name that is taken is refused, or with `numbered` becomes the first free one of `name (2)`, `name (3)`, and on.
    """
    return audio_folders.create_folder(name, workspace, numbered)


def move_folder(name: str, new_name: str, workspace: Path | None = None, numbered: bool = False) -> AudioMove:
    """Rename a folder of the workspace's audio, or move it into another, with everything in it. What the tool keeps for
    each audio file in it goes with the file, as with `move_audio`. Returns the path it had and the one it has now."""
    with audio_files.changing(workspace):
        moved = audio_folders.move_folder(name, new_name, workspace, numbered)
        _follow_move(moved, workspace)
    return moved


def delete_folder(name: str, workspace: Path | None = None) -> list[str]:
    """Move a folder of the workspace's audio to the system's trash with the audio in it, each as `delete_audio` does.

    A file in it that is not audio is never deleted. Returns the paths of those, and the folder stays to hold them.
    """
    with audio_files.changing(workspace):
        deleted, left = audio_folders.delete_folder(name, workspace)
        _follow_delete(deleted, workspace)
    return left


def import_audio(paths: list[Path], folder: str | None = None, workspace: Path | None = None) -> AudioImports:
    """Copy audio files, and folders of them, from anywhere on the machine into the workspace's audio.

    A name that is taken becomes a numbered one, so nothing is overwritten. A folder comes in under its own name with
    the folders in it, and of its files only the audio. Any other file ffmpeg finds audio in, such as a video, comes in
    as a FLAC of that when it is named itself. What cannot come in is refused, and the rest still comes in.

    Args:
        paths: The files and the folders.
        folder: The folder of the workspace's audio to put them in; its top when None.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.

    Returns:
        The paths of the new audio files and folders, and what was refused with why.
    """
    before = {audio.name for audio in list_audio(workspace).audio}
    imports = audio_imports.import_audio(paths, folder, workspace)
    for name in imports.audio:
        # A sound that had the name and is gone has nothing to do with the file that has it now.
        if name not in before:
            audio_records.unlink(name, workspace)
    return imports


def relink_audio(likely: list[str] | None = None, workspace: Path | None = None) -> AudioRelinking:
    """Find the sounds and the recordings that were renamed or moved outside the tool, and link each to its chat, its
    record, its tracks, and its tabs again under the name it has.

    A sound is found by what its file holds, and a recording that has tracks by its size. A copy made outside the tool,
    and a sound put back from the trash, are linked to what made them too. An app calls this for the workspace it shows
    whenever its files change.

    Args:
        likely: The sounds to link to a file that only has their file name, as this returned them in `likely`.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.
    """
    _, data = directories(workspace)
    if not data.is_dir():
        return AudioRelinking()
    with audio_files.changing(workspace):
        relinking = audio_records.relink(likely, workspace)
        relinking.relinked += audio_relink.moved_recordings(workspace)
        for moved in relinking.relinked:
            _follow_move(moved, workspace)
    return relinking


def _follow_move(moved: AudioMove, workspace: Path | None) -> None:
    """Have everything kept by the name of an audio file or a folder that was moved go with it."""
    if moved.name == moved.new_name:
        return
    _, data = directories(workspace)
    audio_moves.note(data, moved.name, moved.new_name)
    audio_tracks.follow_move(data, moved.name, moved.new_name)
    audio_records.follow_move(moved.name, moved.new_name, workspace)
    app_tabs.follow_move(moved.name, moved.new_name, workspace)
    app_references.follow_move(moved.name, moved.new_name, workspace)


def _follow_delete(name: str, workspace: Path | None) -> None:
    """Let go of everything kept by the name of an audio file or a folder that was deleted."""
    _, data = directories(workspace)
    audio_moves.note(data, name, None)
    audio_records.unlink(name, workspace)
    app_tabs.follow_delete(name, workspace)


def record_audio(
    source: RecordingSource,
    name: str | None = None,
    device: str | None = None,
    duration_seconds: float | None = None,
    workspace: Path | None = None,
) -> Recording:
    """Start recording into the workspace's audio, and return the recording once it is going.

    On Windows, a recording of the computer also has a track of what each program played, in the data directory:
    `list_audio` names them, `view_audio` views one, and `save_track` saves one as a file of its own.

    It is made in a process of its own, at 48 kHz and 16 bits, and the file is in the workspace from the start. It ends
    when it is stopped, and when this process ends, and what was recorded until then is saved each time. Any number go
    on at once.

    Args:
        source: `computer` for everything the computer plays, from every program and, on Windows, on every output; on
            Linux it is what plays on the default output, and macOS has none. `microphone` for an audio input.
        name: The path in the workspace's audio to save it at, in the format its extension names, or as `.flac` when it
            has none. When None, it is in `recordings`, named after the source and numbered.
        device: The microphone to record, by its id or its name as `list_recording_devices` returns them; the system's
            default when None. Not with the source `computer`.
        duration_seconds: How long to record; until it is stopped when None.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.

    Returns:
        The recording. Its `progress()` has how much is recorded and its latest peaks, `pause()` and `resume()` leave
        out what comes between them, `wait()` waits for it to end, and `stop()` ends it and returns what was saved.
    """
    return record_audio_module.record_audio(source, name, device, duration_seconds, workspace)


def save_track(recording: str, track: str, name: str | None = None, workspace: Path | None = None) -> SavedTrack:
    """Save what one program played in a recording of the computer's audio as an audio file of its own, in the
    workspace's audio. The file goes from when the program was first heard in the recording to when it was last heard.

    Args:
        recording: The recording's path in the workspace's audio.
        track: The program, one of the recording's `tracks` as `list_audio` returns them.
        name: The path in the workspace's audio to save it at, in the format its extension names, or as `.flac` when it
            has none. When None, it is beside the recording, named after it and the program.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.
    """
    return save_track_module.save_track(recording, track, name, workspace)


def list_recording_devices() -> RecordingDevices:
    """The microphones and other audio inputs connected to this computer, and the one the system uses when none is
    picked. `RecordingDevices.describe` gives them as text."""
    return capturing.list_recording_devices()


async def speech_to_text(
    path: Path | None = None,
    audio_provider: SpeechToTextProvider = "elevenlabs",
    options: Mapping[str, JsonValue] | None = None,
) -> Transcript:
    """Transcribe an audio or video file with word-level timestamps.

    Uploads audio to the transcription provider, which bills per call. Runs deterministically without an agent.
    Requires an ElevenLabs API key; see `elevenlabs_api_key_status`.

    Args:
        path: Audio or video file path. Pass `None` when specifying a URL via `options`.
        audio_provider: Transcription provider (`elevenlabs`).
        options: Provider-specific options, such as `{"diarize": True}`. See `skill("speech-to-text")` for supported
            options.

    Returns:
        A `Transcript` with full text, word timestamps, metadata, and (when `options` are passed) the raw provider
        response.

    Raises:
        AudioProductionError: Missing or conflicting source (`bad-arguments`), missing file
            (`no-such-file`), no audio stream (`not-audio`), missing API key (`no-api-key`), network error
            (`transfer-failed`), provider rejection or unreadable response (`transcription-failed`), or timeout
            (`transcription-unfinished`).
    """
    return await speech_to_text_module.speech_to_text(path, audio_provider, options)


def elevenlabs_api_key_status() -> ElevenLabsKeyStatus:
    """Return the active ElevenLabs API key source without exposing the key.

    `ELEVENLABS_API_KEY` takes precedence over a key saved with `save_elevenlabs_api_key`.
    """
    return elevenlabs_key.status()


def save_elevenlabs_api_key(key: str) -> None:
    """Save an ElevenLabs API key to the OS credential store.

    Uses Windows Credential Manager, macOS Keychain, or Linux Secret Service. Never writes the key to disk.
    Raises `AudioProductionError` if the key is invalid (`bad-key`) or no credential store is available
    (`no-credential-store`).
    """
    elevenlabs_key.save(key)


def clear_elevenlabs_api_key() -> None:
    """Remove the saved ElevenLabs API key from the OS credential store, if present."""
    elevenlabs_key.clear()


def load_manifest() -> Manifest:
    """The tool's manifest as structured data, read from the SMART_TOOL.md shipped inside the package."""
    return manifest.load_manifest()


def skill(capability: str | None = None) -> str:
    """The tool's skill, or the named capability's own skill, wrapped so a reader knows where the tool's files are."""
    return skill_module.skill(capability)


def version() -> str:
    """The installed package's version, from its metadata."""
    return skill_module.version()


def app_server(workspace: Path | None = None) -> AppServer:
    """The app's MCP server: the tool that opens the app, the tools its view calls, and the view as an MCP App.

    Serve `AppServer.server` over any MCP transport. `AppServer.open` serves the browser host page, which renders the
    view for agents that cannot embed it and reaches the same server at its own `/mcp`. `AppServer.close` stops it.

    The app shows the audio in `AppServer.workspace`, which the person switches in the app and `open_app` can switch.
    Its chat makes sounds there with `produce_audio`, each request in a process of its own, so an agent at work
    goes on when the app closes. A recording started in it goes on when its page closes, and is ended and saved by
    `AppServer.close`. On Windows, the hotkeys in its settings record and stop in any program from `AppServer.open` on.
    How the person set up the app, such as its theme and pane sizes, is theirs in every workspace, kept in
    `app-settings.json` in their config directory, with the workspaces opened in the app, newest first, in
    `app-workspaces.json` beside it. What they last picked for a workspace's audio, and for a request from the chat,
    is kept in `app/app.json` in its data directory.

    When the Windows app started this process, the view also shows and changes what it keeps, its updates, and its
    Agent Skill, through it. Where it listens is taken out of this process's environment here, so nothing the app
    starts, such as a run's agent, can reach it. `AppServer.wait` returns once it has the app end.

    Args:
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio the app
            shows. When omitted, the one opened last that is still a folder, or none until one is picked in the app.
    """
    showing = app_showing.Showing(
        workspace,
        list_audio,
        view_audio,
        app_folders.choose_folder,
        app_showing.Files(
            move_audio,
            copy_audio,
            delete_audio,
            create_folder,
            move_folder,
            delete_folder,
            import_audio,
            relink_audio,
            app_folders.choose_files,
            app_folders.show_in_file_manager,
        ),
        app_showing.Chat(
            produce_audio,
            create_elevenlabs_sfx,
            create_chatgpt_sfx,
            create_elevenlabs_speech,
            list_voices,
            steer_audio,
            cancel_audio,
            rename_chat,
            read_audio_activity,
            audio_activity.used_references,
            list_intelligence_models,
            list_agent_providers,
            list_audio_providers,
            app_sign_in.sign_in_in_window,
        ),
        app_recordings.Recordings(record_audio, list_recording_devices, save_track),
        app_showing.Key(
            elevenlabs_api_key_status, save_elevenlabs_api_key, clear_elevenlabs_api_key, app_folders.ask_secret
        ),
        app_settings.settings_path(),
        app_workspaces.workspaces_path(),
        app_windows_app.take_address(),
    )
    return app_server_module.AppServer(skill_module.DISTRIBUTION, version(), showing)


def app_view() -> str:
    """The app's view, an MCP App: the HTML a host renders inline, and the one the browser host page renders."""
    return app_module.view()


def list_tabs(workspace: Path | None = None) -> AppTabs:
    """The tabs open in the app for the workspace's audio, in the order they show, and the one shown.

    A tab is a named set of audio files, played from one list. The tabs are kept for the workspace, in `app/app.json`
    in its data directory, whether or not an app is open on it.
    """
    return app_tabs.list_tabs(workspace)


def open_tab(
    audio: list[str] | None = None,
    name: str | None = None,
    tab: str | None = None,
    focus: bool = True,
    workspace: Path | None = None,
    add: bool = False,
) -> AppTab:
    """Open a tab in the app on some of the workspace's audio, or change a tab that is open, such as to show the
    person the audio just made.

    An app open on the workspace shows the change within a second or so, and one opened later opens on it. This opens
    no app: `app_server` does.

    Args:
        audio: The audio files for the tab, in the order they show, each by its path in the workspace's audio. With
            `tab`, they replace the files it has, and None leaves them.
        name: The tab's name. When omitted, a new tab is named `Tab` and its number, and `tab` keeps the name it has.
        tab: The id of an open tab to change, as `list_tabs` returns it. When omitted, a new tab opens after the one
            shown.
        focus: Whether the tab becomes the one shown.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.
        add: Put `audio` after the files `tab` has, in place of replacing them.

    Returns:
        The tab as kept, with its `id`.
    """
    return app_tabs.open_tab(audio, name, tab, focus, workspace, add)


def close_tab(tab: str, workspace: Path | None = None) -> AppTab:
    """Close a tab in the app, by its id as `list_tabs` returns it, and return it as it was.

    Its audio files stay where they are. When it was the one shown, the tab after it is shown, or the one before.
    """
    return app_tabs.close_tab(tab, workspace)


def list_intelligence_models() -> IntelligenceModels:
    """The AI models to pick from for a model-backed capability, and the default it runs with.

    The models are those of the installed agent providers, each with the reasoning efforts it takes and whether it
    hears audio; a capability also takes any other model its agent provider knows by name. The default reasoning effort
    is the agent provider's. `IntelligenceModels.describe` gives the listing as text.
    """
    return intelligence_models.list_intelligence_models()


def list_agent_providers() -> AgentProviders:
    """Each agent provider the model-backed capabilities run through, whether it is installed, and whether and how it
    is signed in, in `AGENT_PROVIDERS` order.

    Each installed one's runtime is started and asked, so the answer is the one a run gets. That takes a second or
    two. How it is signed in is in the runtime's own words, and never the account's email. `AgentProviders.describe`
    gives it as text.
    """
    return agent_providers.list_agent_providers()


def list_audio_providers() -> AudioProviders:
    """Each service the tool's agents make audio with, in `AUDIO_PROVIDERS` order, and whether each agent provider is
    signed in to it.

    ElevenLabs has a connection for each agent provider. ChatGPT Sound uses the Codex connection for both.
    Each runtime connects to check availability. `AudioProviders.describe` gives it as text.
    """
    return audio_providers.list_audio_providers()


def sign_in_audio_provider(
    agent_provider: AgentProvider | None = None, audio_provider: AudioProvider = "elevenlabs"
) -> AgentProvider:
    """Sign an agent provider in to a service the tool's agents make audio with, once for every workspace.

    The agent provider's own runtime signs in, in this process's terminal and the person's browser, so nothing else has
    to be installed, and this returns once they are done there.

    Args:
        agent_provider: The agent provider to sign in, the first installed one in `AGENT_PROVIDERS` order when None.
        audio_provider: `elevenlabs`. For Sound use `codex login` and enable the plugin.

    Returns:
        The agent provider that was signed in.

    Raises:
        AudioProductionError: The agent provider is not installed, or was not signed in, with reason
            `mcp-not-signed-in`.
    """
    return audio_providers.sign_in_audio_provider(audio_provider, agent_provider)


async def produce_audio(
    prompt: str = "",
    workspace: Path | None = None,
    references: list[Path] | None = None,
    sfx_model: SfxModel | None = None,
    duration_seconds: float | None = None,
    loop: bool | None = None,
    prompt_influence: float | None = None,
    takes: int | None = None,
    new_flow: bool = False,
    chat: str | None = None,
    resume_session: bool | str = True,
    agent_provider: AgentProvider | None = None,
    model: str | None = None,
    reasoning_effort: ReasoningEffort | None = None,
    timeout_seconds: float | None = None,
    origin: str | None = None,
    detach: bool = False,
    intelligence: Intelligence | None = None,
    audio_provider: AudioProvider | None = None,
    kind: RequestKind | None = None,
    transcript: str | None = None,
    voice: str | None = None,
    stability: float | None = None,
    similarity: float | None = None,
    clone_strength: float | None = None,
    language: str | None = None,
    output_format: SpeechFormat | None = None,
    filter: SpeechFilter | None = None,
    room: SpeechRoom | None = None,
    echo: float | None = None,
    background: SpeechBackground | None = None,
    distance: float | None = None,
    position: float | None = None,
    draft: bool = False,
) -> Run:
    """Make sound effects and speech with an agent. Model-backed.

    The agent has a shell in the workspace, this tool's own commands, and a skill for each kind of sound and audio
    provider. It writes each sound effect's prompt, or directs the speech, and makes the sound with the command of its
    kind, which saves it into the workspace's audio and shows it in a tab of the app. The agent is told of the tabs
    open, and picks the one with the clips the sound goes with, or names a new one. A model that hears listens to what
    it made. Any number of agents work in a workspace at once, each in a chat of its own, and a chat takes one request
    at a time. For setup see `list_audio_providers`, and for speech `elevenlabs_api_key_status`.

    What is passed for the sounds, from `sfx_model` to `takes` and from `voice` on, goes for each one the agent does not
    say otherwise for. None leaves it to the agent.

    Args:
        prompt: What the person wants, for the agent. Can be left out with a transcript.
        workspace: The top-level directory of the user's project, where the agent runs and whose `.audio-production`
            holds the audio; the working directory when None.
        references: Files of any kind for the agent to work from, such as an image, a script, or a clip. The agent
            decides how to use each. The workspace's own audio is given by its name, and any other file is copied into
            the run's folder.
        sfx_model: The ElevenLabs model each sound effect is made with, one of `SFX_MODELS`; the first of them when
            None.
        duration_seconds: How long each sound effect is, 0.5 to 30 seconds for ElevenLabs or 0.1 to 180 for ChatGPT.
        loop: Whether each sound effect loops seamlessly.
        prompt_influence: How closely each sound effect follows its prompt, from 0 to 1.
        takes: How many takes of each sound to make, from 1 to 4; 1, unless the prompt asks for more, when None.
        new_flow: Make a new flow in ElevenLabs with the workspace's next sound effect, for it and those after it. The
            workspace's first flow is made without it.
        chat: The chat to go on in, by the ID of any run in it; the last one when None.
        resume_session: True to go on in the chat's last session, so the agent remembers the conversation. When there is
            none, or it ran on another agent provider than the one named, a new session starts in the chat, and its
            agent is told what was said and made there. False starts a new session, in a new chat unless `chat` names
            one, which is how another agent starts beside one at work. An earlier session's ID goes on in that one.
        agent_provider: `codex` or `claude`; the resumed session's, else the first installed, when None.
        model: The agent provider's model; its default when None. See `list_intelligence_models`.
        reasoning_effort: The model's reasoning effort; the agent provider's default when None.
        timeout_seconds: How long the agent may work before it is stopped; None for no limit.
        origin: Who asked, such as `app`.
        detach: Run the agent in a process of its own, which goes on when the caller exits.
        intelligence: An agent to use in place of the agent provider's, such as a fake in tests. Not with `detach`.
        audio_provider: Where the sound effects are made, `elevenlabs` or `chatgpt`. Defaults to the previous request's
            in the same chat, else ElevenLabs. The agent also uses the other one when the request asks for it.
        kind: What the request is for, `sfx` or `speech`, unless it says otherwise. `chat` is for anything else, such as
            a question or work on the audio already there, and makes a sound only when the prompt asks for one. The
            agent decides when None.
        transcript: The exact words to speak. The agent can split them into several files and add [tags] for the
            delivery, and a text with other words is refused before anything is charged.
        voice: The voice of the speech, one that `list_voices` has, by its name or its ID.
        stability: As `create_elevenlabs_speech` takes it, and so are those after it, to `position`.
        draft: Have the agent fill sounds in without making them. Each command it runs keeps a form in a tab, whatever it
            passes, and it goes without ElevenLabs's own tools, so nothing is charged by ElevenLabs.

    Returns:
        The run, once it is kept. Its `events()` yields what the agent says and the tools it calls, `steer()` sends it
        a message, `cancel()` stops it, and `result()` waits for the `RunResult`. `read_audio_activity` has what it made.
    """
    return await audio_produce.produce_audio(
        prompt=prompt,
        tabs=app_tabs.list_tabs(workspace),
        audio_provider=audio_provider,
        workspace=workspace,
        references=references,
        sfx_model=sfx_model,
        duration_seconds=duration_seconds,
        loop=loop,
        prompt_influence=prompt_influence,
        takes=takes,
        new_flow=new_flow,
        chat=chat,
        resume_session=resume_session,
        agent_provider=agent_provider,
        model=model,
        reasoning_effort=reasoning_effort,
        timeout_seconds=timeout_seconds,
        origin=origin,
        detach=detach,
        intelligence=intelligence,
        kind=kind,
        transcript=transcript,
        voice=voice,
        stability=stability,
        similarity=similarity,
        clone_strength=clone_strength,
        language=language,
        output_format=output_format,
        filter=filter,
        room=room,
        echo=echo,
        background=background,
        distance=distance,
        position=position,
        draft=draft,
    )


async def create_chatgpt_sfx(
    name: str,
    prompt: str | None = None,
    duration_seconds: float | None = None,
    loop: bool | None = None,
    takes: int | None = None,
    tab: str | None = None,
    replace: bool = False,
    defaults: bool = False,
    workspace: Path | None = None,
    draft: bool = False,
) -> AudioCreated:
    """Make a WAV sound effect through the ChatGPT Sound plugin with no agent turn.

    Args:
        name: The workspace audio path, with or without .wav. An existing sound names a retake.
        prompt: What to generate. A retake keeps its prompt when omitted.
        duration_seconds: From 0.1 to 180 in tenths. Defaults to 5 for a new sound.
        loop: Ask for a seamless loop in the prompt.
        takes: From 1 to 4, each a separate Sound request.
        tab: Show the sound in this tab as it is made.
        replace: Overwrite the named file with a single take.
        defaults: Give a retake 5 seconds and no loop when those are None, in place of its own.
        workspace: The project directory, or the working directory when omitted.
        draft: Fill the sound in without making it: it is kept as a form in the tab, or in the one shown when None is
            named, and nothing is sent or charged. `call` then has the status `draft`, and nothing is saved.

    Returns:
        The call, each saved take's record and the tab when one was requested.
    """
    with app_tabs.making(tab, workspace) as shown:
        created = await sfx_chatgpt.create_chatgpt_sfx(
            name=name,
            prompt=prompt,
            duration_seconds=duration_seconds,
            loop=loop,
            takes=takes,
            replace=replace,
            defaults=defaults,
            workspace=workspace,
            tab_started=shown.begun,
            draft=draft,
            drafted=shown.drafted,
        )
        if created.call.status != "draft":
            created.tab = shown.made([record.name for record in created.saved])
    return created


async def create_elevenlabs_sfx(
    name: str,
    prompt: str | None = None,
    duration_seconds: float | None = None,
    loop: bool | None = None,
    prompt_influence: float | None = None,
    takes: int | None = None,
    sfx_model: SfxModel | None = None,
    tab: str | None = None,
    replace: bool = False,
    new_flow: bool = False,
    defaults: bool = False,
    workspace: Path | None = None,
    agent_provider: AgentProvider | None = None,
    draft: bool = False,
) -> AudioCreated:
    """Make one sound effect in ElevenLabs from a finished prompt, and save it into the workspace's audio.

    No model runs. The sound's node goes in the next place on the workspace's flow, which is made with the first
    sound. A name that has a node is a retake: the node changes to what is passed, keeps the rest, and runs again.
    Several can run at once. Needs the codex or claude extra, and that agent provider signed in to ElevenLabs: see
    `list_audio_providers`.

    A call that stops before its takes are saved is gone on with by the same call again, and not charged again.

    Args:
        name: The sound's name: the path in the workspace's audio it is saved at, with or without `.mp3`.
        prompt: What ElevenLabs makes the sound from, at most 450 characters. A retake keeps its own when None.
        duration_seconds: From 0.5 to 30. When None, a retake keeps its own and ElevenLabs picks a new sound's.
        loop: Whether the sound loops seamlessly. When None, a retake keeps its own and a new sound does not.
        prompt_influence: How closely the sound follows its prompt, from 0 to 1. When None, a retake keeps its own and
            a new sound has 0.3.
        takes: How many takes to make, from 1 to 4; 1 when None.
        sfx_model: The ElevenLabs model, one of `SFX_MODELS`; the first of them when None.
        tab: The name of a tab in the app to show the takes in, after the sound's others or else after what it has. It
            comes into view as the sound is asked for, with a player on its way for each take, and a new one opens when
            there is none. When the sound cannot be made they go, and so does the tab opened for it.
        replace: Save over the file `name` names. Otherwise a sound's takes after its first are numbered.
        new_flow: Make a new flow in ElevenLabs, for this sound and those after it.
        defaults: Give a retake ElevenLabs's default for each parameter that is None, in place of its own.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.
        agent_provider: Whose sign-in to ElevenLabs to use, `codex` or `claude`; the first installed when None.
        draft: Fill the sound in without making it: it is kept as a form in the tab, or in the one shown when None is
            named, and nothing is sent or charged. `call` then has the status `draft`, and nothing is saved.

    Returns:
        The call to ElevenLabs with its takes, the record of each take saved, the account's credits before it, and the
        tab.
    """
    with app_tabs.making(tab, workspace) as shown:
        created = await sfx_elevenlabs.create_elevenlabs_sfx(
            name=name,
            prompt=prompt,
            duration_seconds=duration_seconds,
            loop=loop,
            prompt_influence=prompt_influence,
            takes=takes,
            sfx_model=sfx_model,
            replace=replace,
            new_flow=new_flow,
            defaults=defaults,
            workspace=workspace,
            agent_provider=agent_provider,
            begun=shown.begun,
            draft=draft,
            drafted=shown.drafted,
        )
        if created.call.status != "draft":
            created.tab = shown.made([record.name for record in created.saved])
    return created


def list_voices() -> Voices:
    """The user's voices in ElevenLabs, for speech: those they made, then those they saved from its library.

    Read from ElevenLabs each time, so one made or saved there is among them at once. Its other voices are left out.
    Needs an ElevenLabs API key: see `elevenlabs_api_key_status`. `Voices.describe` gives them as text.

    Returns:
        Each voice's name, ID, description, and preview, whether it takes clone strength, how many times the usual it
        costs, and when its owner takes it out of the library, if they do.
    """
    return elevenlabs_voices.list_voices()


async def create_elevenlabs_speech(
    name: str,
    text: str | None = None,
    voice: str | None = None,
    stability: float | None = None,
    similarity: float | None = None,
    clone_strength: float | None = None,
    language: str | None = None,
    output_format: SpeechFormat | None = None,
    filter: SpeechFilter | None = None,
    room: SpeechRoom | None = None,
    echo: float | None = None,
    background: SpeechBackground | None = None,
    distance: float | None = None,
    position: float | None = None,
    takes: int | None = None,
    tab: str | None = None,
    replace: bool = False,
    defaults: bool = False,
    workspace: Path | None = None,
    draft: bool = False,
) -> AudioCreated:
    """Have a text spoken by one of the user's voices in ElevenLabs, with Eleven v4, and save it into the workspace's
    audio.

    No model of the tool's runs, and the text is sent as it is. A name that has speech is a retake: it changes to what
    is passed and keeps the rest. Several can run at once. Needs an ElevenLabs API key: see `elevenlabs_api_key_status`.

    ElevenLabs charges for each character of each take. A request that is cut off may have been charged, so it is never
    sent again on its own.

    Args:
        name: The path in the workspace's audio to save it at. Its extension can be left out, and otherwise picks the
            format.
        text: What to say, at most 100,000 characters. A [tag] such as [whispers] directs the delivery. A retake keeps
            its own when None. Refused in a run with a transcript when it is no passage of that.
        voice: One that `list_voices` has, by its name or its ID. Needed for new speech.
        stability: How even the delivery is, from 0, the most expressive, to 1. 0.5 for new speech.
        similarity: How close it keeps to the voice, from 0 to 1. 0.75 for new speech.
        clone_strength: How close it keeps to the recordings a professional voice clone was trained on, from 0 to 1.
            Only for a voice that takes it.
        language: The code of the language, one of `SPEECH_LANGUAGES`. Detected from the text for new speech.
        output_format: One of `SPEECH_FORMATS`; the first of them for new speech.
        filter: What the voice is heard through, such as `phone`.
        room: Where the voice is, such as `hall`.
        echo: How much of the room is heard, from 0 to 1. 1 for new speech.
        background: What is heard behind the voice, such as `cafe`.
        distance: How far away the voice is, from 0, close, to 1.
        position: Where the voice is from side to side, from -1, left, to 1, right.
        takes: How many takes to make, from 1 to 4; 1 when None.
        tab: The name of a tab in the app to show the takes in, as `create_elevenlabs_sfx` takes it.
        replace: Save over the file `name` names. Otherwise takes after the first are numbered.
        defaults: Give a retake the default for each setting that is None, in place of its own. It keeps its text and
            voice.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.
        draft: Fill the sound in without making it: it is kept as a form in the tab, or in the one shown when None is
            named, and nothing is sent or charged. `call` then has the status `draft`, and nothing is saved.

    Returns:
        The call to ElevenLabs with its takes, the record of each take saved, and the tab.
    """
    with app_tabs.making(tab, workspace) as shown:
        created = await elevenlabs_speech.create_elevenlabs_speech(
            name=name,
            text=text,
            voice=voice,
            stability=stability,
            similarity=similarity,
            clone_strength=clone_strength,
            language=language,
            output_format=output_format,
            filter=filter,
            room=room,
            echo=echo,
            background=background,
            distance=distance,
            position=position,
            takes=takes,
            replace=replace,
            defaults=defaults,
            workspace=workspace,
            begun=lambda name, prompt, takes, files: shown.begun(name, prompt, takes, files, "speech"),
            draft=draft,
            drafted=shown.drafted,
        )
        if created.call.status != "draft":
            created.tab = shown.made([record.name for record in created.saved])
    return created


def steer_audio(
    message: str,
    workspace: Path | None = None,
    origin: str | None = None,
    run_id: str | None = None,
    references: list[Path] | None = None,
) -> None:
    """Send a message to an agent `produce_audio` started in the workspace while it works, from any process.

    The process running the agent delivers it within a second or so, and the run's events then have a `steered`
    event. It cannot change a call already sent. `run_id` names the run, and can be None when one agent is working
    there. `references` are files for the agent to work from, as `produce_audio` takes them. Raises when the run is not
    going.
    """
    audio_chats.steer_audio(message, workspace, origin, run_id, references)


def cancel_audio(workspace: Path | None = None, run_id: str | None = None) -> None:
    """Ask the process running an agent in the workspace to stop it, which it does within a second or so.

    What the agent saved is kept, and so are the takes ElevenLabs already made. `run_id` names the run, and can be
    None when one agent is working there. Raises when the run is not going.
    """
    audio_chats.cancel_audio(workspace, run_id)


def rename_chat(name: str, run_id: str | None = None, workspace: Path | None = None) -> str:
    """Give a chat, which is a request of `produce_audio` and those that went on from it, another name.

    `run_id` names any run in the chat. Its agent can be at work. It can be None only in a command an agent of
    `produce_audio` runs, for the agent's own chat, which then keeps a name it already has. Returns the name the chat
    goes by. Raises when the workspace has no such run.
    """
    return audio_chats.rename_chat(name, run_id, workspace)


def read_audio_activity(workspace: Path | None = None, after: str | None = None) -> AudioActivity:
    """What the agents that make the workspace's sounds did, and every provider call that made one.

    Args:
        workspace: The top-level directory of the user's project; the working directory when None.
        after: The `cursor` of an earlier result, to get only the events since; None for every event.

    Returns:
        Every run, oldest first, with its status, its session, and its chat. The events, each run's together, from `started`
        to `finished` or `failed`, with an `agent` event for each thing the agent did. Each call lists its audio provider,
        prompt, parameters, takes, saved files and the run that made it. Also includes chat names, the current
        ElevenLabs flow and the last credit balance.
    """
    return audio_activity.read_audio_activity(workspace, after)


def save_sfx(
    name: str,
    take: str | None = None,
    url: str | None = None,
    replace: bool = False,
    workspace: Path | None = None,
) -> AudioRecord:
    """Save one take ElevenLabs made into the workspace's audio, and keep a record of what made it.

    The file is downloaded and decoded before it is kept, so only audio is saved. The record, with the prompt, the
    parameters, and the model the sound was made with when `create_elevenlabs_sfx` made it, is kept in
    `sfx/records/<name>.json` in the data directory, for a project to commit.

    Args:
        name: The path in the workspace's audio to save it at, ending in the take's own extension, which is `.mp3`.
        take: The take's generation id, for a take `create_elevenlabs_sfx` made in the workspace. Its link is the one
            ElevenLabs gave last. Pass this or `url`.
        url: The take's `download_url` from ElevenLabs, whole, for a take made another way. Links elsewhere are
            refused.
        replace: Save over audio that has the name, which is refused otherwise.
        workspace: The top-level directory of the user's project, whose `.audio-production` holds the audio; the working
            directory when None.
    """
    return sfx_elevenlabs_saving.save_sfx(name, take, url, replace, workspace)


def stopped_by_signals(run: Run) -> AbstractContextManager[None]:
    """While in the block, stop the run on every signal that ends this process, such as Ctrl+C or its console closing.

    For a process that waits on a run it started, so nothing the run started outlives it. Each signal's handler is put
    back after.
    """
    return runs.stopped_by_signals(run)
