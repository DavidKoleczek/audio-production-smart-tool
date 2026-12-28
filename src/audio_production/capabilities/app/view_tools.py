"""The tools the app's view calls.

Each row of `VIEW_TOOLS` is one tool: its name, what it takes, what it returns, and what it does. The MCP server
lists and calls the tools from the table, and `build-app.py` writes the view's TypeScript types from it, so neither
side can name a tool, an argument, or a result the other does not have.
"""

import asyncio
from collections.abc import Awaitable, Callable, Generator
import contextlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self

from mcp.types import Tool
from pydantic import BaseModel, Field, ValidationError, model_validator

from audio_production.capabilities.app import references as app_references
from audio_production.capabilities.app import uploads, windows_app
from audio_production.capabilities.app.settings import (
    read_app_settings,
    read_app_state,
    save_app_settings,
    save_app_state,
)
from audio_production.capabilities.app.showing import Showing, Shown, shown_for
from audio_production.capabilities.app.tabs import drop_gone
from audio_production.capabilities.app.tools import APP_ONLY, SHOWN
from audio_production.capabilities.app.workspaces import default_folder, make_workspace
from audio_production.schemas import (
    DEFAULT_BINS,
    SFX_MODELS,
    AgentProvider,
    AgentProviders,
    AppAudio,
    AppHotkeys,
    AppRecording,
    AppRecordings,
    AppSettings,
    AppState,
    AppWorkspaces,
    AudioActivity,
    AudioCreated,
    AudioImports,
    AudioProductionError,
    AudioProvider,
    AudioProviders,
    AudioRelinking,
    AudioView,
    ElevenLabsKeyStatus,
    FileSort,
    IntelligenceModels,
    ReasoningEffort,
    RecordingDevices,
    RecordingSource,
    ReferenceEntry,
    ReferenceFolderPage,
    ReferenceLibrary,
    RequestKind,
    SavedTrack,
    SfxModel,
    SfxParameters,
    SkillAgents,
    SkillMode,
    SpeechParameters,
    Voices,
    WindowsApp,
)

CHOOSE_WORKSPACE_TITLE = "Choose a workspace, your project's top-level folder"
NEW_WORKSPACE_TITLE = "Choose or make a folder for the new workspace"
# What to do when a dialog cannot show.
WORKSPACE_INSTEAD = "start the app on the folder instead, with `audio-production app --workspace <folder>`"
CHOOSE_AUDIO_TITLE = "Choose audio files to import"
CHOOSE_AUDIO_FOLDER_TITLE = "Choose a folder of audio to import"
AUDIO_INSTEAD = "bring the audio in with `audio-production import-audio` instead"
CHOOSE_REFERENCES_TITLE = "Choose files for the agent to work from"
PIN_FOLDER_TITLE = "Choose a folder to attach files from"
REFERENCES_INSTEAD = "drop the files on the chat instead"
KEY_TITLE = "Audio Production: ElevenLabs API key"
KEY_LABEL = "Paste your ElevenLabs API key. It is saved in this computer's credential store."
KEY_INSTEAD = "set it in the ELEVENLABS_API_KEY environment variable instead"
# What the tools for the Windows app say of themselves, which only it can answer.
FOR_WINDOWS_APP = "Fails with reason `no-windows-app` unless the Windows app started this server."
# Who a run's record says asked, for a request or a message from the chat.
ORIGIN = "app"


@dataclass(frozen=True)
class ViewTool:
    """One tool the view calls."""

    tool: Tool
    arguments: type[BaseModel]
    result: type[BaseModel]
    # Takes what the view sent, and returns the tool's result.
    call: Callable[[Showing, dict[str, Any]], Awaitable[BaseModel]]


def _anywhere[Arguments: BaseModel, Result: BaseModel](
    name: str,
    description: str,
    arguments: type[Arguments],
    result: type[Result],
    handler: Callable[[Showing, Arguments], Result],
) -> ViewTool:
    """A tool that works in no workspace, so is never refused for one."""

    async def call(showing: Showing, sent: dict[str, Any]) -> BaseModel:
        taken = _taken(name, arguments, sent)
        return await asyncio.to_thread(handler, showing, taken)

    return ViewTool(_tool(name, description, arguments.model_json_schema()), arguments, result, call)


def _in_workspace[Arguments: BaseModel, Result: BaseModel](
    name: str,
    description: str,
    arguments: type[Arguments],
    result: type[Result],
    handler: Callable[[Showing, Shown, Arguments], Result],
) -> ViewTool:
    """A tool that works in the workspace the app shows as the call arrives, to its end, so a switch partway through
    does not move it to another. The view names the workspace it shows, and a call sent for another is refused."""

    async def call(showing: Showing, sent: dict[str, Any]) -> BaseModel:
        current = showing.for_call(sent.get("workspace"))
        taken = _taken(name, arguments, sent)
        return await asyncio.to_thread(lambda: handler(showing, shown_for(current), taken))

    schema = arguments.model_json_schema()
    schema["properties"] = {**schema.get("properties", {}), **SHOWN}
    return ViewTool(_tool(name, description, schema), arguments, result, call)


def _starting[Arguments: BaseModel, Result: BaseModel](
    name: str,
    description: str,
    arguments: type[Arguments],
    result: type[Result],
    handler: Callable[[Showing, Shown, Arguments], Awaitable[Result]],
) -> ViewTool:
    """A tool that works in the workspace the app shows, as `_in_workspace` does, and waits on what it starts there
    without holding a thread."""

    async def call(showing: Showing, sent: dict[str, Any]) -> BaseModel:
        current = showing.for_call(sent.get("workspace"))
        taken = _taken(name, arguments, sent)
        return await handler(showing, await asyncio.to_thread(shown_for, current), taken)

    schema = arguments.model_json_schema()
    schema["properties"] = {**schema.get("properties", {}), **SHOWN}
    return ViewTool(_tool(name, description, schema), arguments, result, call)


