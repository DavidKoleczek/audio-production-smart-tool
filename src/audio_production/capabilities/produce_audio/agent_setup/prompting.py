"""What the agent that makes sounds is told: the templates in prompts/, and the text that fills them."""

from collections.abc import Sequence
from pathlib import Path
from string import Template
from textwrap import dedent

from audio_production.capabilities.produce_audio.activity import RunActivity
from audio_production.capabilities.produce_audio.agent_setup.agent_request import SPEECH_SKILL, sfx_skill
from audio_production.capabilities.produce_audio.storage import transcripts
from audio_production.capabilities.produce_audio.storage.calls import COMMANDS, SPEECH_COMMAND
from audio_production.schemas import (
    AppTabs,
    AudioCall,
    AudioProvider,
    RequestKind,
    RunRecord,
    SfxParameters,
    SpeechParameters,
    Voices,
)
from audio_production.shared.runs import store
from audio_production.shared.runs.references import audio_name, files

PROMPTS = Path(__file__).parent / "prompts"
NEW = Template((PROMPTS / "new.md").read_text(encoding="utf-8"))
# A resumed session's prompt, with the same fields as NEW has in its workflow. They are said again each turn, since
# the person can pick other parameters and change the workspace's audio between turns.
RESUME = Template((PROMPTS / "resume.md").read_text(encoding="utf-8"))
# The same two for a request that is not for sounds of a kind, which has another workflow.
CHAT_NEW = Template((PROMPTS / "chat.md").read_text(encoding="utf-8"))
CHAT_RESUME = Template((PROMPTS / "chat_resume.md").read_text(encoding="utf-8"))
# What each kind of sound is made with, which all of them have.
KINDS = Template((PROMPTS / "kinds.md").read_text(encoding="utf-8").strip())
# How to work, which a session is told once, when it starts.
GUIDELINES = Template((PROMPTS / "guidelines.md").read_text(encoding="utf-8").strip())

