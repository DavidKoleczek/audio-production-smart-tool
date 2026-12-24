"""What the agent that makes sound effects is told: the templates in prompts/, and the text that fills them."""

from collections.abc import Sequence
from pathlib import Path
from string import Template
from textwrap import dedent

from audio_production.capabilities.produce_sfx.activity import RunActivity
from audio_production.capabilities.produce_sfx.agent_setup.agent_request import (
    prompting_skill,
    prompting_skill_directory,
)
from audio_production.capabilities.produce_sfx.storage.calls import COMMANDS
from audio_production.core.skill import skill
from audio_production.schemas import AppTabs, AudioProvider, RunRecord, SfxParameters
from audio_production.shared.runs import store
from audio_production.shared.runs.references import audio_name, files

PROMPTS = Path(__file__).parent / "prompts"
NEW = Template((PROMPTS / "new.md").read_text(encoding="utf-8"))
# A resumed session's prompt, with the same fields as NEW has in its workflow. They are said again each turn, since
# the person can pick other parameters and change the workspace's audio between turns.
RESUME = Template((PROMPTS / "resume.md").read_text(encoding="utf-8"))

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
MORE_CHAT = "({count} earlier requests are left out. `audio-production read-sfx-activity --json` has them.)"
USER_SAID = "User: {text}"
AGENT_SAID = "Agent: {text}"
MADE = "Sounds made:"
SOUND = '{name}, from the prompt "{prompt}"'
STOPPED = "(The user stopped the agent before it was done.)"
FAILED = "(The agent ended before it was done: {error})"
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
TAKES_PICKED = "--takes {value}"
LISTENS = (
    "Listen to each sound you made, with a tool that lets you listen if you have one, and check it against the request. "
    "If a completed sound misses the request, revise its prompt and retake it once. Report any remaining problems."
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
# The skill's directory goes with it, since a skill names its files relative to it.
GUIDELINES = '<guidelines skill="{name}" directory="{directory}">\n{text}\n</guidelines>'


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
        for event in events:
            if event.kind == "steered" and event.data["error"] is None:
                given = files(run_folder, event.data.get("references", []), workspace)
                lines += _user_said(event.data["message"], given, workspace)
            elif event.kind == "agent" and event.data["kind"] == "message" and event.text.strip():
                lines.append(AGENT_SAID.format(text=event.text))
        sounds = [call for call in calls if any(take.files for take in call.takes)]
        if sounds:
            lines += [MADE, *(SAID_ITEM + SOUND.format(name=call.label, prompt=call.prompt) for call in sounds)]
        if run.status == "cancelled":
            lines.append(STOPPED)
        elif run.status != "done":
            lines.append(FAILED.format(error=run.error))
    return CHAT.format(chat="\n".join(lines))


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


def picks(parameters: SfxParameters, takes: int | None) -> str:
    """What the person picked for the request's sounds, as lines under the step that makes them."""
    parts: list[str] = []
    if parameters.duration_seconds is not None:
        parts.append(DURATION_PICKED.format(value=parameters.duration_seconds))
    if parameters.loop is not None:
        parts.append(LOOP_PICKED if parameters.loop else NO_LOOP_PICKED)
    if parameters.prompt_influence is not None:
        parts.append(INFLUENCE_PICKED.format(value=parameters.prompt_influence))
    if takes is not None:
        parts.append(TAKES_PICKED.format(value=takes))
    picked = PICKED + "".join(f"\n{ITEM}{part}" for part in parts) if parts else ""
    return ("" if takes is not None else ONE_TAKE) + picked


def checking(hears: bool) -> str:
    return LISTENS if hears else CANNOT_LISTEN


def _guide(provider: AudioProvider) -> str:
    directory = prompting_skill_directory(provider)
    guidelines = GUIDELINES.format(name=directory.name, directory=directory, text=prompting_skill(provider))
    return f"{guidelines}\n\n<tool_information>\n{skill(COMMANDS[provider])}\n</tool_information>"


def _commands(selected: AudioProvider) -> dict[str, str]:
    """The command of the audio provider the user selected, and the other's, as the templates name them."""
    [other] = [command for provider, command in COMMANDS.items() if provider != selected]
    return {"command": COMMANDS[selected], "other": other}


def new(
    request: str,
    chat_block: str,
    attached: str,
    audio_block: str,
    tabs_block: str,
    picked: str,
    hears: bool,
    workspace: Path,
    provider: AudioProvider = "elevenlabs",
) -> str:
    return NEW.substitute(
        request=request,
        chat=chat_block,
        references=attached,
        audio=audio_block,
        tabs=tabs_block,
        picks=picked,
        checking=checking(hears),
        workspace=str(workspace),
        guide="\n\n".join(_guide(each) for each in COMMANDS),
        **_commands(provider),
    )


def resume(
    request: str,
    attached: str,
    audio_block: str,
    tabs_block: str,
    picked: str,
    hears: bool,
    provider: AudioProvider = "elevenlabs",
) -> str:
    return RESUME.substitute(
        request=request,
        references=attached,
        audio=audio_block,
        tabs=tabs_block,
        picks=picked,
        checking=checking(hears),
        **_commands(provider),
    )