def _tool(name: str, description: str, input_schema: dict[str, Any]) -> Tool:
    return Tool(name=name, description=f"{description} Called by the view.", input_schema=input_schema, _meta=APP_ONLY)


def _taken[Arguments: BaseModel](name: str, arguments: type[Arguments], sent: dict[str, Any]) -> Arguments:
    try:
        return arguments.model_validate(sent)
    except ValidationError as error:
        problem = error.errors()[0]
        field = ".".join(str(part) for part in problem["loc"]) or "its arguments"
        raise AudioProductionError(
            f"`{name}` was sent {field} that is not valid: {problem['msg']}. Send what its input schema describes.",
            "bad-arguments",
        ) from None


class NoArguments(BaseModel):
    """What a tool that takes nothing takes."""


class ViewAudioArguments(BaseModel):
    name: str = Field(description="The audio file's path in .audio-production, such as footsteps/gravel.wav")
    bins: int = Field(default=DEFAULT_BINS, ge=1, description="How many peaks to return")
    track: str | None = Field(
        default=None, description="A program in the file's `tracks`, for what it played; None for the file itself"
    )


class MoveArguments(BaseModel):
    name: str = Field(description="Its path in .audio-production")
    new_name: str = Field(description="The path to give it; when it is taken, the next free one like it is used")


class PathArguments(BaseModel):
    name: str = Field(description="Its path in .audio-production")


class NamedPath(BaseModel):
    """What a tool made or moved."""

    name: str = Field(description="The path it has in .audio-production")


class LeftFiles(BaseModel):
    """What was not deleted with a folder."""

    left: list[str] = Field(description="The files in it that are not audio, by their paths, which the folder keeps")


class UploadFileArguments(BaseModel):
    upload: str = Field(description="The view's own id for the upload, 16 to 64 lowercase hex digits")
    name: str = Field(description="The file's name")
    offset: int = Field(ge=0, description="Where in the file the piece goes, in bytes")
    data: str = Field(description="The piece, as base64")


class ImportUploadArguments(BaseModel):
    upload: str = Field(description="As `upload_file` was sent it, with the whole file")
    folder: str | None = Field(default=None, description="The folder to put it in; None for the top")


class ChooseAudioArguments(BaseModel):
    folder: str | None = Field(default=None, description="The folder to put what they choose in; None for the top")
    folders: bool = Field(default=False, description="True to ask for a folder of audio, and not for files")


class ShowFileArguments(BaseModel):
    name: str | None = Field(
        default=None, description="An audio file's or a folder's path in .audio-production; None for .audio-production"
    )


class SaveSettingsArguments(BaseModel):
    settings: AppSettings = Field(description="What `read_app_settings` returns, changed")


class SaveStateArguments(BaseModel):
    state: AppState = Field(description="What `read_app_state` returns, changed")


class OpenWorkspaceArguments(BaseModel):
    path: Path = Field(description="The project's top-level directory; its .audio-production opens the project too")


class ChooseWorkspaceArguments(BaseModel):
    new: bool = Field(
        default=False,
        description="True to ask for a new workspace's folder: one they pick or make in the dialog, or name there, "
        "which is then made",
    )


class ChosenWorkspace(BaseModel):
    """The folder the person chose in the folder dialog."""

    path: Path | None = Field(description="None when they cancelled")


class ForgetWorkspaceArguments(BaseModel):
    path: Path = Field(description="As `read_app_workspaces` returns it")


class NoResult(BaseModel):
    """What a tool that returns nothing returns."""


class AgentProviderArguments(BaseModel):
    agent_provider: AgentProvider


class EnteredKey(ElevenLabsKeyStatus):
    """ElevenLabs API key status after prompting for a key."""

    entered: bool = Field(description="Whether a key was submitted rather than cancelled")


class StartedBy(BaseModel):
    """What started this server."""

    windows_app: WindowsApp | None = Field(description="None when it was not the Windows app")


class ChangeWindowsAppArguments(BaseModel):
    start_at_sign_in: bool | None = Field(
        default=None, description="Whether it starts when the person signs in to Windows; None to leave it"
    )


class InstallSkillArguments(BaseModel):
    agents: list[str] = Field(
        description="Ids from `list_skill_agents`; those that read the shared folder have it anyway"
    )
    mode: SkillMode = Field(
        description="How an agent with a folder of its own gets it: a link to the shared copy, or a copy"
    )


class RecordAudioArguments(BaseModel):
    source: RecordingSource = Field(description="Everything the computer plays, or a microphone")
    device: str | None = Field(
        default=None,
        description="The id of the microphone, as `list_recording_devices` returns it; None for the system's default",
    )


class RecordingArguments(BaseModel):
    id: str = Field(description="As `read_recordings` returns it")


class SaveTrackArguments(BaseModel):
    recording: str = Field(description="The recording's path in .audio-production")
    track: str = Field(description="The program, one of the recording's `tracks` as `list_audio` returns them")


class ReadHotkeysArguments(BaseModel):
    hold: bool = Field(
        default=False,
        description="Let go of the hotkeys for the next 2 seconds, so the person can type the keys of one in the app",
    )


class ChosenReferences(BaseModel):
    """The files the person chose in the file dialog."""

    references: list[ReferenceEntry] = Field(description="Empty when they cancelled")


class ListReferenceFolderArguments(BaseModel):
    path: Path = Field(description="One of the `folders` of `read_reference_library`")
    after: str | None = Field(default=None, description="The `after` of the page before, for the one after it")
    sort: FileSort = Field(
        default="name", description="What the files in each folder are listed by, the same for every page"
    )


class PinReferenceArguments(BaseModel):
    path: Path = Field(description="A file the app offers to attach, or to unpin one of the pinned folders too")
    pinned: bool = Field(description="Whether to pin it or to unpin it")


class PinnedFolder(BaseModel):
    """The folder the person chose in the folder dialog, which is then pinned."""

    path: Path | None = Field(description="None when they cancelled")