# How many of the workspace's audio files the agent is told of by name.
AUDIO_NAMED = 100
# How many of a chat's runs a new session in it is told of, the latest.
RUNS_TOLD = 20
CHAT = """

It goes on from a chat the user had with another agent. You do not remember it, so this is what was said in it and the sounds that came of it:
<chat>
{chat}
</chat>

To change one of those sounds, use its name without the extension and its tab. Include the prompt when changing providers."""
MORE_CHAT = "({count} earlier requests are left out. `audio-production read-audio-activity --json` has them.)"
USER_SAID = "User: {text}"
AGENT_SAID = "Agent: {text}"
MADE = "Sounds made:"
SOUND = '{name}, from the prompt "{prompt}"'
SPEECH = '{name}, said by {voice}: "{text}"'
STOPPED = "(The user stopped the agent before it was done.)"
FAILED = "(The agent ended before it was done: {error})"
TRANSCRIPT = """

The user gave this transcript, whose words are to be spoken exactly:
<transcript>
{transcript}
</transcript>

`create-elevenlabs-speech` speaks all of it when you leave out its `--text`. To make it in several files, pass a passage of it to each, word for word. Add a [tag] only where the request asks for a delivery. A text with other words is refused."""
TRANSCRIPT_BEFORE = "the transcript to speak, kept in {path}"
ATTACHED = "The user attached these references. Open each one, and decide how it helps with what they asked for:"
OWN_AUDIO = "{name}, in the workspace's audio"
HEAR_REFERENCES = "Hear one that is audio or video with your `listen` tool, by its path here."
CANNOT_HEAR_REFERENCES = (
    "You cannot hear one that is audio. Go by its name and what the user says of it, and say in your summary that you "
    "did not listen to it."
)
IMPORT_REFERENCES = (
    "Those with a whole path are not in the workspace's audio. Bring one in with `audio-production import-audio <path>` "
    "only when the user asks to have it there."
)
NO_AUDIO = "The workspace has no audio yet."
AUDIO = "The audio the workspace has, each by its path in .audio-production:"
MORE_AUDIO = "and {count} more, which `audio-production list-audio` prints."
# How many of the audio files and folders renamed or deleted since the last turn the agent is told of.
MOVES_NAMED = 50
MOVED = "These were renamed or deleted since an earlier request. Use the names they have now:"
RENAMED = "{name} is now {now}"
DELETED = "{name} was deleted"
NO_TABS = "No tab has audio in it yet."
TABS = "The tabs open in the app, by name, each with its audio:"
SHOWN = "{name} (the user is on it)"
# How many of a tab's audio files the agent is told of by name.
TAB_AUDIO_NAMED = 20
MORE_TAB_AUDIO = "and {count} more"
PICKED = " The user chose these settings for the generation, which the commands use for every sound. Pass another only where the request asks for it:"
ONE_TAKE = " Make 1 take of each sound, unless the request asks for more."
DURATION_PICKED = "--duration-seconds {value:g}"
INFLUENCE_PICKED = "--prompt-influence {value:g}"
LOOP_PICKED = "--loop"
NO_LOOP_PICKED = "--no-loop"
VOICE_PICKED = '--voice "{value}"'
SPEECH_PICKED = "--{flag} {value}"
TAKES_PICKED = "--takes {value}"
KIND_PICKED: dict[RequestKind, str] = {
    "sfx": " The user asked for sound effects, so make those unless the request says otherwise.",
    "speech": " The user asked for speech, so make that unless the request says otherwise.",
    "chat": " The user chose to just chat, so make none that the message does not ask for.",
}
SKILL = "  - `{command}`: the skill `{name}`, at {path}"
VOICES = "  - The user's voices, for `--voice`:"
NO_VOICES = (
    "  - The user has no voices yet, so speech cannot be made. When the request asks for it, tell them to make a voice in "
    "ElevenLabs, or save one from its library there."
)
VOICES_UNKNOWN = "  - Speech cannot be made now. When the request asks for it, tell the user why: {problem}"
DRAFT = (
    " The user wants each sound filled in and not made: every command keeps what you pass as a form in its tab, which the "
    "user looks over and has made, so nothing is charged. Make no sound another way."
)
DRAFTED = (
    "Check that each command says it filled its sound in. There is nothing to hear yet, so say in your summary that they "
    "are filled in, and not that they are made."
)
LISTENS = (
    "Listen to each sound you made, with a tool that lets you listen if you have one, and check it against the request. "
    "If a completed sound misses the request, revise its prompt or its settings and retake it once. Report any remaining "
    "problems."
)
CANNOT_LISTEN = (
    "You cannot hear audio. Check each sound you made with `audio-production view-audio --name <name> --json`, which "
    "gives its duration and how loud it is over time, and say in your summary that you did not listen to it."
)
# Where a line of the list under a step of the workflow starts, and where the lines under it do.
ITEM = "   - "
UNDER = "     "
# Where a line of the list under what was said in a chat starts.
SAID_ITEM = "  - "


def told(earlier: list[RunRecord]) -> list[RunRecord]:
    """Those of a chat's runs that a new session in it is told of."""
    return earlier[-RUNS_TOLD:]


def chat(runs: list[RunActivity], left_out: int, folder: Path, workspace: Path) -> str:
    """The chat a new session goes on in, whose runs are kept in `folder`, to follow the request; empty for a new chat."""
    if not runs:
        return ""
    lines = [MORE_CHAT.format(count=left_out)] if left_out > 0 else []
    for run, events, calls in runs:
        run_folder = store.run_folder(folder, run.id)
        lines += _user_said(run.prompt, files(run_folder, run.request.get("references", []), workspace), workspace)
        if run.request.get("transcript"):
            lines.append(SAID_ITEM + TRANSCRIPT_BEFORE.format(path=run_folder / transcripts.TRANSCRIPT))
        for event in events:
            if event.kind == "steered" and event.data["error"] is None:
                given = files(run_folder, event.data.get("references", []), workspace)
                lines += _user_said(event.data["message"], given, workspace)
            elif event.kind == "agent" and event.data["kind"] == "message" and event.text.strip():
                lines.append(AGENT_SAID.format(text=event.text))
        sounds = [call for call in calls if any(take.files for take in call.takes)]
        if sounds:
            lines += [MADE, *(SAID_ITEM + _made(call) for call in sounds)]
        if run.status == "cancelled":
            lines.append(STOPPED)
        elif run.status != "done":
            lines.append(FAILED.format(error=run.error))
    return CHAT.format(chat="\n".join(lines))


