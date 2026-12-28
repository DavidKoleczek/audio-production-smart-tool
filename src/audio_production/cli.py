import asyncio
from collections.abc import Callable, Coroutine
import contextlib
import io
import json as json_module
from pathlib import Path
import sys
from typing import Annotated, Any

from pydantic import JsonValue
import typer

# Typer vendors Click, so a command that overrides Click's own hooks has to speak the vendored types, and since
# 0.29 an option it builds itself needs the type descriptor Typer would otherwise resolve from an annotation.
from typer._click import Context, Parameter
from typer._coercion import bool_flag_type_descriptor
from typer.core import TyperCommand, TyperOption
from typer.models import CommandFunctionType

from audio_production import lib
from audio_production.adapters import mcp as mcp_adapter
from audio_production.core.skill import DISTRIBUTION
from audio_production.schemas import (
    DEFAULT_BINS,
    AgentProvider,
    AppTab,
    AudioCreated,
    AudioProductionError,
    AudioProvider,
    AudioRelinking,
    ReasoningEffort,
    RecordingSource,
    RequestKind,
    RunEvent,
    SfxModel,
    SpeechBackground,
    SpeechFilter,
    SpeechFormat,
    SpeechRoom,
    SpeechToTextProvider,
)

WORKSPACE_HELP = "The project's top-level directory, whose .audio-production holds the audio; here when omitted."
JSON_HELP = "Print JSON instead of text."
NUMBERED_HELP = "Take the next free name, such as slam (2).mp3, when the name is taken."
RUN_HELP = "The run's ID, which read-audio-activity prints; the one going when omitted."
# How often a command that waits on a recording looks for Ctrl+C, which Windows does not deliver to a longer wait.
WAIT_SECONDS = 0.2

# The settings of speech, which every command that makes speech takes.
StabilityOption = Annotated[
    float | None, typer.Option("--stability", min=0, max=1, help="How even the delivery is; lower is more expressive.")
]
SimilarityOption = Annotated[
    float | None, typer.Option("--similarity", min=0, max=1, help="How close it keeps to the voice.")
]
CloneStrengthOption = Annotated[
    float | None,
    typer.Option(
        "--clone-strength",
        min=0,
        max=1,
        help="How close it keeps to a professional voice clone's recordings; only for a voice list-voices says takes it.",
    ),
]
LanguageOption = Annotated[
    str | None, typer.Option("--language", help="The language's code, such as fr; detected from the text when omitted.")
]
OutputFormatOption = Annotated[
    SpeechFormat | None, typer.Option("--output-format", help="The format speech is made in.")
]
FilterOption = Annotated[SpeechFilter | None, typer.Option("--filter", help="What the voice is heard through.")]
RoomOption = Annotated[SpeechRoom | None, typer.Option("--room", help="Where the voice is.")]
EchoOption = Annotated[float | None, typer.Option("--echo", min=0, max=1, help="How much of the room is heard.")]
BackgroundOption = Annotated[
    SpeechBackground | None, typer.Option("--background", help="What is heard behind the voice.")
]
DistanceOption = Annotated[
    float | None, typer.Option("--distance", min=0, max=1, help="How far away the voice is, from 0, close, to 1.")
]
PositionOption = Annotated[
    float | None,
    typer.Option("--position", min=-1, max=1, help="Where the voice is, from -1, left, to 1, right."),
]

DraftOption = Annotated[
    bool,
    typer.Option("--draft", help="Fill the sound in as a form in the tab, or in the one shown, without making it."),
]


