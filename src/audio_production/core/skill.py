"""Skill: what the tool tells an agent that has decided to drive it."""

from importlib.metadata import metadata
from importlib.metadata import version as distribution_version
from pathlib import Path

from audio_production.core.manifest import MANIFEST_PATH, load_manifest
from audio_production.schemas import AudioProductionError, Capability, ManifestRequirement

DISTRIBUTION = "audio-production"

# One table drives the skill's capability list, so it cannot drift from what the CLI exposes.
# Every capability added to the library gets a row here, naming the capability's own skill:
# the Markdown in its folder's skills, at `capabilities/<name>/skills/skill_<capability>.md`.
CAPABILITIES = (
    Capability(
        "list-audio",
        "List the audio files in the workspace, with their sizes, and its folders.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_list_audio.md",
    ),
    Capability(
        "view-audio",
        "Show one audio file's duration, and its waveform as peaks.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_view_audio.md",
    ),
    Capability(
        "move-audio",
        "Rename an audio file or move it to another folder, keeping it linked to the chat and prompt that made it.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_move_audio.md",
    ),
    Capability(
        "copy-audio",
        "Copy an audio file in the workspace.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_copy_audio.md",
    ),
    Capability(
        "delete-audio",
        "Move an audio file to the system's trash.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_delete_audio.md",
    ),
    Capability(
        "create-folder",
        "Make a folder in the workspace's audio.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_create_folder.md",
    ),
    Capability(
        "move-folder",
        "Rename a folder of the workspace's audio or move it, with everything in it.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_move_folder.md",
    ),
    Capability(
        "delete-folder",
        "Move a folder and the audio in it to the system's trash.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_delete_folder.md",
    ),
    Capability(
        "import-audio",
        "Copy audio files and folders from anywhere on the machine into the workspace.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_import_audio.md",
    ),
    Capability(
        "relink-audio",
        "Find sounds and recordings renamed or moved outside the tool, and link them to what made them again.",
        model_backed=False,
        skill="capabilities/manage_audio/skills/skill_relink_audio.md",
    ),
    Capability(
        "record-audio",
        "Record everything the computer plays, or a microphone, into the workspace's audio.",
        model_backed=False,
        skill="capabilities/record_audio/skills/skill_record_audio.md",
    ),
    Capability(
        "save-track",
        "Save what one program played in a recording of the computer's audio as an audio file of its own.",
        model_backed=False,
        skill="capabilities/record_audio/skills/skill_save_track.md",
    ),
    Capability(
        "list-recording-devices",
        "List the microphones and other audio inputs that can be recorded.",
        model_backed=False,
        skill="capabilities/record_audio/skills/skill_list_recording_devices.md",
    ),
    Capability(
        "speech-to-text",
        "Transcribe an audio or video file with word-level timestamps.",
        model_backed=False,
        skill="capabilities/speech_to_text/skills/skill_speech_to_text.md",
    ),
    Capability(
        "list-tabs",
        "List the tabs open in the app for the workspace's audio, with their ids and files.",
        model_backed=False,
        skill="capabilities/app/skills/skill_list_tabs.md",
    ),
    Capability(
        "open-tab",
        "Open a tab in the app on some of the workspace's audio, or change an open one, to show the user audio.",
        model_backed=False,
        skill="capabilities/app/skills/skill_open_tab.md",
    ),
    Capability(
        "close-tab",
        "Close a tab in the app.",
        model_backed=False,
        skill="capabilities/app/skills/skill_close_tab.md",
    ),
    Capability(
        "produce-audio",
        "Make sound effects and speech with an agent: it writes the prompts, picks the voices, makes the sounds, and saves "
        "them.",
        model_backed=True,
        skill="capabilities/produce_audio/skills/skill_produce_audio.md",
    ),
    Capability(
        "create-elevenlabs-sfx",
        "Make one sound effect in ElevenLabs from the user's prompt, or retake one, and save it.",
        model_backed=False,
        skill="capabilities/produce_audio/skills/skill_create_elevenlabs_sfx.md",
    ),
    Capability(
        "create-chatgpt-sfx",
        "Make a WAV sound effect with the ChatGPT Sound plugin from a finished prompt, or retake one.",
        model_backed=False,
        skill="capabilities/produce_audio/skills/skill_create_chatgpt_sfx.md",
    ),
    Capability(
        "list-voices",
        "List the user's voices in ElevenLabs, for speech.",
        model_backed=False,
        skill="capabilities/produce_audio/skills/skill_list_voices.md",
    ),
    Capability(
        "create-elevenlabs-speech",
        "Have a finished text spoken by one of the user's ElevenLabs voices, or retake speech, and save it.",
        model_backed=False,
        skill="capabilities/produce_audio/skills/skill_create_elevenlabs_speech.md",
    ),
    Capability(
        "steer-audio",
        "Send a message to a produce-audio agent while it works.",
        model_backed=False,
        skill="capabilities/produce_audio/skills/skill_steer_audio.md",
    ),
    Capability(
        "cancel-audio",
        "Stop a produce-audio agent.",
        model_backed=False,
        skill="capabilities/produce_audio/skills/skill_cancel_audio.md",
    ),
    Capability(
        "rename-chat",
        "Give a chat in the app, which is a produce-audio request and those that went on from it, another name.",
        model_backed=False,
        skill="capabilities/produce_audio/skills/skill_rename_chat.md",
    ),
    Capability(
        "read-audio-activity",
        "Read what the produce-audio agents did: their runs, the events, and the audio provider calls.",
        model_backed=False,
        skill="capabilities/produce_audio/skills/skill_read_audio_activity.md",
    ),
    Capability(
        "save-sfx",
        "Save a take ElevenLabs made into the workspace's audio, with a record of what made it.",
        model_backed=False,
        skill="capabilities/produce_audio/skills/skill_save_sfx.md",
    ),
    Capability(
        "list-intelligence-models",
        "List the models and reasoning efforts for model-backed capabilities.",
        model_backed=False,
        skill="capabilities/intelligence_models/skills/skill_list_intelligence_models.md",
    ),
    Capability(
        "list-agent-providers",
        "List the agent providers model-backed capabilities run through: installed, signed in, and how.",
        model_backed=False,
        skill="capabilities/agent_providers/skills/skill_list_agent_providers.md",
    ),
    Capability(
        "list-audio-providers",
        "List the services agents make audio with, such as ElevenLabs, and which agent providers are signed in.",
        model_backed=False,
        skill="capabilities/audio_providers/skills/skill_list_audio_providers.md",
    ),
    Capability(
        "sign-in-audio-provider",
        "Sign an agent provider in to a service agents make audio with, in the user's terminal and browser.",
        model_backed=False,
        skill="capabilities/audio_providers/skills/skill_sign_in_audio_provider.md",
    ),
    Capability(
        "app",
        "Serve the app in a browser page on this machine.",
        model_backed=False,
        skill="capabilities/app/skills/skill_app.md",
    ),
    Capability(
        "mcp",
        "Serve the app over stdio as an MCP App, so a session can show it inline or in a browser.",
        model_backed=False,
        skill="adapters/skills/skill_mcp.md",
    ),
    Capability(
        "manifest", "Print the tool's manifest as JSON.", model_backed=False, skill="core/skills/skill_manifest.md"
    ),
)