class SentReference(BaseModel):
    """A file for an agent to work from: one sent up from the view, or one on this machine the app offers."""

    upload: str | None = Field(default=None, description="As `upload_file` was sent it, with the whole file")
    path: Path | None = Field(
        default=None,
        description="An audio file of the workspace, or a file that `read_reference_library`, "
        "`list_reference_folder`, or `choose_references` returned",
    )

    @model_validator(mode="after")
    def _one_of_them(self) -> Self:
        if (self.upload is None) == (self.path is None):
            raise ValueError("it names an upload or a path, and not both")
        return self


class ProduceAudioArguments(SfxParameters, SpeechParameters):
    audio_provider: AudioProvider | None = None
    prompt: str = Field(default="", description="What the person wants, for the agent. Can be empty with a transcript")
    kind: RequestKind | None = Field(
        default=None, description="What the request is for, unless the prompt says otherwise"
    )
    transcript: str | None = Field(default=None, description="The exact words to speak")
    voice: str | None = Field(default=None, description="The voice of the speech, by its ID or its name")
    draft: bool = Field(default=False, description="Fill sounds in as forms in tabs without making them")
    references: list[SentReference] = Field(default_factory=list, description="Files for the agent to work from")
    sfx_model: SfxModel | None = Field(default=None, description="The audio provider's model each sound is made with")
    takes: int | None = Field(default=None, ge=1, le=4, description="How many takes of each sound to make")
    new_flow: bool = Field(default=False, description="Make a new flow for the workspace and work on it from now on")
    chat: str | None = Field(
        default=None, description="The chat to go on in, by any run in it; None starts an agent in a new one"
    )
    agent_provider: AgentProvider | None = Field(
        default=None,
        description="Another than the last session of the chat ran on starts a new session in it",
    )
    model: str | None = Field(
        default=None, description="The agent provider's model, as `list_intelligence_models` has it"
    )
    reasoning_effort: ReasoningEffort | None = None


class StartedRun(BaseModel):
    """The run a request from the chat started."""

    run_id: str = Field(description="As `read_audio_activity` then has it")


class CreateChatGPTArguments(BaseModel):
    """A parameter that is None gets its default, whatever the sound had."""

    name: str
    prompt: str
    duration_seconds: float | None = Field(default=None, ge=0.1, le=180, multiple_of=0.1)
    loop: bool | None = None
    takes: int | None = Field(default=None, ge=1, le=4)
    tab: str | None = None


class CreateSfxArguments(SfxParameters):
    """A parameter that is None gets ElevenLabs's default, whatever the sound had."""

    name: str = Field(description="The sound to make again, by its name or a file's it was saved as; or a new one's")
    prompt: str = Field(description="What ElevenLabs makes the sound from")
    sfx_model: SfxModel | None = Field(default=None, description="The ElevenLabs model to use for the take")
    takes: int | None = Field(default=None, ge=1, le=4, description="How many takes to make")
    tab: str | None = Field(default=None, description="The name of the tab to show the sound in")
    agent_provider: AgentProvider | None = Field(
        default=None, description="Whose sign-in to ElevenLabs to use; None for the first installed"
    )


class CreateSpeechArguments(SpeechParameters):
    """A parameter that is None gets ElevenLabs's default, whatever the speech had."""

    name: str = Field(description="The speech to make again, by its name or a file's it was saved as; or a new one's")
    text: str = Field(description="What to say, with any [tags] for the delivery")
    voice: str = Field(description="One of the user's voices, by its ID or its name")
    takes: int | None = Field(default=None, ge=1, le=4, description="How many takes to make")
    tab: str | None = Field(default=None, description="The name of the tab to show the speech in")


class SteerAudioArguments(BaseModel):
    message: str
    run_id: str = Field(description="The run of the agent to tell")
    references: list[SentReference] = Field(default_factory=list, description="Files for the agent to work from")


class CancelAudioArguments(BaseModel):
    run_id: str = Field(description="The run to stop")


class RenameChatArguments(BaseModel):
    name: str
    run_id: str = Field(description="Any run in the chat")


class ReadAudioActivityArguments(BaseModel):
    after: str | None = Field(default=None, description="The `cursor` of an earlier result, for only the events since")


class SfxModels(BaseModel):
    """The audio provider's models a sound effect is made with."""

    models: list[SfxModel]
    default: SfxModel = Field(description="The one a request that names none is made with")


def _list_audio(showing: Showing, shown: Shown, arguments: NoArguments) -> AppAudio:
    listing = showing.list_audio(shown)
    drop_gone(shown.workspace)
    # The view lists the audio every second, so this is how it learns that what is kept changed outside it.
    return AppAudio(**dict(listing), revision=read_app_state(shown.data).revision, likely=showing.likely)


def _view_audio(showing: Showing, shown: Shown, arguments: ViewAudioArguments) -> AudioView:
    return showing.view_audio(arguments.name, arguments.bins, shown.workspace, arguments.track)


def _move_audio(showing: Showing, shown: Shown, arguments: MoveArguments) -> NamedPath:
    showing.recordings.refuse(arguments.name, shown.workspace)
    return NamedPath(name=showing.files.move_audio(arguments.name, arguments.new_name, shown.workspace, True).new_name)


def _copy_audio(showing: Showing, shown: Shown, arguments: MoveArguments) -> NamedPath:
    showing.recordings.refuse(arguments.name, shown.workspace)
    return NamedPath(name=showing.files.copy_audio(arguments.name, arguments.new_name, shown.workspace, True).new_name)


def _delete_audio(showing: Showing, shown: Shown, arguments: PathArguments) -> NoResult:
    showing.recordings.refuse(arguments.name, shown.workspace)
    showing.files.delete_audio(arguments.name, shown.workspace)
    return NoResult()


def _create_folder(showing: Showing, shown: Shown, arguments: PathArguments) -> NamedPath:
    return NamedPath(name=showing.files.create_folder(arguments.name, shown.workspace, True))


def _move_folder(showing: Showing, shown: Shown, arguments: MoveArguments) -> NamedPath:
    showing.recordings.refuse(arguments.name, shown.workspace)
    return NamedPath(name=showing.files.move_folder(arguments.name, arguments.new_name, shown.workspace, True).new_name)