class CapabilityCommand(TyperCommand):
    """Every capability answers `-h` with the generated summary and `--help` with its skill from the library."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs["add_help_option"] = False
        super().__init__(*args, **kwargs)

    def get_params(self, ctx: Context) -> list[Parameter]:
        def short(ctx: Context, param: Parameter, value: bool) -> None:
            if value and not ctx.resilient_parsing:
                typer.echo(ctx.get_help())
                ctx.exit()

        def capability_skill(ctx: Context, param: Parameter, value: bool) -> None:
            if value and not ctx.resilient_parsing:
                typer.echo(lib.skill(self.name))
                ctx.exit()

        return [
            *super().get_params(ctx),
            TyperOption(
                param_decls=["-h"],
                type_descriptor=bool_flag_type_descriptor(),
                is_flag=True,
                is_eager=True,
                expose_value=False,
                callback=short,
                help="Terse summary of this capability.",
            ),
            TyperOption(
                param_decls=["--help"],
                type_descriptor=bool_flag_type_descriptor(),
                is_flag=True,
                is_eager=True,
                expose_value=False,
                callback=capability_skill,
                help="This capability's skill, for an agent about to call it.",
            ),
        ]


class SmartToolTyper(typer.Typer):
    """A Typer whose commands are CapabilityCommand by default, so a capability added later inherits the help split."""

    def command(
        self, *args: Any, cls: type[TyperCommand] | None = None, **kwargs: Any
    ) -> Callable[[CommandFunctionType], CommandFunctionType]:
        return super().command(*args, cls=cls or CapabilityCommand, **kwargs)


app = SmartToolTyper(
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
    # `-h` is the terse summary and `--help` is the skill, at both scopes. On the root, the callback's parameter
    # claims `--help` and Click drops a help option name a parameter already took, which leaves the generated
    # summary on `-h`; on a capability, CapabilityCommand splits the two itself.
    context_settings={"help_option_names": ["-h", "--help"]},
)


def _print_skill(value: bool) -> None:
    """Answer the root `--help` with the skill the library composes, leaving `-h` to Typer."""
    if value:
        typer.echo(lib.skill())
        raise typer.Exit()


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"{DISTRIBUTION} {lib.version()}")
        raise typer.Exit()


@app.callback()
def cli(
    version: Annotated[
        bool,
        typer.Option("--version", "-V", is_eager=True, callback=_print_version, help="Print the version and exit."),
    ] = False,
    help: Annotated[
        bool,
        typer.Option(
            "--help", is_eager=True, callback=_print_skill, help="This tool's skill, for an agent driving it."
        ),
    ] = False,
) -> None:
    """Audio creation and editing workspace"""


@app.command()
def list_audio(
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Every audio file in the workspace, with its size, and every folder. Deterministic."""
    listing = lib.list_audio(workspace=workspace)
    if json:
        typer.echo(listing.model_dump_json(indent=2))
        return
    if not listing.audio:
        typer.echo(f"There is no audio in {_shown(listing.directory)}.")
    for file in listing.audio:
        tracks = f", tracks: {', '.join(file.tracks)}" if file.tracks else ""
        typer.echo(f"- {file.name}: {_size(file.size_bytes)}{tracks}")
    # A folder with audio in it shows in that file's name.
    for folder in listing.folders:
        if not any(file.name.startswith(f"{folder}/") for file in listing.audio):
            typer.echo(f"- {folder}/: no audio")