# Paths relative to the skill directory. Both ship inside the package, so both resolve after installation.
SKILL_RESOURCES = ("SMART_TOOL.md", "lib.py")


def skill_directory() -> Path:
    """The installed package root, resolved at runtime, where the tool's own files live."""
    return MANIFEST_PATH.parent.resolve()


def version() -> str:
    """The installed package's version, from its metadata."""
    return distribution_version(DISTRIBUTION)


def repository_url() -> str | None:
    """The tool's canonical source, from the package metadata, or None when the package declares none."""
    for entry in metadata(DISTRIBUTION).get_all("Project-URL") or []:
        label, _, url = str(entry).partition(",")
        if label.strip().lower() == "repository":
            return url.strip()
    return None


def capability(name: str) -> Capability:
    """The capability that answers to `name`, as the skill and the CLI both present it."""
    for entry in CAPABILITIES:
        if entry.name == name:
            return entry
    known = ", ".join(entry.name for entry in CAPABILITIES)
    raise AudioProductionError(
        f"'{name}' is not a capability of this tool. The capabilities are: {known}.", "no-such-capability"
    )


def skill_resources() -> list[str]:
    """The files the skill lists, as paths relative to the skill directory."""
    return _installed(SKILL_RESOURCES)


def skill(capability: str | None = None) -> str:
    """The tool's skill, or one capability's skill when named."""
    if capability is None:
        return _tool_skill()
    return _capability_skill(capability)