def _delete_folder(showing: Showing, shown: Shown, arguments: PathArguments) -> LeftFiles:
    showing.recordings.refuse(arguments.name, shown.workspace)
    return LeftFiles(left=showing.files.delete_folder(arguments.name, shown.workspace))


def _upload_file(showing: Showing, arguments: UploadFileArguments) -> NoResult:
    uploads.receive(arguments.upload, arguments.name, arguments.offset, arguments.data)
    return NoResult()


def _import_audio(showing: Showing, shown: Shown, arguments: ImportUploadArguments) -> AudioImports:
    with uploads.taken(arguments.upload) as file:
        return showing.files.import_audio([file], arguments.folder, shown.workspace)


def _choose_audio(showing: Showing, shown: Shown, arguments: ChooseAudioArguments) -> AudioImports:
    opened = app_references.dialog_folder(shown.workspace, first=shown.workspace.parent)

    def ask() -> list[Path]:
        if not arguments.folders:
            return showing.files.choose_files(opened, CHOOSE_AUDIO_TITLE, AUDIO_INSTEAD)
        folder = showing.choose_folder(opened, CHOOSE_AUDIO_FOLDER_TITLE, AUDIO_INSTEAD, True)
        return [folder] if folder is not None else []

    chosen = showing.in_dialog(ask)
    if not chosen:
        return AudioImports()
    app_references.remember_folder(chosen[0].parent, shown.workspace)
    return showing.files.import_audio(chosen, arguments.folder, shown.workspace)


def _relink_audio(showing: Showing, shown: Shown, arguments: PathArguments) -> AudioRelinking:
    relinked = showing.files.relink_audio([arguments.name], shown.workspace)
    showing.likely = relinked.likely
    return relinked


def _show_file(showing: Showing, shown: Shown, arguments: ShowFileArguments) -> NoResult:
    listing = showing.list_audio(shown)
    names = [*(audio.name for audio in listing.audio), *listing.folders]
    if arguments.name is not None and arguments.name not in names:
        raise AudioProductionError(
            f"There is no audio file or folder named {arguments.name!r} in {listing.directory}.", "no-such-audio"
        )
    listing.directory.mkdir(exist_ok=True)
    showing.files.show_in_file_manager(listing.directory / (arguments.name or ""))
    return NoResult()


def _read_settings(showing: Showing, arguments: NoArguments) -> AppSettings:
    return read_app_settings(showing.settings_path)


def _save_settings(showing: Showing, arguments: SaveSettingsArguments) -> AppSettings:
    saved = save_app_settings(arguments.settings, showing.settings_path)
    showing.hotkeys.follow_settings()
    return saved


def _read_state(showing: Showing, shown: Shown, arguments: NoArguments) -> AppState:
    return read_app_state(shown.data)


def _save_state(showing: Showing, shown: Shown, arguments: SaveStateArguments) -> AppState:
    return save_app_state(arguments.state, shown.data)


def _read_workspaces(showing: Showing, arguments: NoArguments) -> AppWorkspaces:
    return showing.workspaces()


def _open_workspace(showing: Showing, arguments: OpenWorkspaceArguments) -> AppWorkspaces:
    showing.switch(arguments.path)
    showing.record()
    return showing.workspaces()


def _choose_workspace(showing: Showing, arguments: ChooseWorkspaceArguments) -> ChosenWorkspace:
    title = NEW_WORKSPACE_TITLE if arguments.new else CHOOSE_WORKSPACE_TITLE
    folder = showing.in_dialog(
        lambda: showing.choose_folder(
            default_folder(showing.workspace, showing.workspaces_path), title, WORKSPACE_INSTEAD, not arguments.new
        )
    )
    if folder is None:
        return ChosenWorkspace(path=None)
    if arguments.new:
        make_workspace(folder)
    return ChosenWorkspace(path=folder.resolve())


def _forget_workspace(showing: Showing, arguments: ForgetWorkspaceArguments) -> AppWorkspaces:
    return showing.forget(arguments.path)


def _record_audio(showing: Showing, shown: Shown, arguments: RecordAudioArguments) -> AppRecording:
    return showing.recordings.start(arguments.source, arguments.device, shown.workspace)


def _read_recordings(showing: Showing, arguments: NoArguments) -> AppRecordings:
    return showing.recordings.read()


def _pause_recording(showing: Showing, arguments: RecordingArguments) -> AppRecordings:
    return showing.recordings.pause(arguments.id)


def _resume_recording(showing: Showing, arguments: RecordingArguments) -> AppRecordings:
    return showing.recordings.resume(arguments.id)


def _stop_recording(showing: Showing, arguments: RecordingArguments) -> AppRecordings:
    return showing.recordings.stop(arguments.id)


def _save_track(showing: Showing, shown: Shown, arguments: SaveTrackArguments) -> SavedTrack:
    return showing.recordings.save_track(arguments.recording, arguments.track, None, shown.workspace)


def _list_recording_devices(showing: Showing, arguments: NoArguments) -> RecordingDevices:
    return showing.recordings.list_recording_devices()


def _read_hotkeys(showing: Showing, arguments: ReadHotkeysArguments) -> AppHotkeys:
    return showing.hotkeys.read(arguments.hold)


def _read_reference_library(showing: Showing, shown: Shown, arguments: NoArguments) -> ReferenceLibrary:
    return app_references.library(showing.chat.used_references(shown.workspace), shown.workspace)


def _list_reference_folder(
    showing: Showing, shown: Shown, arguments: ListReferenceFolderArguments
) -> ReferenceFolderPage:
    return app_references.list_folder(arguments.path, arguments.after, arguments.sort, shown.workspace)


def _choose_references(showing: Showing, shown: Shown, arguments: NoArguments) -> ChosenReferences:
    opened = app_references.dialog_folder(shown.workspace)
    chosen = showing.in_dialog(lambda: showing.files.choose_files(opened, CHOOSE_REFERENCES_TITLE, REFERENCES_INSTEAD))
    paths = [path.resolve() for path in chosen]
    if paths:
        showing.chosen.update(paths)
        app_references.remember_folder(paths[0].parent, shown.workspace)
    return ChosenReferences(references=[app_references.entry(path, shown.workspace) for path in paths])