def _made(call: AudioCall) -> str:
    if call.speech is not None:
        return SPEECH.format(name=call.label, voice=call.speech.voice, text=call.prompt)
    return SOUND.format(name=call.label, prompt=call.prompt)


def _user_said(text: str, given: list[Path], workspace: Path) -> list[str]:
    return [USER_SAID.format(text=text), *(SAID_ITEM + _named(file, workspace) for file in given)]


def references(attached: list[Path], hears: bool, workspace: Path) -> str:
    """The files that came with a request, as lines under the workflow's first step; empty when none did. The audio of
    `workspace` is by the name its commands take."""
    if not attached:
        return ""
    hearing = HEAR_REFERENCES if hears else CANNOT_HEAR_REFERENCES
    lines = [ITEM + ATTACHED, *(f"{UNDER}- {_named(file, workspace)}" for file in attached), ITEM + hearing]
    if any(audio_name(file, workspace) is None for file in attached):
        lines.append(ITEM + IMPORT_REFERENCES)
    return "".join(f"\n{line}" for line in lines)


def _named(file: Path, workspace: Path) -> str:
    """What the agent knows a file it was given by: its path, or the name of the workspace's own audio."""
    name = audio_name(file, workspace)
    return str(file) if name is None else OWN_AUDIO.format(name=name)


def steered(message: str, attached: list[Path], hears: bool, workspace: Path) -> str:
    """A message to the agent while it works, with the files that came with it."""
    return f"{message}\n{dedent(references(attached, hears, workspace))}" if attached else message


def audio(names: list[str], moves: Sequence[tuple[str, str | None]] = ()) -> str:
    """The audio the workspace has, and what of it was renamed or deleted since the agent last knew of it, as lines under
    the workflow's first step."""
    lines = [ITEM + AUDIO, *(UNDER + f"- {name}" for name in names[:AUDIO_NAMED])] if names else [ITEM + NO_AUDIO]
    if len(names) > AUDIO_NAMED:
        lines.append(UNDER + f"- {MORE_AUDIO.format(count=len(names) - AUDIO_NAMED)}")
    if moves:
        lines.append(ITEM + MOVED)
    for name, now in moves[-MOVES_NAMED:]:
        lines.append(f"{UNDER}- {(DELETED if now is None else RENAMED).format(name=name, now=now)}")
    return "\n".join(lines)


def tabs(open_tabs: AppTabs | None) -> str:
    """The app's tabs that have audio, as lines under the step that picks the tab a sound goes in."""
    lines: list[str] = []
    for tab in open_tabs.tabs if open_tabs is not None else []:
        if tab.audio:
            name = SHOWN.format(name=tab.name) if open_tabs is not None and tab.id == open_tabs.active else tab.name
            more = len(tab.audio) - TAB_AUDIO_NAMED
            named = [*tab.audio[:TAB_AUDIO_NAMED], *([MORE_TAB_AUDIO.format(count=more)] if more > 0 else [])]
            lines.append(f"{UNDER}- {name}: {', '.join(named)}")
    return "\n".join([ITEM + TABS, *lines] if lines else [ITEM + NO_TABS])