def _tool_skill() -> str:
    """The tool's skill: the manifest body, its prerequisites, the capability list, and where the tool's files are."""
    manifest = load_manifest()
    body = [
        manifest.body,
        "",
        *_prerequisites(manifest.requires),
        "## Capabilities",
        "",
        f"Each has its own skill: `{manifest.name} <capability> --help`.",
        "",
    ]
    for entry in CAPABILITIES:
        kind = "model-backed" if entry.model_backed else "deterministic"
        body.append(f"- `{entry.name}` [{kind}] -- {entry.summary}")
    return _document(manifest.name, [], manifest.name, body, skill_resources())


def _prerequisites(requires: list[ManifestRequirement]) -> list[str]:
    """The manifest's `requires` as a section of the skill, so prerequisites are written once, in the frontmatter."""
    if not requires:
        return []
    lines = ["## Prerequisites", ""]
    for requirement in requires:
        optional = " (optional)" if requirement.optional else ""
        lines.append(f"- `{requirement.name}`{optional}: {requirement.purpose} See {requirement.install}")
    return [*lines, ""]


def _capability_skill(name: str) -> str:
    """One capability's skill: the same shape as the tool's, scoped to what it takes, returns, and fails on."""
    entry = capability(name)
    tool = load_manifest().name
    # The body and the resources are checked together, so neither can name a file the package does not ship.
    body_path, *resources = _installed((entry.skill, *entry.resources))
    kind = "Model-backed." if entry.model_backed else "Deterministic."
    body = [kind, "", (skill_directory() / body_path).read_text(encoding="utf-8").strip()]
    return _document(
        f"{tool} {entry.name}",
        [f"Part of `{tool}`; `{tool} --help` is the tool's skill."],
        f"{tool} {entry.name}",
        body,
        resources,
    )


def _document(name: str, header: list[str], heading: str, body: list[str], resources: list[str]) -> str:
    """Render one skill, so the tool's and a capability's cannot drift apart in shape."""
    repository = repository_url()
    lines = [f'<skill_content name="{name}">', f"Skill directory: {skill_directory()}"]
    # A caller that can run the tool cannot always read its files, so the canonical source stands in for them.
    if repository:
        lines.append(f"Repository: {repository}")
    lines.append(f"Version: {version()}")
    lines.append("Relative paths in this skill are relative to the skill directory.")
    lines += header
    lines += ["", f"# {heading}", "", *body]
    if resources:
        lines += ["", "<skill_resources>"]
        lines += [f"  <file>{path}</file>" for path in resources]
        lines.append("</skill_resources>")
    lines.append("</skill_content>")
    return "\n".join(lines)


def _installed(paths: tuple[str, ...]) -> list[str]:
    """The given paths, checked against the installed package so a skill can never name a file that is not there."""
    root = skill_directory()
    missing = [path for path in paths if not (root / path).is_file()]
    if missing:
        raise AudioProductionError(
            f"The skill names files that are not in the installed package: {', '.join(missing)}. "
            f"Ship them under {root} or drop them from the skill."
        )
    return list(paths)