def _pin_reference(showing: Showing, shown: Shown, arguments: PinReferenceArguments) -> NoResult:
    if arguments.pinned:
        path = app_references.offered(arguments.path, showing.chosen, shown.workspace)
        app_references.pin(path, shown.workspace)
    else:
        app_references.unpin(arguments.path, shown.workspace)
    return NoResult()


def _pin_reference_folder(showing: Showing, shown: Shown, arguments: NoArguments) -> PinnedFolder:
    opened = app_references.dialog_folder(shown.workspace)
    chosen = showing.in_dialog(lambda: showing.choose_folder(opened, PIN_FOLDER_TITLE, REFERENCES_INSTEAD, True))
    if chosen is None:
        return PinnedFolder(path=None)
    folder = chosen.resolve()
    app_references.pin(folder, shown.workspace)
    app_references.remember_folder(folder, shown.workspace)
    return PinnedFolder(path=folder)


@contextlib.contextmanager
def _given(showing: Showing, shown: Shown, references: list[SentReference]) -> Generator[list[Path]]:
    """Where the files the view sent are, in order. The uploads are cleared as `uploads.sent` does."""
    with uploads.sent([each.upload for each in references if each.upload is not None]) as held:
        waiting = iter(held)
        yield [
            next(waiting) if each.path is None else app_references.offered(each.path, showing.chosen, shown.workspace)
            for each in references
        ]


async def _produce_audio(showing: Showing, shown: Shown, arguments: ProduceAudioArguments) -> StartedRun:
    with _given(showing, shown, arguments.references) as references:
        # In a process of its own, so the agent goes on when the app closes.
        run = await showing.chat.produce_audio(
            **arguments.model_dump(exclude={"references"}),
            workspace=shown.workspace,
            references=references,
            resume_session=arguments.chat is not None,
            origin=ORIGIN,
            detach=True,
        )
    return StartedRun(run_id=run.run_id)


def _create_chatgpt_sfx(showing: Showing, shown: Shown, arguments: CreateChatGPTArguments) -> AudioCreated:
    return asyncio.run(
        showing.chat.create_chatgpt_sfx(**arguments.model_dump(), defaults=True, workspace=shown.workspace)
    )


def _create_elevenlabs_sfx(showing: Showing, shown: Shown, arguments: CreateSfxArguments) -> AudioCreated:
    # In a loop of this thread's own, so the sound is still saved when the page that asked for it closes.
    return asyncio.run(
        showing.chat.create_elevenlabs_sfx(**arguments.model_dump(), defaults=True, workspace=shown.workspace)
    )


def _create_elevenlabs_speech(showing: Showing, shown: Shown, arguments: CreateSpeechArguments) -> AudioCreated:
    # In a loop of this thread's own, so the speech is still saved when the page that asked for it closes.
    return asyncio.run(
        showing.chat.create_elevenlabs_speech(**arguments.model_dump(), defaults=True, workspace=shown.workspace)
    )


def _list_voices(showing: Showing, arguments: NoArguments) -> Voices:
    return showing.list_voices()


def _steer_audio(showing: Showing, shown: Shown, arguments: SteerAudioArguments) -> NoResult:
    with _given(showing, shown, arguments.references) as references:
        showing.chat.steer_audio(
            message=arguments.message,
            workspace=shown.workspace,
            origin=ORIGIN,
            run_id=arguments.run_id,
            references=references,
        )
    return NoResult()


def _cancel_audio(showing: Showing, shown: Shown, arguments: CancelAudioArguments) -> NoResult:
    showing.chat.cancel_audio(workspace=shown.workspace, run_id=arguments.run_id)
    return NoResult()


def _rename_chat(showing: Showing, shown: Shown, arguments: RenameChatArguments) -> NoResult:
    showing.chat.rename_chat(arguments.name, arguments.run_id, shown.workspace)
    return NoResult()


def _read_audio_activity(showing: Showing, shown: Shown, arguments: ReadAudioActivityArguments) -> AudioActivity:
    return showing.chat.read_audio_activity(shown.workspace, arguments.after)


def _list_sfx_models(showing: Showing, arguments: NoArguments) -> SfxModels:
    return SfxModels(models=list(SFX_MODELS), default=SFX_MODELS[0])


def _list_intelligence_models(showing: Showing, arguments: NoArguments) -> IntelligenceModels:
    return showing.chat.list_intelligence_models()


def _list_agent_providers(showing: Showing, arguments: NoArguments) -> AgentProviders:
    return showing.chat.list_agent_providers()


def _list_audio_providers(showing: Showing, arguments: NoArguments) -> AudioProviders:
    return showing.chat.list_audio_providers()


def _sign_in_audio_provider(showing: Showing, arguments: AgentProviderArguments) -> NoResult:
    showing.chat.sign_in_in_window(arguments.agent_provider)
    return NoResult()


def _read_elevenlabs_key(showing: Showing, arguments: NoArguments) -> ElevenLabsKeyStatus:
    return showing.key.status()


def _enter_elevenlabs_key(showing: Showing, arguments: NoArguments) -> EnteredKey:
    # Typed on this machine and kept here: the key is in no message between the view, its host, and this.
    entered = showing.in_dialog(lambda: showing.key.ask_secret(KEY_TITLE, KEY_LABEL, KEY_INSTEAD))
    if entered is not None:
        showing.key.save(entered)
    return EnteredKey(**showing.key.status().model_dump(), entered=entered is not None)


def _clear_elevenlabs_key(showing: Showing, arguments: NoArguments) -> ElevenLabsKeyStatus:
    showing.key.clear()
    return showing.key.status()


def _read_windows_app(showing: Showing, arguments: NoArguments) -> StartedBy:
    return StartedBy(windows_app=windows_app.state(showing.windows_app))