def picks(
    parameters: SfxParameters, takes: int | None, speech: SpeechParameters | None = None, voice: str | None = None
) -> str:
    """What the person picked for the request's sounds, as lines under the step that makes them."""
    parts: list[str] = []
    if parameters.duration_seconds is not None:
        parts.append(DURATION_PICKED.format(value=parameters.duration_seconds))
    if parameters.loop is not None:
        parts.append(LOOP_PICKED if parameters.loop else NO_LOOP_PICKED)
    if parameters.prompt_influence is not None:
        parts.append(INFLUENCE_PICKED.format(value=parameters.prompt_influence))
    if voice is not None:
        parts.append(VOICE_PICKED.format(value=voice))
    if speech is not None:
        parts += [
            SPEECH_PICKED.format(flag=field.replace("_", "-"), value=value)
            for field, value in speech.model_dump(exclude_none=True).items()
        ]
    if takes is not None:
        parts.append(TAKES_PICKED.format(value=takes))
    picked = PICKED + "".join(f"\n{ITEM}{part}" for part in parts) if parts else ""
    return ("" if takes is not None else ONE_TAKE) + picked


def kinds(provider: AudioProvider, voices: Voices | None, problem: str | None = None) -> str:
    """What each kind of sound is made with: its command, `provider` being the one the user selected for sound effects,
    its skill, and for speech the user's voices, or the problem that kept them from being read."""
    [other] = [command for each, command in COMMANDS.items() if each != provider]
    if voices is None:
        listed = VOICES_UNKNOWN.format(problem=problem)
    elif not voices.voices:
        listed = NO_VOICES
    else:
        listed = "\n".join([VOICES, *(f"    {line}" for line in voices.describe().splitlines())])
    return KINDS.substitute(
        command=COMMANDS[provider],
        other=other,
        speech=SPEECH_COMMAND,
        skills="\n".join(_skill(command, sfx_skill(each)) for each, command in COMMANDS.items()),
        speech_skill=_skill(SPEECH_COMMAND, SPEECH_SKILL),
        voices=listed,
    )


def _skill(command: str, directory: Path) -> str:
    return SKILL.format(command=command, name=directory.name, path=directory / "SKILL.md")


def checking(hears: bool, draft: bool) -> str:
    if draft:
        return DRAFTED
    return LISTENS if hears else CANNOT_LISTEN


def _asked_for(kind: RequestKind | None, draft: bool) -> str:
    """What the person chose the request to be for, to follow the step that makes the sounds."""
    return (KIND_PICKED[kind] if kind is not None else "") + (DRAFT if draft else "")


def new(
    request: str,
    transcript: str | None,
    chat_block: str,
    attached: str,
    audio_block: str,
    tabs_block: str,
    kind: RequestKind | None,
    picked: str,
    kinds_block: str,
    hears: bool,
    workspace: Path,
    draft: bool = False,
) -> str:
    return (CHAT_NEW if kind == "chat" else NEW).substitute(
        request=request,
        transcript=_transcript(transcript),
        chat=chat_block,
        references=attached,
        audio=audio_block,
        tabs=tabs_block,
        kind=_asked_for(kind, draft),
        picks=picked,
        kinds=kinds_block,
        checking=checking(hears, draft),
        guidelines=GUIDELINES.substitute(workspace=str(workspace)),
    )


def resume(
    request: str,
    transcript: str | None,
    attached: str,
    audio_block: str,
    tabs_block: str,
    kind: RequestKind | None,
    picked: str,
    kinds_block: str,
    hears: bool,
    draft: bool = False,
) -> str:
    return (CHAT_RESUME if kind == "chat" else RESUME).substitute(
        request=request,
        transcript=_transcript(transcript),
        references=attached,
        audio=audio_block,
        tabs=tabs_block,
        kind=_asked_for(kind, draft),
        picks=picked,
        kinds=kinds_block,
        checking=checking(hears, draft),
    )


def _transcript(transcript: str | None) -> str:
    return "" if transcript is None else TRANSCRIPT.format(transcript=transcript)