@app.command()
def view_audio(
    name: Annotated[str, typer.Option("--name", help="The audio file's path in .audio-production.")],
    bins: Annotated[
        int, typer.Option("--bins", min=1, help="How many peaks the waveform has, which --json prints.")
    ] = DEFAULT_BINS,
    track: Annotated[
        str | None,
        typer.Option("--track", help="A program in the recording, to view what it played; the whole when omitted."),
    ] = None,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """One audio file's duration, and with --json its waveform as peaks. Deterministic."""
    view = lib.view_audio(name=name, bins=bins, workspace=workspace, track=track)
    viewed = view.name if view.track is None else f"{view.name}, {view.track}"
    typer.echo(view.model_dump_json(indent=2) if json else f"{viewed}: {view.duration_seconds:.2f} s")


@app.command()
def move_audio(
    name: Annotated[str, typer.Option("--name", help="The audio file's path in .audio-production.")],
    new_name: Annotated[
        str, typer.Option("--new-name", help="The path to give it, or a folder to move it into, ending in a slash.")
    ],
    numbered: Annotated[bool, typer.Option("--numbered", help=NUMBERED_HELP)] = False,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
) -> None:
    """Rename an audio file or move it, with all that is kept for it, such as the chat that made it. Deterministic."""
    typer.echo(lib.move_audio(name=name, new_name=new_name, workspace=workspace, numbered=numbered).new_name)


@app.command()
def copy_audio(
    name: Annotated[str, typer.Option("--name", help="The audio file's path in .audio-production.")],
    new_name: Annotated[
        str, typer.Option("--new-name", help="The copy's path, or a folder to copy it into, ending in a slash.")
    ],
    numbered: Annotated[bool, typer.Option("--numbered", help=NUMBERED_HELP)] = False,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
) -> None:
    """Copy an audio file in the workspace. Deterministic."""
    typer.echo(lib.copy_audio(name=name, new_name=new_name, workspace=workspace, numbered=numbered).new_name)


@app.command()
def delete_audio(
    name: Annotated[str, typer.Option("--name", help="The audio file's path in .audio-production.")],
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
) -> None:
    """Move an audio file to the system's trash, with a recording's tracks. Deterministic."""
    lib.delete_audio(name=name, workspace=workspace)


@app.command()
def create_folder(
    name: Annotated[str, typer.Option("--name", help="The folder's path in .audio-production.")],
    numbered: Annotated[bool, typer.Option("--numbered", help=NUMBERED_HELP)] = False,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
) -> None:
    """Make a folder in the workspace's audio. Deterministic."""
    typer.echo(lib.create_folder(name=name, workspace=workspace, numbered=numbered))


@app.command()
def move_folder(
    name: Annotated[str, typer.Option("--name", help="The folder's path in .audio-production.")],
    new_name: Annotated[str, typer.Option("--new-name", help="The path to give it.")],
    numbered: Annotated[bool, typer.Option("--numbered", help=NUMBERED_HELP)] = False,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
) -> None:
    """Rename a folder of the workspace's audio or move it, with everything in it. Deterministic."""
    typer.echo(lib.move_folder(name=name, new_name=new_name, workspace=workspace, numbered=numbered).new_name)


@app.command()
def delete_folder(
    name: Annotated[str, typer.Option("--name", help="The folder's path in .audio-production.")],
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
) -> None:
    """Move a folder and the audio in it to the system's trash, leaving files that are not audio. Deterministic."""
    left = lib.delete_folder(name=name, workspace=workspace)
    if left:
        typer.echo("These are not audio, so they were left:", err=True)
    for each in left:
        typer.echo(each)


@app.command()
def import_audio(
    paths: Annotated[list[Path], typer.Argument(help="Audio files, and folders of them.", show_default=False)],
    folder: Annotated[
        str | None,
        typer.Option("--folder", help="The folder in .audio-production to put them in; its top when omitted."),
    ] = None,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Copy audio files and folders from anywhere on the machine into the workspace. Deterministic.

    Exits 1 when nothing came in.
    """
    imports = lib.import_audio(paths=paths, folder=folder, workspace=workspace)
    if json:
        typer.echo(imports.model_dump_json(indent=2))
    else:
        for name in imports.audio:
            typer.echo(name)
        for refusal in imports.refused:
            typer.echo(f"{refusal.name} was left out. {refusal.message}", err=True)
    if not imports.audio and not imports.folders:
        raise typer.Exit(1)


@app.command()
def relink_audio(
    likely: Annotated[
        list[str] | None,
        typer.Option("--likely", help="A sound to link to the likely file this printed for it. Repeat it for each."),
    ] = None,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Find sounds and recordings renamed or moved outside the tool, and link them to their chats again.
    Deterministic."""
    found = lib.relink_audio(likely=likely, workspace=workspace)
    if json:
        typer.echo(found.model_dump_json(indent=2))
        return
    for move in found.relinked:
        typer.echo(f"{move.name} is now {move.new_name}")
    for name in found.linked:
        typer.echo(f"{name} is linked to what made it")
    for move in found.likely:
        typer.echo(f"{move.name} may be {move.new_name}. If it is, pass --likely {json_module.dumps(move.name)}")
    for name in found.gone:
        typer.echo(f"{name} has no file")
    if found == AudioRelinking():
        typer.echo("Every sound and recording is where it was.")


@app.command()
def record_audio(
    source: Annotated[
        RecordingSource,
        typer.Option("--source", help="Everything the computer plays, or a microphone or another audio input."),
    ],
    name: Annotated[
        str | None,
        typer.Option("--name", help="The path in .audio-production to save it at; in recordings when omitted."),
    ] = None,
    device: Annotated[
        str | None,
        typer.Option("--device", help="The microphone, as list-recording-devices prints it; the default when omitted."),
    ] = None,
    duration_seconds: Annotated[
        float | None, typer.Option("--duration-seconds", help="How long to record; until Ctrl+C when omitted.")
    ] = None,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Record what the computer plays, or a microphone, until Ctrl+C or for a while, and save it. Deterministic.

    Exits 1 when the recording ended early, as when its device was disconnected, with what was recorded until then
    saved.
    """
    recording = lib.record_audio(
        source=source, name=name, device=device, duration_seconds=duration_seconds, workspace=workspace
    )
    of = recording.device or "the computer's audio"
    typer.echo(f"Recording {of}. Press Ctrl+C to stop.", err=True)
    with contextlib.suppress(KeyboardInterrupt):
        while not recording.wait(WAIT_SECONDS):
            pass
    recorded = recording.stop()
    if recorded.duration_seconds:
        tracks = f"\nTracks: {', '.join(recorded.tracks)}" if recorded.tracks else ""
        shown = f"Saved {recorded.name}: {recorded.duration_seconds:.2f} s{tracks}"
        typer.echo(recorded.model_dump_json(indent=2) if json else shown)
    if recorded.error:
        typer.echo(recorded.error, err=True)
        raise typer.Exit(1)


@app.command()
def save_track(
    recording: Annotated[str, typer.Option("--recording", help="The recording's path in .audio-production.")],
    track: Annotated[str, typer.Option("--track", help="The program, one of the tracks list-audio prints for it.")],
    name: Annotated[
        str | None,
        typer.Option("--name", help="The path in .audio-production to save it at; beside the recording when omitted."),
    ] = None,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Save what one program played in a recording as an audio file of its own. Deterministic."""
    saved = lib.save_track(recording=recording, track=track, name=name, workspace=workspace)
    typer.echo(saved.model_dump_json(indent=2) if json else f"Saved {saved.name}: {saved.duration_seconds:.2f} s")


@app.command()
def list_recording_devices(
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """The microphones and other audio inputs record-audio can record, and the system's default. Deterministic."""
    devices = lib.list_recording_devices()
    typer.echo(devices.model_dump_json(indent=2) if json else devices.describe())


@app.command()
def speech_to_text(
    path: Annotated[Path | None, typer.Argument(help="Audio or video file to transcribe.", show_default=False)] = None,
    audio_provider: Annotated[
        SpeechToTextProvider, typer.Option("--audio-provider", help="Transcription provider.")
    ] = "elevenlabs",
    option: Annotated[
        list[str] | None,
        typer.Option(
            "--option",
            metavar="NAME=VALUE",
            help="Provider option as NAME=VALUE (see --help). Repeatable.",
        ),
    ] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Transcribe an audio or video file with timestamps. Deterministic."""
    transcript = asyncio.run(
        lib.speech_to_text(path=path, audio_provider=audio_provider, options=_options(option or []))
    )
    if json:
        typer.echo(transcript.model_dump_json(indent=2))
        return
    if described := transcript.describe():
        typer.echo(described)
    if transcript.credits is not None:
        typer.echo(f"Used {transcript.credits:.3g} credits.", err=True)


@app.command()
def list_tabs(
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """The tabs open in the app for the workspace's audio, each with its id and its files. Deterministic."""
    tabs = lib.list_tabs(workspace=workspace)
    if json:
        typer.echo(tabs.model_dump_json(indent=2))
        return
    if not tabs.tabs:
        typer.echo("There are no tabs open in the app for this workspace.")
    for tab in tabs.tabs:
        typer.echo(f"- {_tab(tab, shown=tab.id == tabs.active)}")


@app.command()
def open_tab(
    audio: Annotated[
        list[str] | None,
        typer.Option(
            "--audio", help="An audio file's path in .audio-production, for the tab. Repeat it for each file."
        ),
    ] = None,
    name: Annotated[str | None, typer.Option("--name", help="The tab's name.")] = None,
    tab: Annotated[
        str | None, typer.Option("--tab", help="The id of an open tab to change; a new tab opens when omitted.")
    ] = None,
    add: Annotated[bool, typer.Option("--add", help="Keep the files --tab has, and put these after them.")] = False,
    focus: Annotated[bool, typer.Option("--focus/--no-focus", help="Whether the tab becomes the one shown.")] = True,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Open a tab in the app on some of the workspace's audio, or change one that is open. Deterministic."""
    opened = lib.open_tab(audio=audio, name=name, tab=tab, focus=focus, workspace=workspace, add=add)
    typer.echo(opened.model_dump_json(indent=2) if json else _tab(opened))


@app.command()
def close_tab(
    tab: Annotated[str, typer.Option("--tab", help="The tab's id, as list-tabs prints it.")],
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Close a tab in the app, leaving its audio files where they are. Deterministic."""
    closed = lib.close_tab(tab=tab, workspace=workspace)
    typer.echo(closed.model_dump_json(indent=2) if json else _tab(closed))


@app.command()
def produce_audio(
    prompt: Annotated[
        str,
        typer.Argument(help="What you want, for the agent; can be omitted with a transcript.", show_default=False),
    ] = "",
    workspace: Annotated[
        Path | None,
        typer.Option(
            "--workspace",
            help="The project's top-level directory, where the agent runs and whose .audio-production holds the audio; "
            "here when omitted.",
        ),
    ] = None,
    references: Annotated[
        list[Path] | None, typer.Option("--reference", help="A file for the agent to work from; repeatable.")
    ] = None,
    kind: Annotated[
        RequestKind | None,
        typer.Option(
            "--kind", help="What the request is for, unless it says otherwise; the agent decides when omitted."
        ),
    ] = None,
    transcript_file: Annotated[
        Path | None, typer.Option("--transcript-file", help="A UTF-8 text file with the exact words to speak.")
    ] = None,
    audio_provider: Annotated[
        AudioProvider | None,
        typer.Option(
            "--audio-provider",
            help="Where sound effects are made: the chat's last audio provider, or ElevenLabs for a new chat.",
        ),
    ] = None,
    sfx_model: Annotated[
        SfxModel | None, typer.Option("--sfx-model", help="The ElevenLabs model each sound effect is made with.")
    ] = None,
    duration_seconds: Annotated[
        float | None,
        typer.Option(
            "--duration-seconds",
            min=0.1,
            max=180,
            help="Seconds per sound effect. ElevenLabs takes 0.5 to 30, ChatGPT 0.1 to 180.",
        ),
    ] = None,
    loop: Annotated[
        bool | None, typer.Option("--loop/--no-loop", help="Whether each sound effect loops seamlessly.")
    ] = None,
    prompt_influence: Annotated[
        float | None,
        typer.Option("--prompt-influence", min=0, max=1, help="How closely each sound effect follows its prompt."),
    ] = None,
    takes: Annotated[
        int | None, typer.Option("--takes", min=1, max=4, help="How many takes of each sound to make.")
    ] = None,
    voice: Annotated[
        str | None, typer.Option("--voice", help="The voice of the speech, one list-voices prints, by its name or ID.")
    ] = None,
    stability: StabilityOption = None,
    similarity: SimilarityOption = None,
    clone_strength: CloneStrengthOption = None,
    language: LanguageOption = None,
    output_format: OutputFormatOption = None,
    filter: FilterOption = None,
    room: RoomOption = None,
    echo: EchoOption = None,
    background: BackgroundOption = None,
    distance: DistanceOption = None,
    position: PositionOption = None,
    draft: Annotated[
        bool, typer.Option("--draft", help="Have the agent fill sounds in as forms in tabs, without making any.")
    ] = False,
    new_flow: Annotated[
        bool, typer.Option("--new-flow", help="Make a new flow in ElevenLabs with the next sound effect.")
    ] = False,
    chat: Annotated[
        str | None, typer.Option("--chat", help="Go on in the chat this run is in; the last one when omitted.")
    ] = None,
    resume_session: Annotated[
        str,
        typer.Option(
            "--resume-session",
            metavar="true|false|ID",
            help="Go on in the chat's last session, a new one, or this one. With no --chat, false starts a new chat.",
        ),
    ] = "true",
    agent_provider: Annotated[AgentProvider | None, typer.Option("--agent-provider")] = None,
    model: Annotated[str | None, typer.Option("--model", help="See audio-production list-intelligence-models.")] = None,
    reasoning_effort: Annotated[
        ReasoningEffort | None, typer.Option("--reasoning-effort", help="The model's reasoning effort.")
    ] = None,
    timeout_seconds: Annotated[
        float | None, typer.Option("--timeout-seconds", help="How long the agent may work; no limit when omitted.")
    ] = None,
    origin: Annotated[str | None, typer.Option("--origin", help="Who asked, such as app.")] = None,
    detach: Annotated[
        bool, typer.Option("--detach", help="Leave the agent going in a process of its own once it starts.")
    ] = False,
    json: Annotated[bool, typer.Option("--json", help="Print each event as a line of JSON instead.")] = False,
) -> None:
    """Make sound effects and speech with an agent. Model-backed.

    Prints what the agent said last and the files it saved, with its progress on stderr. Exits 0 when the run is done.
    """
    code = asyncio.run(
        _follow(
            lib.produce_audio(
                prompt=prompt,
                workspace=workspace,
                references=references,
                audio_provider=audio_provider,
                sfx_model=sfx_model,
                duration_seconds=duration_seconds,
                loop=loop,
                prompt_influence=prompt_influence,
                takes=takes,
                kind=kind,
                transcript=_text(None, transcript_file),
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
                new_flow=new_flow,
                chat=chat,
                resume_session=_resume_session(resume_session),
                agent_provider=agent_provider,
                model=model,
                reasoning_effort=reasoning_effort,
                timeout_seconds=timeout_seconds,
                origin=origin,
                detach=detach,
            ),
            detach,
            json,
        )
    )
    raise typer.Exit(code)


@app.command()
def create_chatgpt_sfx(
    name: Annotated[str, typer.Option("--name", help="The path in .audio-production, with or without .wav.")],
    prompt: Annotated[str | None, typer.Option("--prompt", help="What to make, required for a new sound.")] = None,
    duration_seconds: Annotated[
        float | None,
        typer.Option(
            "--duration-seconds", min=0.1, max=180, help="Length in tenths of a second, 5 seconds for a new sound."
        ),
    ] = None,
    loop: Annotated[bool | None, typer.Option("--loop/--no-loop", help="Ask for a seamless loop.")] = None,
    takes: Annotated[int | None, typer.Option("--takes", min=1, max=4, help="How many takes to make.")] = None,
    tab: Annotated[str | None, typer.Option("--tab", help="The app tab to show the takes in.")] = None,
    replace: Annotated[bool, typer.Option("--replace", help="Save over the file --name names.")] = False,
    defaults: Annotated[
        bool, typer.Option("--defaults", help="Give a retake the default length and loop when left out.")
    ] = False,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    draft: DraftOption = False,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Make a WAV sound effect through the ChatGPT Sound plugin, or retake one. Deterministic."""
    created = asyncio.run(
        lib.create_chatgpt_sfx(
            name=name,
            prompt=prompt,
            duration_seconds=duration_seconds,
            loop=loop,
            takes=takes,
            tab=tab,
            replace=replace,
            defaults=defaults,
            draft=draft,
            workspace=workspace,
        )
    )
    if json:
        typer.echo(created.model_dump_json(indent=2))
        return
    if created.call.status == "draft":
        typer.echo(_filled_in(created))
        return
    for record in created.saved:
        typer.echo(f"Saved {record.name}: {record.duration_seconds:.2f} s")
    if created.call.error:
        typer.echo(created.call.error, err=True)


@app.command()
def create_elevenlabs_sfx(
    name: Annotated[
        str,
        typer.Option("--name", help="The sound's name: the path in .audio-production to save it at, less its .mp3."),
    ],
    prompt: Annotated[
        str | None, typer.Option("--prompt", help="What to make the sound from; a retake keeps its own when omitted.")
    ] = None,
    duration_seconds: Annotated[
        float | None, typer.Option("--duration-seconds", min=0.5, max=30, help="How long the sound is.")
    ] = None,
    loop: Annotated[bool | None, typer.Option("--loop/--no-loop", help="Whether the sound loops seamlessly.")] = None,
    prompt_influence: Annotated[
        float | None,
        typer.Option("--prompt-influence", min=0, max=1, help="How closely the sound follows its prompt."),
    ] = None,
    takes: Annotated[int | None, typer.Option("--takes", min=1, max=4, help="How many takes to make.")] = None,
    sfx_model: Annotated[
        SfxModel | None, typer.Option("--sfx-model", help="The ElevenLabs model the sound is made with.")
    ] = None,
    tab: Annotated[
        str | None, typer.Option("--tab", help="The name of a tab in the app to show the takes in, new or open.")
    ] = None,
    replace: Annotated[bool, typer.Option("--replace", help="Save over the file --name names.")] = False,
    new_flow: Annotated[
        bool, typer.Option("--new-flow", help="Make a new flow in ElevenLabs, for this sound and those after it.")
    ] = False,
    defaults: Annotated[
        bool, typer.Option("--defaults", help="Give a retake ElevenLabs's default for each parameter left out.")
    ] = False,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    agent_provider: Annotated[
        AgentProvider | None, typer.Option("--agent-provider", help="Whose sign-in to ElevenLabs to use.")
    ] = None,
    draft: DraftOption = False,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Make one sound effect in ElevenLabs from a finished prompt, or retake one, and save it. Deterministic."""
    created = asyncio.run(
        lib.create_elevenlabs_sfx(
            name=name,
            prompt=prompt,
            duration_seconds=duration_seconds,
            loop=loop,
            prompt_influence=prompt_influence,
            takes=takes,
            sfx_model=sfx_model,
            tab=tab,
            replace=replace,
            new_flow=new_flow,
            defaults=defaults,
            draft=draft,
            workspace=workspace,
            agent_provider=agent_provider,
        )
    )
    if json:
        typer.echo(created.model_dump_json(indent=2))
        return
    if created.call.status == "draft":
        typer.echo(_filled_in(created))
        return
    for record in created.saved:
        typer.echo(f"Saved {record.name}: {record.duration_seconds:.2f} s")
    failed = sum(take.status == "failed" for take in created.call.takes)
    if failed:
        typer.echo(f"ElevenLabs could not make {failed} of the {len(created.call.takes)} takes.")
    typer.echo(f"Used {sum(take.credits or 0 for take in created.call.takes):g} credits.")


@app.command()
def list_voices(
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """The user's voices in ElevenLabs, for speech: those they made, and those they saved from its library.
    Deterministic."""
    voices = lib.list_voices()
    if json:
        typer.echo(voices.model_dump_json(indent=2))
    else:
        typer.echo(voices.describe() or "There are none. Make a voice in ElevenLabs, or save one from its library.")


@app.command()
def create_elevenlabs_speech(
    name: Annotated[
        str,
        typer.Option("--name", help="The path in .audio-production to save it at, with or without an extension."),
    ],
    text: Annotated[
        str | None, typer.Option("--text", help="What to say; a retake keeps its own when omitted.")
    ] = None,
    text_file: Annotated[
        Path | None, typer.Option("--text-file", help="A UTF-8 text file with what to say, in place of --text.")
    ] = None,
    voice: Annotated[str | None, typer.Option("--voice", help="A voice list-voices prints, by its name or ID.")] = None,
    stability: StabilityOption = None,
    similarity: SimilarityOption = None,
    clone_strength: CloneStrengthOption = None,
    language: LanguageOption = None,
    output_format: OutputFormatOption = None,
    filter: FilterOption = None,
    room: RoomOption = None,
    echo: EchoOption = None,
    background: BackgroundOption = None,
    distance: DistanceOption = None,
    position: PositionOption = None,
    takes: Annotated[int | None, typer.Option("--takes", min=1, max=4, help="How many takes to make.")] = None,
    tab: Annotated[
        str | None, typer.Option("--tab", help="The name of a tab in the app to show the takes in, new or open.")
    ] = None,
    replace: Annotated[bool, typer.Option("--replace", help="Save over the file --name names.")] = False,
    defaults: Annotated[
        bool, typer.Option("--defaults", help="Give a retake the default for each setting left out.")
    ] = False,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    draft: DraftOption = False,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Have a finished text spoken with ElevenLabs, or retake speech, and save it. Deterministic."""
    created = asyncio.run(
        lib.create_elevenlabs_speech(
            name=name,
            text=_text(text, text_file),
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
            tab=tab,
            replace=replace,
            defaults=defaults,
            draft=draft,
            workspace=workspace,
        )
    )
    if json:
        typer.echo(created.model_dump_json(indent=2))
        return
    if created.call.status == "draft":
        typer.echo(_filled_in(created))
        return
    for record in created.saved:
        typer.echo(f"Saved {record.name}: {record.duration_seconds:.2f} s")
    if created.call.error:
        typer.echo(created.call.error, err=True)
    typer.echo(f"Used {sum(take.credits or 0 for take in created.call.takes):g} credits.")


@app.command()
def steer_audio(
    message: Annotated[str, typer.Option("--message", help="What the agent should do.")],
    references: Annotated[
        list[Path] | None, typer.Option("--reference", help="A file for the agent to work from; repeatable.")
    ] = None,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    origin: Annotated[str | None, typer.Option("--origin", help="Who asked, such as app.")] = None,
    run: Annotated[str | None, typer.Option("--run", help=RUN_HELP)] = None,
) -> None:
    """Send a message to an agent produce-audio started in the workspace while it works. Deterministic."""
    lib.steer_audio(message=message, workspace=workspace, origin=origin, run_id=run, references=references)


@app.command()
def cancel_audio(
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    run: Annotated[str | None, typer.Option("--run", help=RUN_HELP)] = None,
) -> None:
    """Stop an agent produce-audio started in the workspace. Deterministic."""
    lib.cancel_audio(workspace=workspace, run_id=run)


@app.command()
def rename_chat(
    name: Annotated[str, typer.Option("--name", help="What to call the chat.")],
    run: Annotated[
        str | None,
        typer.Option(
            "--run",
            help="The ID of any run in the chat, which read-audio-activity prints; only an agent, for its own chat, can "
            "omit it.",
        ),
    ] = None,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
) -> None:
    """Give a chat in the app another name. Deterministic."""
    typer.echo(lib.rename_chat(name=name, run_id=run, workspace=workspace))


@app.command()
def read_audio_activity(
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    after: Annotated[
        str | None, typer.Option("--after", help="The cursor an earlier call printed, to read only what came since.")
    ] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """What the agents produce-audio started did: each request, what its agent did, and how each run ended.
    Deterministic."""
    activity = lib.read_audio_activity(workspace=workspace, after=after)
    if json:
        typer.echo(activity.model_dump_json(indent=2))
        return
    for event in activity.events:
        if event.text:
            kind = event.data.get("kind", event.kind) if event.kind == "agent" else event.kind
            typer.echo(f"{event.time:%Y-%m-%d %H:%M:%S} {event.run_id} {kind}: {event.text}")
    if activity.cursor is None:
        typer.echo("No agent has made audio in this workspace.")
    else:
        going = ", ".join(run.id for run in activity.runs if run.status == "running") or "none"
        typer.echo(f"Runs going: {going}. To read only what comes next, pass --after {activity.cursor}")


@app.command()
def save_sfx(
    name: Annotated[str, typer.Option("--name", help="The path in .audio-production to save it at, ending in .mp3.")],
    take: Annotated[
        str | None, typer.Option("--take", help="The take's generation id, for one made in the workspace.")
    ] = None,
    url: Annotated[
        str | None, typer.Option("--url", help="The take's download_url from ElevenLabs, whole, in place of --take.")
    ] = None,
    replace: Annotated[bool, typer.Option("--replace", help="Save over audio that has the name.")] = False,
    workspace: Annotated[Path | None, typer.Option("--workspace", help=WORKSPACE_HELP)] = None,
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Save a take ElevenLabs made into the workspace's audio, with a record of what made it. Deterministic."""
    record = lib.save_sfx(name=name, take=take, url=url, replace=replace, workspace=workspace)
    typer.echo(record.model_dump_json(indent=2) if json else f"Saved {record.name}: {record.duration_seconds:.2f} s")


@app.command()
def list_intelligence_models(
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """The AI models and reasoning efforts to pick from for model-backed capabilities. Deterministic."""
    listing = lib.list_intelligence_models()
    typer.echo(listing.model_dump_json(indent=2) if json else listing.describe())


@app.command()
def list_agent_providers(
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """The agent providers model-backed capabilities run through, whether each is installed and signed in, and how.
    Deterministic."""
    providers = lib.list_agent_providers()
    typer.echo(providers.model_dump_json(indent=2) if json else providers.describe())


@app.command()
def list_audio_providers(
    json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """The services agents make audio with, such as ElevenLabs, and whether each agent provider is signed in to each.
    Deterministic."""
    providers = lib.list_audio_providers()
    typer.echo(providers.model_dump_json(indent=2) if json else providers.describe())


@app.command()
def sign_in_audio_provider(
    agent_provider: Annotated[
        AgentProvider | None,
        typer.Option(help="The agent provider to sign in; the first installed one when omitted."),
    ] = None,
    audio_provider: Annotated[AudioProvider, typer.Option(help="The service to sign in to.")] = "elevenlabs",
) -> None:
    """Sign an agent provider in to a service agents make audio with. Opens a browser. Deterministic."""
    provider = lib.sign_in_audio_provider(agent_provider=agent_provider, audio_provider=audio_provider)
    typer.echo(f"{provider} is signed in to {audio_provider}.")


@app.command("app")
def app_(
    port: Annotated[int | None, typer.Option(help="The port to bind; a free one is chosen when omitted.")] = None,
    workspace: Annotated[
        Path | None,
        typer.Option(
            "--workspace",
            help="The project's top-level directory, whose audio the app shows; the one opened last when omitted.",
        ),
    ] = None,
) -> None:
    """Serve the app in a browser page on this machine and print its URL.

    The person picks the workspace in it, and it opens on the one opened last. Keeps serving until Ctrl+C. Exits 1
    with the cause and remedy when the port is held.
    """
    app_server = lib.app_server(workspace=workspace)
    typer.echo(app_server.open(port).url)
    try:
        with contextlib.suppress(KeyboardInterrupt):
            app_server.wait(typer.echo)
    finally:
        app_server.close()


@app.command()
def mcp(
    workspace: Annotated[
        Path | None,
        typer.Option(
            "--workspace", help="The project's top-level directory, whose audio the app shows; here when omitted."
        ),
    ] = None,
) -> None:
    """Serve the app's MCP server on stdio, with the app as an MCP App.

    For MCP clients that launch the server themselves. Reads and writes MCP messages on stdin and stdout until the
    client disconnects; prints nothing else to stdout.
    """
    mcp_adapter.run_stdio(workspace)


@app.command()
def manifest() -> None:
    """Print the tool's manifest as JSON."""
    typer.echo(lib.load_manifest().model_dump_json(indent=2))


async def _follow(starting: Coroutine[Any, Any, lib.Run], detach: bool, as_json: bool) -> int:
    """Follow an agent's run to its end, print what it said last and the files it saved, and return the exit code its
    end calls for."""
    run = await starting
    if detach:
        # The run goes on in its own process, so its start is all there is to print.
        _print_event(await anext(run.events()), as_json)
        return 0
    with lib.stopped_by_signals(run):
        async for event in run.events():
            _print_event(event, as_json)
        result = await run.result()
    if not as_json:
        if result.message:
            typer.echo(result.message)
        directory = lib.list_audio(workspace=run.workspace).directory
        made = [call for call in lib.read_audio_activity(workspace=run.workspace).calls if call.run_id == run.run_id]
        for file in (file for call in made for take in call.takes for file in take.files):
            typer.echo(_shown(directory / file))
    return 0 if result.status == "done" else 1


def _print_event(event: RunEvent, as_json: bool) -> None:
    if as_json:
        # ASCII-escaped JSON is UTF-8 on any console encoding, and echo writes the line in one call and flushes it.
        typer.echo(json_module.dumps(event.model_dump(mode="json")))
    elif event.text:
        typer.echo(event.text, err=True)


def _resume_session(typed: str) -> bool | str:
    """`true`, `false`, or a session ID, as typed."""
    lowered = typed.strip().lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    return typed.strip()


def _text(typed: str | None, file: Path | None) -> str | None:
    """What was typed, or what the file holds."""
    if file is None:
        return typed
    if typed is not None:
        raise AudioProductionError("Pass either a text or a file with it, and not both.", "bad-arguments")
    try:
        # A byte order mark some editors write is no part of the text.
        return file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise AudioProductionError(f"{file} could not be read as UTF-8 text: {error}.", "no-such-file") from None


def _shown(path: Path) -> str:
    """A path relative to the working directory when it is inside it, as a person would type it."""
    try:
        return str(path.relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def _options(pairs: list[str]) -> dict[str, JsonValue]:
    """Parse `name=value` pairs, collecting repeated keys into lists."""
    values: dict[str, list[JsonValue]] = {}
    for pair in pairs:
        name, equals, value = pair.partition("=")
        if not equals:
            raise AudioProductionError(
                f"{pair!r} is not an option and its value. Write it as name=value.", "bad-arguments"
            )
        values.setdefault(name, []).append(value)
    return {name: each[0] if len(each) == 1 else each for name, each in values.items()}


def _filled_in(created: AudioCreated) -> str:
    where = f" in the tab {created.tab.name}" if created.tab is not None else ""
    return f"Filled in {created.call.label}{where}. Nothing was made."


def _tab(tab: AppTab, shown: bool = False) -> str:
    """A tab as one line: its id, its name, and its files."""
    name = f"{tab.name} (shown)" if shown else tab.name
    return f"{tab.id}: {name}: {', '.join(tab.audio) or 'no audio'}"


def _size(size_bytes: int) -> str:
    """A file's size as a file manager shows it."""
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def main() -> int:
    # A pipe on Windows defaults to the ANSI code page, which cannot encode much of what an agent writes.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    try:
        app()
    except AudioProductionError as error:
        typer.echo(error, err=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