def _change_windows_app(showing: Showing, arguments: ChangeWindowsAppArguments) -> WindowsApp:
    return windows_app.change(showing.windows_app, arguments.start_at_sign_in)


def _check_for_update(showing: Showing, arguments: NoArguments) -> WindowsApp:
    return windows_app.check_for_update(showing.windows_app)


def _install_update(showing: Showing, arguments: NoArguments) -> WindowsApp:
    return windows_app.install_update(showing.windows_app)


def _install_agent_provider(showing: Showing, arguments: AgentProviderArguments) -> WindowsApp:
    return windows_app.install_agent_provider(showing.windows_app, arguments.agent_provider)


def _list_skill_agents(showing: Showing, arguments: NoArguments) -> SkillAgents:
    return windows_app.list_agents(showing.windows_app)


def _install_skill(showing: Showing, arguments: InstallSkillArguments) -> WindowsApp:
    return windows_app.install_skill(showing.windows_app, arguments.agents, arguments.mode)


def _remove_skill(showing: Showing, arguments: NoArguments) -> WindowsApp:
    return windows_app.remove_skill(showing.windows_app)


VIEW_TOOLS = (
    _in_workspace(
        name="list_audio",
        description="The audio files in the app's workspace, in name order, each with its size, when it was last "
        "written, and the programs a recording has tracks of, its folders, and the revision of what `read_app_state` "
        "returns.",
        arguments=NoArguments,
        result=AppAudio,
        handler=_list_audio,
    ),
    _in_workspace(
        name="view_audio",
        description="An audio file's duration in seconds, and its waveform as peaks from 0 to 1, each the loudest "
        "sample of one slice of the file, or of one track of it.",
        arguments=ViewAudioArguments,
        result=AudioView,
        handler=_view_audio,
    ),
    _in_workspace(
        name="move_audio",
        description="Rename an audio file or move it to another folder, with all that is kept for it, and return the "
        "name it took. One being recorded in the app fails with reason `being-recorded`.",
        arguments=MoveArguments,
        result=NamedPath,
        handler=_move_audio,
    ),
    _in_workspace(
        name="copy_audio",
        description="Copy an audio file, and return the copy's name.",
        arguments=MoveArguments,
        result=NamedPath,
        handler=_copy_audio,
    ),
    _in_workspace(
        name="delete_audio",
        description="Move an audio file to the system's trash, and take it out of the app's tabs.",
        arguments=PathArguments,
        result=NoResult,
        handler=_delete_audio,
    ),
    _in_workspace(
        name="create_folder",
        description="Make a folder, and return the name it took, which is the next free one like it when it is taken.",
        arguments=PathArguments,
        result=NamedPath,
        handler=_create_folder,
    ),
    _in_workspace(
        name="move_folder",
        description="Rename a folder or move it into another, with everything in it, and return the name it took.",
        arguments=MoveArguments,
        result=NamedPath,
        handler=_move_folder,
    ),
    _in_workspace(
        name="delete_folder",
        description="Move a folder and the audio in it to the system's trash, and return the files left in it, which "
        "are those that are not audio.",
        arguments=PathArguments,
        result=LeftFiles,
        handler=_delete_folder,
    ),
    _anywhere(
        name="upload_file",
        description="Take a piece of a file dropped or pasted into the view. Once all of it is here, `import_audio` "
        "brings it in, or `produce_audio` or `steer_audio` gives it to an agent.",
        arguments=UploadFileArguments,
        result=NoResult,
        handler=_upload_file,
    ),
    _in_workspace(
        name="import_audio",
        description="Bring an uploaded file into the app's workspace, and return the audio it became, or why it was "
        "refused.",
        arguments=ImportUploadArguments,
        result=AudioImports,
        handler=_import_audio,
    ),
    _in_workspace(
        name="choose_audio",
        description="Ask the person for audio files, or for a folder of them, in their platform's dialog, copy what "
        "they choose into the app's workspace, and return what came in and what was refused.",
        arguments=ChooseAudioArguments,
        result=AudioImports,
        handler=_choose_audio,
    ),
    _in_workspace(
        name="relink_audio",
        description="Link a sound in `likely` of `list_audio` to the file that may be it.",
        arguments=PathArguments,
        result=AudioRelinking,
        handler=_relink_audio,
    ),
    _in_workspace(
        name="show_in_file_manager",
        description="Show an audio file, a folder, or the workspace's audio in the platform's file manager.",
        arguments=ShowFileArguments,
        result=NoResult,
        handler=_show_file,
    ),
    _anywhere(
        name="read_app_settings",
        description="How the person set up the app, such as its theme and pane sizes, the same in every workspace.",
        arguments=NoArguments,
        result=AppSettings,
        handler=_read_settings,
    ),
    _anywhere(
        name="save_app_settings",
        description="Keep how the person set up the app, replacing what was kept, and return it as kept.",
        arguments=SaveSettingsArguments,
        result=AppSettings,
        handler=_save_settings,
    ),
    _in_workspace(
        name="read_app_state",
        description="What was last picked in the app for the audio in its workspace, such as its tabs, by the person "
        "or by an agent that opened one.",
        arguments=NoArguments,
        result=AppState,
        handler=_read_state,
    ),
    _in_workspace(
        name="save_app_state",
        description="Keep what the person last picked in the app for the audio in its workspace, replacing what was "
        "kept, and return it as kept, at its next revision. A state read before the last one kept fails with reason "
        "`state-changed`.",
        arguments=SaveStateArguments,
        result=AppState,
        handler=_save_state,
    ),
    _anywhere(
        name="read_app_workspaces",
        description="The workspace the app shows, null before one is picked or once its folder is gone, and the "
        "workspaces opened in the app, newest first, each with whether it is still a folder.",
        arguments=NoArguments,
        result=AppWorkspaces,
        handler=_read_workspaces,
    ),
    _anywhere(
        name="open_app_workspace",
        description="Show the audio in another workspace, keep it as the one opened last, and return what "
        "`read_app_workspaces` does.",
        arguments=OpenWorkspaceArguments,
        result=AppWorkspaces,
        handler=_open_workspace,
    ),
    _anywhere(
        name="choose_app_workspace",
        description="Ask the person in their platform's folder dialog for a workspace, opened beside the one shown, "
        "and return its path, or null when they cancel. The view then opens it.",
        arguments=ChooseWorkspaceArguments,
        result=ChosenWorkspace,
        handler=_choose_workspace,
    ),
    _anywhere(
        name="forget_app_workspace",
        description="Drop a workspace from those the app offers to switch to, leaving its folder as it is, and return "
        "what `read_app_workspaces` does.",
        arguments=ForgetWorkspaceArguments,
        result=AppWorkspaces,
        handler=_forget_workspace,
    ),
    _in_workspace(
        name="record_audio",
        description="Start recording everything the computer plays, or a microphone, into the app's workspace, and "
        "return the recording once it is going. It goes on until `stop_recording`, whatever the app then shows, and "
        "its file is in the workspace from the start.",
        arguments=RecordAudioArguments,
        result=AppRecording,
        handler=_record_audio,
    ),
    _anywhere(
        name="read_recordings",
        description="The recordings going in the app, in any workspace, each with how much is recorded and its latest "
        "peaks, and those that ended early, with why. Also why the last thing a hotkey was pressed for was not done.",
        arguments=NoArguments,
        result=AppRecordings,
        handler=_read_recordings,
    ),
    _anywhere(
        name="pause_recording",
        description="Leave out of a recording what comes until `resume_recording`, and return what `read_recordings` "
        "does.",
        arguments=RecordingArguments,
        result=AppRecordings,
        handler=_pause_recording,
    ),
    _anywhere(
        name="resume_recording",
        description="Go on with a paused recording, and return what `read_recordings` does.",
        arguments=RecordingArguments,
        result=AppRecordings,
        handler=_resume_recording,
    ),
    _anywhere(
        name="stop_recording",
        description="End a recording, or let go of one that ended early, and return what `read_recordings` does once "
        "its file is saved. One already stopped fails with reason `not-recording`.",
        arguments=RecordingArguments,
        result=AppRecordings,
        handler=_stop_recording,
    ),
    _in_workspace(
        name="save_track",
        description="Save what one program played in a recording of the computer's audio as an audio file of its own, "
        "beside the recording, and return it.",
        arguments=SaveTrackArguments,
        result=SavedTrack,
        handler=_save_track,
    ),
    _anywhere(
        name="list_recording_devices",
        description="The microphones and other audio inputs connected to this computer, and the system's default.",
        arguments=NoArguments,
        result=RecordingDevices,
        handler=_list_recording_devices,
    ),
    _anywhere(
        name="read_hotkeys",
        description="Whether each hotkey in the settings works, which records or stops whatever program is in front, and "
        "why one does not.",
        arguments=ReadHotkeysArguments,
        result=AppHotkeys,
        handler=_read_hotkeys,
    ),
    _in_workspace(
        name="choose_references",
        description="Ask the person for files for an agent to work from, in their platform's file dialog, which opens "
        "where they last chose from in the workspace, or in its audio.",
        arguments=NoArguments,
        result=ChosenReferences,
        handler=_choose_references,
    ),
    _in_workspace(
        name="read_reference_library",
        description="The files the app offers to attach to a message besides the workspace's audio: those pinned, and "
        "those an agent there was given before, the latest first. Also the folders pinned to attach files from.",
        arguments=NoArguments,
        result=ReferenceLibrary,
        handler=_read_reference_library,
    ),
    _in_workspace(
        name="list_reference_folder",
        description="A page of the files in a pinned folder and in the folders in it.",
        arguments=ListReferenceFolderArguments,
        result=ReferenceFolderPage,
        handler=_list_reference_folder,
    ),
    _in_workspace(
        name="pin_reference",
        description="Pin a file the app offers to attach, or unpin a file or a folder.",
        arguments=PinReferenceArguments,
        result=NoResult,
        handler=_pin_reference,
    ),
    _in_workspace(
        name="pin_reference_folder",
        description="Ask the person for a folder to attach files from, in their platform's folder dialog, and pin it.",
        arguments=NoArguments,
        result=PinnedFolder,
        handler=_pin_reference_folder,
    ),
    _starting(
        name="produce_audio",
        description="Start an agent in the app's workspace on a request for sounds, in a process of its own, "
        "and return its run once it is kept. A chat that has a run going fails with reason `already-running`.",
        arguments=ProduceAudioArguments,
        result=StartedRun,
        handler=_produce_audio,
    ),
    _in_workspace(
        name="create_chatgpt_sfx",
        description="Make a WAV sound effect with the ChatGPT Sound plugin, with no agent.",
        arguments=CreateChatGPTArguments,
        result=AudioCreated,
        handler=_create_chatgpt_sfx,
    ),
    _in_workspace(
        name="create_elevenlabs_sfx",
        description="Make a sound in ElevenLabs from exactly this prompt and these parameters, with no agent, and "
        "return what was made once it is saved. The tab named has a place for it in `making` of `read_app_state` until "
        "then, which goes when the sound cannot be made.",
        arguments=CreateSfxArguments,
        result=AudioCreated,
        handler=_create_elevenlabs_sfx,
    ),
    _in_workspace(
        name="create_elevenlabs_speech",
        description="Have one of the user's ElevenLabs voices speak this text with Eleven v4, with no agent, and "
        "return what was made once it is saved. The tab named has a place for it in `making` of `read_app_state` until "
        "then, which goes when the speech cannot be made.",
        arguments=CreateSpeechArguments,
        result=AudioCreated,
        handler=_create_elevenlabs_speech,
    ),
    _anywhere(
        name="list_voices",
        description="The user's voices in ElevenLabs, for speech: those they made, then those they saved from its "
        "library. Read from ElevenLabs each time.",
        arguments=NoArguments,
        result=Voices,
        handler=_list_voices,
    ),
    _in_workspace(
        name="steer_audio",
        description="Send a message to an agent making sounds in the app's workspace while it works. A run "
        "that is not going fails with reason `not-running`.",
        arguments=SteerAudioArguments,
        result=NoResult,
        handler=_steer_audio,
    ),
    _in_workspace(
        name="cancel_audio",
        description="Ask an agent making sounds in the app's workspace to stop, which it does within a second "
        "or so. A run that is not going fails with reason `not-running`.",
        arguments=CancelAudioArguments,
        result=NoResult,
        handler=_cancel_audio,
    ),
    _in_workspace(
        name="rename_chat",
        description="Give a chat another name. A run the workspace does not have fails with reason `no-such-run`.",
        arguments=RenameChatArguments,
        result=NoResult,
        handler=_rename_chat,
    ),
    _in_workspace(
        name="read_audio_activity",
        description="What the agents that make the sounds of the app's workspace did: every run, the events, "
        "or only those after a cursor, every provider call with its takes, the names chats were given, the flow, and "
        "the account's credits.",
        arguments=ReadAudioActivityArguments,
        result=AudioActivity,
        handler=_read_audio_activity,
    ),
    _anywhere(
        name="list_sfx_models",
        description="The ElevenLabs models a sound effect is made with, and the one a request that names none uses.",
        arguments=NoArguments,
        result=SfxModels,
        handler=_list_sfx_models,
    ),
    _anywhere(
        name="list_intelligence_models",
        description="The AI models an agent runs on, each with its agent provider, its reasoning efforts, and whether "
        "it hears audio, and the default.",
        arguments=NoArguments,
        result=IntelligenceModels,
        handler=_list_intelligence_models,
    ),
    _anywhere(
        name="list_agent_providers",
        description="Each agent provider, whether it is installed, and whether and how it is signed in. Each "
        "installed one's runtime is started and asked, which takes a second or two.",
        arguments=NoArguments,
        result=AgentProviders,
        handler=_list_agent_providers,
    ),
    _anywhere(
        name="list_audio_providers",
        description="Each service the agents make audio with, and whether each agent provider is signed in to it, "
        "with the command that signs it in. Each installed agent provider connects to ask, which takes a few seconds.",
        arguments=NoArguments,
        result=AudioProviders,
        handler=_list_audio_providers,
    ),
    _anywhere(
        name="sign_in_audio_provider",
        description="Sign an agent provider in to ElevenLabs, in a terminal window and the person's browser, and return "
        "once it is. Only on Windows.",
        arguments=AgentProviderArguments,
        result=NoResult,
        handler=_sign_in_audio_provider,
    ),
    _anywhere(
        name="read_elevenlabs_key",
        description="Return the active ElevenLabs API key source without exposing the key.",
        arguments=NoArguments,
        result=ElevenLabsKeyStatus,
        handler=_read_elevenlabs_key,
    ),
    _anywhere(
        name="enter_elevenlabs_key",
        description="Prompt for an ElevenLabs API key in a local dialog on the server and save it to the OS credential "
        "store. Returns the updated status and whether a key was submitted.",
        arguments=NoArguments,
        result=EnteredKey,
        handler=_enter_elevenlabs_key,
    ),
    _anywhere(
        name="clear_elevenlabs_key",
        description="Remove the saved ElevenLabs API key from the OS credential store and return the updated status.",
        arguments=NoArguments,
        result=ElevenLabsKeyStatus,
        handler=_clear_elevenlabs_key,
    ),
    _anywhere(
        name="read_windows_app",
        description="What the Windows app that started this server is like: its version, a newer one to update to, "
        "whether it starts when the person signs in, and who its Agent Skill is installed for; null when the server "
        "was started any other way.",
        arguments=NoArguments,
        result=StartedBy,
        handler=_read_windows_app,
    ),
    _anywhere(
        name="change_windows_app",
        description="Change the settings given of the Windows app, leaving the others, and return what it is like "
        f"after. {FOR_WINDOWS_APP}",
        arguments=ChangeWindowsAppArguments,
        result=WindowsApp,
        handler=_change_windows_app,
    ),
    _anywhere(
        name="check_for_update",
        description="Have the Windows app look for a newer version now, and return what it is like after, with the "
        f"version in `update`. {FOR_WINDOWS_APP}",
        arguments=NoArguments,
        result=WindowsApp,
        handler=_check_for_update,
    ),
    _anywhere(
        name="install_update",
        description="Have the Windows app download the newer version and install it, which ends this server once it "
        "has answered, and starts the new one on the same port when done. Refused while something is being recorded. "
        f"{FOR_WINDOWS_APP}",
        arguments=NoArguments,
        result=WindowsApp,
        handler=_install_update,
    ),
    _anywhere(
        name="install_agent_provider",
        description="Have the Windows app install the tool again with an agent provider it lacks, in a window of its "
        "own that asks about anything running from the tool first, which ends this server once it has answered, and "
        "starts it again on the same port when done. Refused while something is being recorded. "
        f"{FOR_WINDOWS_APP}",
        arguments=AgentProviderArguments,
        result=WindowsApp,
        handler=_install_agent_provider,
    ),
    _anywhere(
        name="list_skill_agents",
        description="The agents the Windows app's Agent Skill can be installed for, as the skills CLI lists them, with "
        "those on this computer that have it. The first call gets the skills CLI ready, which can take minutes. "
        f"{FOR_WINDOWS_APP}",
        arguments=NoArguments,
        result=SkillAgents,
        handler=_list_skill_agents,
    ),
    _anywhere(
        name="install_skill",
        description="Have the Windows app install its Agent Skill in the shared folder and for these agents, and take "
        f"it from the others. {FOR_WINDOWS_APP}",
        arguments=InstallSkillArguments,
        result=WindowsApp,
        handler=_install_skill,
    ),
    _anywhere(
        name="remove_skill",
        description=f"Have the Windows app remove its Agent Skill from every agent. {FOR_WINDOWS_APP}",
        arguments=NoArguments,
        result=WindowsApp,
        handler=_remove_skill,
    ),
)
