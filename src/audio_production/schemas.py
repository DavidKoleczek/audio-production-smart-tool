from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple, get_args

from pydantic import AfterValidator, BaseModel, Field

SEMVER_PATTERN = r"^\d+\.\d+\.\d+$"
SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"

ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max", "ultra", "persistent"]
AgentProvider = Literal["codex", "claude"]
# Also the order an agent provider is picked in when none is named.
AGENT_PROVIDERS: tuple[AgentProvider, ...] = ("codex", "claude")

DEFAULT_INTELLIGENCE_MODELS: dict[AgentProvider, str] = {
    "codex": "gpt-6.3-astra",
    "claude": "claude-opus-5-6",
}
DEFAULT_REASONING_EFFORTS: dict[AgentProvider, ReasoningEffort] = {
    "codex": "medium",
    "claude": "medium",
}
REASONING_EFFORTS: tuple[ReasoningEffort, ...] = get_args(ReasoningEffort)
CODEX_EFFORTS_WITHOUT_PERSISTENT = tuple(effort for effort in REASONING_EFFORTS if effort != "persistent")
# The reasoning efforts each agent provider takes, for a model the tool does not list.
PROVIDER_REASONING_EFFORTS: dict[AgentProvider, tuple[ReasoningEffort, ...]] = {
    "codex": REASONING_EFFORTS,
    "claude": ("low", "medium", "high", "xhigh", "max"),
}


class AudioProductionError(Exception):
    """Raised for any failure the library can name and explain how to fix.

    `reason` is a stable name for the failure, for code that acts on it.
    """

    def __init__(self, message: str, reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason


# region: Manifest


class ManifestRequirement(BaseModel):
    """One environment prerequisite; `install` references documentation, never a command."""

    name: str
    purpose: str
    install: str
    optional: bool = False


class Manifest(BaseModel):
    """The structured form of SMART_TOOL.md."""

    smart_tool_format: int
    name: str = Field(pattern=SLUG_PATTERN)
    version: str = Field(pattern=SEMVER_PATTERN)
    description: str
    use_cases: list[str]
    platforms: list[str]
    requires: list[ManifestRequirement] = Field(default_factory=list)
    body: str = Field(description="The Markdown below the frontmatter: the skill `--help` renders")


# endregion

# region: Skill


class Capability(NamedTuple):
    """One capability of the tool: its line in the skill's capability list and its own skill."""

    name: str
    summary: str
    model_backed: bool
    skill: str  # the capability's skill body, a Markdown file relative to the skill directory
    resources: tuple[str, ...] = ()  # the files that skill refers to, relative to the skill directory


# endregion

# region: Intelligence models


class IntelligenceModel(BaseModel):
    """One AI model a model-backed capability can run on, and the reasoning efforts it takes."""

    agent_provider: AgentProvider
    id: str = Field(description="The agent provider's own model ID")
    label: str
    reasoning_efforts: list[ReasoningEffort]
    hearing: bool = Field(description="Whether the model hears audio a tool returns, so it can listen to what it made")


def _model(
    agent_provider: AgentProvider,
    id: str,
    label: str,
    efforts: tuple[ReasoningEffort, ...] | None = None,
    hearing: bool = False,
) -> IntelligenceModel:
    return IntelligenceModel(
        agent_provider=agent_provider,
        id=id,
        label=label,
        reasoning_efforts=list(efforts if efforts is not None else PROVIDER_REASONING_EFFORTS[agent_provider]),
        hearing=hearing,
    )


# The models model-backed capabilities support, in the order they are listed. Claude Code hands an agent the audio a
# tool returns as a note that it was saved to a file, so no Claude model hears it.
INTELLIGENCE_MODELS: tuple[IntelligenceModel, ...] = (
    _model("codex", "gpt-6.3-astra", "GPT-6.3 Astra", hearing=True),
    _model("codex", "gpt-6.2-sol", "GPT-6.2 Sol", CODEX_EFFORTS_WITHOUT_PERSISTENT),
    _model("codex", "gpt-6.2-astra", "GPT-6.2 Astra", CODEX_EFFORTS_WITHOUT_PERSISTENT),
    _model("codex", "gpt-6.1-sol", "GPT-6.1 Sol", CODEX_EFFORTS_WITHOUT_PERSISTENT),
    _model("codex", "gpt-6.1-terra", "GPT-6.1 Terra", CODEX_EFFORTS_WITHOUT_PERSISTENT),
    _model("codex", "gpt-6-astra", "GPT-6 Astra", CODEX_EFFORTS_WITHOUT_PERSISTENT),
    _model("claude", "claude-opus-5-6", "Claude Opus 5.6"),
    _model("claude", "claude-opus-5-5", "Claude Opus 5.5"),
    _model("claude", "claude-sonnet-5-5", "Claude Sonnet 5.5"),
    _model("claude", "claude-fable-5-2", "Claude Fable 5.2"),
)


class IntelligenceChoice(BaseModel):
    """What runs a model-backed capability: the agent provider, the AI model, and the reasoning effort."""

    agent_provider: AgentProvider
    model: str
    reasoning_effort: ReasoningEffort


class IntelligenceModels(BaseModel):
    """The AI models to pick from for model-backed capabilities."""

    models: list[IntelligenceModel] = Field(description="Those of the agent providers that are installed")
    default: IntelligenceChoice = Field(
        description="What a model-backed capability runs with when given no agent provider, model, or reasoning effort"
    )
    default_reasoning_efforts: dict[AgentProvider, ReasoningEffort] = Field(
        description="What each agent provider's models run at when given no reasoning effort"
    )

    def describe(self) -> str:
        """The default as the flags to pass, then one model per line, in far fewer tokens than JSON."""
        default = self.default
        flags = f"--agent-provider {default.agent_provider} --model {default.model}"
        lines = [f"Default: {flags} --reasoning-effort {default.reasoning_effort}", ""]
        for model in self.models:
            hearing = "; hearing" if model.hearing else ""
            lines.append(
                f"- {model.agent_provider} {model.id} ({model.label}): {', '.join(model.reasoning_efforts)}{hearing}"
            )
        if not self.models:
            lines.append("No agent provider is installed, so no models are listed.")
        return "\n".join(lines)


# endregion

# region: Agent providers


class AgentProviderStatus(BaseModel):
    """One agent provider on this machine: whether it is installed, and whether and how it is signed in."""

    agent_provider: AgentProvider
    installed: bool = Field(description="Whether the tool was installed with it, and so with its runtime")
    signed_in: bool = Field(description="Whether its runtime has credentials to run with")
    signed_in_with: str | None = Field(
        description="How, in the runtime's own words, such as ChatGPT, an API key, or a cloud provider; None "
        "when not signed in"
    )
    problem: str | None = Field(description="What keeps it from running and how to fix that; None when it can run")


class AgentProviders(BaseModel):
    """Every agent provider the model-backed capabilities can run through, in `AGENT_PROVIDERS` order."""

    agent_providers: list[AgentProviderStatus]

    def describe(self) -> str:
        """One line for each agent provider, for a person or an agent to read."""
        lines = []
        for status in self.agent_providers:
            if status.signed_in:
                lines.append(f"- {status.agent_provider}: signed in with {status.signed_in_with}")
            else:
                standing = "installed, not signed in" if status.installed else "not installed"
                lines.append(f"- {status.agent_provider}: {standing}. {status.problem}")
        return "\n".join(lines)


# endregion

# region: Audio providers

AudioProvider = Literal["elevenlabs", "chatgpt"]
AUDIO_PROVIDERS: tuple[AudioProvider, ...] = get_args(AudioProvider)


class AudioProviderSignIn(BaseModel):
    """Whether one agent provider is signed in to an audio provider, so its agents can make audio there."""

    agent_provider: AgentProvider
    signed_in: bool
    sign_in: str = Field(description="The command that signs it in, run once in a terminal")
    problem: str | None = Field(
        description="What kept the agent provider from being asked, such as it not being installed; None when it was"
    )


class AudioProviderStatus(BaseModel):
    """One service the tool's agents make audio with, and whether each agent provider is signed in to it."""

    audio_provider: AudioProvider
    mcp_server: str = Field(description="The MCP server address or connector name")
    agent_providers: list[AudioProviderSignIn] = Field(
        description="One entry per connection. ChatGPT uses Codex for every agent."
    )


class AudioProviders(BaseModel):
    """Every audio provider, in `AUDIO_PROVIDERS` order."""

    audio_providers: list[AudioProviderStatus]

    def describe(self) -> str:
        """A line for each audio provider, and under it one for each agent provider, for a person or an agent to
        read."""
        lines = []
        for provider in self.audio_providers:
            lines.append(f"- {provider.audio_provider}: MCP server {provider.mcp_server}")
            for status in provider.agent_providers:
                if status.problem is not None:
                    standing = f"not asked. {status.problem}"
                elif status.signed_in:
                    standing = "signed in"
                else:
                    standing = f"not signed in. Sign in with `{status.sign_in}`"
                lines.append(f"  - {status.agent_provider}: {standing}")
        return "\n".join(lines)


# endregion

# region: Audio

# The folder in a workspace, the top-level directory of the user's project, that holds the audio and the tool's data.
AUDIO_FOLDER = ".audio-production"
# The extensions an audio file's name can end in.
AUDIO_SUFFIXES = (".wav", ".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".aiff", ".aif", ".wma")
DEFAULT_BINS = 200
Fraction = Annotated[float, Field(ge=0, le=1)]


class AudioSummary(BaseModel):
    """An audio file in a workspace."""

    name: str = Field(description="Its path in the directory, with forward slashes")
    size_bytes: int
    modified: datetime = Field(description="When the file was last written")
    tracks: list[str] = Field(
        default_factory=list,
        description="For a recording of what the computer plays, the programs that played in it, in the order they were "
        "first heard. What each played is kept as a track of its own",
    )


class AudioListing(BaseModel):
    """Every audio file in a workspace, in name order, and its folders."""

    workspace: Path = Field(description="The top-level directory of the user's project")
    directory: Path = Field(description=f"Where its audio is kept: its {AUDIO_FOLDER}")
    data_directory: Path = Field(description="Where the tool keeps its data for the audio")
    audio: list[AudioSummary]
    folders: list[str] = Field(
        description="Every folder in the directory, by its path with forward slashes, whether or not it holds audio"
    )


class AudioView(BaseModel):
    """An audio file's duration, and its waveform as peaks."""

    name: str
    track: str | None = Field(default=None, description="The program whose track this is of; None for the file itself")
    duration_seconds: float
    peaks: list[Fraction] = Field(
        description="The loudest sample of each slice of the file, in order, the slices all as long as each other"
    )


class AudioMove(BaseModel):
    """An audio file or a folder that was renamed or moved, by its paths in the directory with forward slashes."""

    name: str = Field(description="The one it had")
    new_name: str = Field(description="The one it has now")


class AudioRefusal(BaseModel):
    """A file or a folder that was not brought into a workspace, and why."""

    name: str = Field(description="Its name, or for one inside a folder brought in, its path from that folder")
    reason: str | None
    message: str


class AudioImports(BaseModel):
    """What was brought into a workspace, by the paths it has in the directory, with forward slashes."""

    audio: list[str] = Field(default_factory=list)
    folders: list[str] = Field(default_factory=list, description="The folders made, each before those in it")
    refused: list[AudioRefusal] = Field(default_factory=list)


class AudioRelinking(BaseModel):
    """What became of the sounds and recordings whose files were renamed, moved, or deleted outside the tool."""

    relinked: list[AudioMove] = Field(default_factory=list, description="Those found under another name")
    linked: list[str] = Field(
        default_factory=list,
        description="Files that hold what a sound made here does, as a copy or one put back from the trash does, now "
        "linked to what made it",
    )
    likely: list[AudioMove] = Field(
        default_factory=list,
        description="Sounds with no file, each with one that has its file name and other content. Not relinked",
    )
    gone: list[str] = Field(default_factory=list, description="Sounds with no file, and none that may be theirs")


# endregion

# region: Recording

# What a recording is of: everything the computer plays, or a microphone or another audio input.
RecordingSource = Literal["computer", "microphone"]
RECORDING_SOURCES: tuple[RecordingSource, ...] = get_args(RecordingSource)
# How much of a recording each of its peaks is the loudest sample of, in seconds.
PEAK_SECONDS = 0.04


class RecordingDevice(BaseModel):
    """A microphone or another audio input of this computer."""

    id: str = Field(description="The system's own ID for it, which it keeps when it is connected again")
    name: str


class RecordingDevices(BaseModel):
    """The audio inputs connected to this computer."""

    devices: list[RecordingDevice]
    default: str | None = Field(
        description="The id of the one the system uses when none is picked; None when none is connected"
    )

    def describe(self) -> str:
        """One line for each device, for a person or an agent to read."""
        if not self.devices:
            return "No microphone or other audio input is connected."
        return "\n".join(
            f"- {device.name}{' (default)' if device.id == self.default else ''}" for device in self.devices
        )


class RecordingProgress(BaseModel):
    """How far a recording has come."""

    seconds: float = Field(description="How much is recorded, less the time it was paused")
    elapsed_seconds: float | None = Field(
        default=None,
        description="How long it is by now, with what was heard and is not in `seconds` yet, which runs some tenths of "
        "a second behind; None while that is not known, as while it is paused",
    )
    paused: bool
    peak_seconds: float = Field(default=PEAK_SECONDS, description="How much of the recording each of `peaks` is of")
    peaks: list[Fraction] = Field(
        description="The loudest sample of each `peak_seconds` of the last 30 seconds recorded, oldest first"
    )


class RecordedAudio(BaseModel):
    """A recording that has ended, saved in a workspace."""

    name: str = Field(description="The audio file's path in the directory, with forward slashes")
    duration_seconds: float
    tracks: list[str] = Field(
        default_factory=list,
        description="The programs that played in it, each with a track of its own, in the order they were first heard",
    )
    error: str | None = Field(
        default=None, description="What ended it early, with what was recorded until then saved; None when nothing did"
    )


class SavedTrack(BaseModel):
    """One program's track of a recording, saved as an audio file of its own."""

    name: str = Field(description="The new audio file's path in the directory, with forward slashes")
    recording: str
    track: str = Field(description="The program it is of")
    duration_seconds: float


# endregion

# region: Speech to text

SpeechToTextProvider = Literal["elevenlabs"]
# What `Transcript.describe` starts a new line at.
SENTENCE_ENDS = (".", "!", "?")
PAUSE_SECONDS = 0.5


class ElevenLabsKeyStatus(BaseModel):
    """Source of the ElevenLabs API key; never contains the key itself."""

    source: Literal["environment", "saved"] | None = Field(
        description="Active key source: ELEVENLABS_API_KEY, the OS credential store, or None if unset"
    )
    saved: bool = Field(description="Whether a key is saved in the OS credential store")


class SpokenWord(BaseModel):
    """A transcribed word with start and end timestamps in seconds."""

    text: str = Field(description="Word text including attached punctuation")
    start_seconds: float
    end_seconds: float
    speaker: str | None = Field(default=None, description="Speaker identifier or name when diarization is enabled")


class Transcript(BaseModel):
    """Transcription result for an audio or video file."""

    text: str = Field(description="Full transcript text; empty if no speech was detected")
    words: list[SpokenWord] = Field(description="Words in spoken order with timestamps")
    language: str | None = Field(description="Detected or specified language code, if returned")
    audio_provider: SpeechToTextProvider
    model: str = Field(description="Provider model used for transcription")
    credits: float | None = Field(description="Credits charged by the provider, if reported")
    message: str | None = Field(
        default=None, description="Provider message returned instead of a transcript (for example, webhook acceptance)"
    )
    response: dict[str, Any] | None = Field(
        default=None, description="Raw provider response, included when provider options are passed"
    )

    def describe(self) -> str:
        """Format timestamped lines grouped by sentence, pause (>= 0.5 s), and speaker."""
        if not self.words:
            return self.message or self.text
        phrases: list[list[SpokenWord]] = []
        for word in self.words:
            last = phrases[-1][-1] if phrases else None
            if (
                last is None
                or last.text.endswith(SENTENCE_ENDS)
                or word.speaker != last.speaker
                or word.start_seconds - last.end_seconds >= PAUSE_SECONDS
            ):
                phrases.append([])
            phrases[-1].append(word)
        # Cut from the text, since not every language has spaces between its words.
        cuts, at = [0], 0
        for phrase in phrases:
            for word in phrase:
                found = self.text.find(word.text, at)
                at = at if found < 0 else found + len(word.text)
            cuts.append(at)
        cuts[-1] = len(self.text)
        lines = [
            f"{phrase[0].start_seconds:.2f}-{phrase[-1].end_seconds:.2f}"
            f"{f' {phrase[0].speaker}' if phrase[0].speaker else ''}: {self.text[begin:end].strip()}"
            for phrase, (begin, end) in zip(phrases, pairwise(cuts), strict=True)
        ]
        return "\n".join(lines)


# endregion

# region: Runs

RunStatus = Literal["running", "done", "failed", "cancelled", "timed-out"]
RunEventKind = Literal["started", "agent", "steered", "finished", "failed"]


class RunUsage(BaseModel):
    """What an agent's run used: the tokens its agent provider reported, and what they cost."""

    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = Field(
        default=None, description="US dollars, when the agent provider reports it; None if unknown"
    )


class RunRecord(BaseModel):
    """One request to an agent, as runs.json keeps it while it runs and after."""

    id: str
    prompt: str
    request: dict[str, Any] = Field(description="What it was sent with, such as the model and what the person picked")
    origin: str | None = Field(default=None, description="Who asked, such as `app`")
    agent_provider: AgentProvider | None = Field(default=None, description="What ran the agent")
    session_id: str | None = Field(default=None, description="The agent's session, which a later run can resume")
    chat: str = Field(
        default_factory=lambda run: run["id"],
        description="The id of the first run of the chat it is in, its own when it started one",
    )
    status: RunStatus = "running"
    pid: int = Field(description="The process running it; a `running` run whose process is gone has crashed")
    started: datetime
    last_event: datetime | None = None
    finished: datetime | None = None
    usage: RunUsage | None = None
    error: str | None = None


class RunEvent(BaseModel):
    """One line of a run's events.jsonl."""

    time: datetime = Field(default_factory=lambda: datetime.now(UTC))
    run_id: str
    kind: RunEventKind
    text: str = Field(default="", description="What happened, for a person to read")
    data: dict[str, Any] = Field(default_factory=dict)


class RunResult(BaseModel):
    """How an agent's run ended."""

    run_id: str
    workspace: Path
    status: RunStatus
    message: str = Field(default="", description="What the agent said last")
    session_id: str | None = None
    usage: RunUsage | None = None
    error: str | None = None


# endregion

# region: Speech

# ElevenLabs's own model ID.
SPEECH_MODEL = "eleven_v4"
# ElevenLabs's own names for the formats, the default first. The first needs its Creator plan, and the last none.
SpeechFormat = Literal["mp3_44100_192", "wav_48000", "opus_48000_192", "mp3_44100_128"]
SPEECH_FORMATS: tuple[SpeechFormat, ...] = get_args(SpeechFormat)
# ElevenLabs's own names for its effects. "none" takes one off speech that has it.
SpeechFilter = Literal["none", "phone", "low_quality_phone", "bright_phone", "old_radio", "cheap_microphone", "robot"]
SpeechRoom = Literal["none", "small_room", "big_room", "hall", "tunnel", "street", "valley", "forest"]
SpeechBackground = Literal["none", "cafe", "call_center", "city", "keyboard"]
# The languages Eleven v4 speaks, by the code it takes for each. It ignores any other code.
SPEECH_LANGUAGES: dict[str, str] = {
    "ace": "Acehnese",
    "af": "Afrikaans",
    "am": "Amharic",
    "gcf": "Antillean Creole",
    "ar": "Arabic",
    "hy": "Armenian",
    "as": "Assamese",
    "ast": "Asturian",
    "az": "Azerbaijani",
    "ban": "Balinese",
    "bci": "Baoule",
    "ba": "Bashkir",
    "eu": "Basque",
    "be": "Belarusian",
    "bn": "Bengali",
    "bew": "Betawi",
    "bhb": "Bhili",
    "bik": "Bikol",
    "bs": "Bosnian",
    "bg": "Bulgarian",
    "my": "Burmese",
    "yue": "Cantonese",
    "ca": "Catalan",
    "ceb": "Cebuano",
    "ny": "Chichewa",
    "hr": "Croatian",
    "cs": "Czech",
    "da": "Danish",
    "doi": "Dogri",
    "nl": "Dutch",
    "en": "English",
    "et": "Estonian",
    "ee": "Ewe",
    "fan": "Fang",
    "fil": "Filipino",
    "fi": "Finnish",
    "fr": "French",
    "ff": "Fula (Pulaar)",
    "gl": "Galician",
    "ka": "Georgian",
    "de": "German",
    "el": "Greek",
    "gu": "Gujarati",
    "ha": "Hausa",
    "he": "Hebrew",
    "hi": "Hindi",
    "hu": "Hungarian",
    "is": "Icelandic",
    "ilo": "Ilocano",
    "id": "Indonesian",
    "ga": "Irish",
    "it": "Italian",
    "jam": "Jamaican Creole",
    "ja": "Japanese",
    "jv": "Javanese",
    "kab": "Kabyle",
    "kam": "Kamba",
    "kn": "Kannada",
    "ks": "Kashmiri",
    "kk": "Kazakh",
    "km": "Khmer",
    "rw": "Kinyarwanda",
    "ky": "Kirghiz",
    "kok": "Konkani",
    "ko": "Korean",
    "lo": "Lao",
    "lv": "Latvian",
    "ln": "Lingala",
    "lt": "Lithuanian",
    "lg": "Luganda",
    "luy": "Luhya",
    "lb": "Luxembourgish",
    "mk": "Macedonian",
    "mak": "Makasar",
    "mg": "Malagasy",
    "ms": "Malay",
    "ml": "Malayalam",
    "mt": "Maltese",
    "zh": "Mandarin Chinese",
    "mi": "Maori",
    "mr": "Marathi",
    "mn": "Mongolian",
    "mfe": "Morisyen",
    "ne": "Nepali",
    "no": "Norwegian",
    "oc": "Occitan",
    "or": "Odia",
    "ryu": "Okinawan",
    "pap": "Papiamento",
    "ps": "Pashto",
    "fa": "Persian",
    "pl": "Polish",
    "pt": "Portuguese",
    "pa": "Punjabi",
    "ro": "Romanian",
    "ru": "Russian",
    "sas": "Sasak",
    "sr": "Serbian",
    "sn": "Shona",
    "sd": "Sindhi",
    "si": "Sinhala",
    "sk": "Slovak",
    "sl": "Slovenian",
    "so": "Somali",
    "ckb": "Sorani Kurdish",
    "es": "Spanish",
    "suk": "Sukuma",
    "su": "Sundanese",
    "sw": "Swahili",
    "sv": "Swedish",
    "tg": "Tajik",
    "ta": "Tamil",
    "tt": "Tatar",
    "te": "Telugu",
    "th": "Thai",
    "bo": "Tibetan",
    "ti": "Tigrinya",
    "tn": "Tswana",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "ug": "Uyghur",
    "uz": "Uzbek",
    "vi": "Vietnamese",
    "cy": "Welsh",
    "wo": "Wolof",
    "yo": "Yoruba",
    "zza": "Zaza",
    "zu": "Zulu",
}


def _spoken(language: str) -> str:
    code = language.strip().lower()
    if code not in SPEECH_LANGUAGES:
        raise ValueError(f"{language!r} is not the code of a language Eleven v4 speaks, such as en, fr, or yue")
    return code


class Voice(BaseModel):
    """One of the user's voices in ElevenLabs: one they made, or one they saved from its library."""

    id: str
    name: str
    description: str | None
    labels: dict[str, str] = Field(description="What ElevenLabs lists it by, such as its gender, age, and accent")
    made: bool = Field(description="Whether it is the user's own; False for one saved from the library")
    takes_clone_strength: bool = Field(description="Whether it is a professional voice clone trained for Eleven v4")
    price: float = Field(description="How many times what speech usually costs it does")
    withdrawn: datetime | None = Field(description="When its owner takes it out of the library; None when they do not")
    preview_url: str | None = Field(description="A clip of it, which is free to play")


# The labels that tell one voice from another, in the order they are said. ElevenLabs gives them in any order.
VOICE_LABELS = ("gender", "age", "accent", "descriptive", "use_case")


class Voices(BaseModel):
    """The user's voices in ElevenLabs, those they made first."""

    voices: list[Voice]

    def describe(self) -> str:
        """One line for each voice, for a person or an agent to read."""
        lines = []
        for voice in self.voices:
            labels = [voice.labels[label].replace("_", " ") for label in VOICE_LABELS if label in voice.labels]
            facts = [voice.description or "", ", ".join(labels)]
            if voice.takes_clone_strength:
                facts.append("Takes --clone-strength")
            if voice.price > 1:
                facts.append(f"Costs {voice.price:g} times the usual")
            if voice.withdrawn is not None:
                facts.append(f"Its owner withdraws it on {voice.withdrawn:%Y-%m-%d}")
            said = " ".join(f"{fact.strip().rstrip('.')}." for fact in facts if fact.strip())
            lines.append(f"- {voice.name} ({voice.id}, {'made' if voice.made else 'saved'}): {said}")
        return "\n".join(lines)


class SpeechParameters(BaseModel):
    """What speech is made with besides its text and its voice. None leaves one as it was, or to the tool's default."""

    stability: Fraction | None = Field(
        default=None, description="How even the delivery is, from 0, the most expressive, to 1"
    )
    similarity: Fraction | None = Field(default=None, description="How close it keeps to the voice, from 0 to 1")
    clone_strength: Fraction | None = Field(
        default=None,
        description="How close it keeps to the recordings a professional voice clone was trained on, from 0 to 1",
    )
    language: Annotated[str, AfterValidator(_spoken)] | None = Field(
        default=None, description="Its code, one of `SPEECH_LANGUAGES`; detected from the text when None"
    )
    output_format: SpeechFormat | None = None
    filter: SpeechFilter | None = Field(default=None, description="What the voice is heard through")
    room: SpeechRoom | None = Field(default=None, description="Where the voice is")
    echo: Fraction | None = Field(default=None, description="How much of the room is heard, from 0 to 1")
    background: SpeechBackground | None = Field(default=None, description="What is heard behind the voice")
    distance: Fraction | None = Field(default=None, description="How far away the voice is, from 0, close, to 1")
    position: Annotated[float, Field(ge=-1, le=1)] | None = Field(
        default=None, description="Where the voice is from side to side, from -1, left, to 1, right"
    )


class Speech(BaseModel):
    """What speech was made with besides its text.

    A choice is kept by its name alone, so one kept that the tool no longer offers still reads.
    """

    voice_id: str
    voice: str = Field(description="The voice's name then")
    stability: float
    similarity: float
    clone_strength: float | None = Field(default=None, description="None when it was left to ElevenLabs")
    language: str | None = Field(default=None, description="None when it was detected from the text")
    output_format: str = Field(description="ElevenLabs's own name for it")
    filter: str | None = None
    room: str | None = None
    echo: float | None = Field(default=None, description="None without a room")
    background: str | None = None
    distance: float = 0
    position: float = 0


# endregion

# region: Sounds

# What a sound is: a sound effect or speech.
SoundKind = Literal["sfx", "speech"]
# What a request to the agent is for: sounds of a kind, or for `chat` whatever its message asks.
RequestKind = Literal["sfx", "speech", "chat"]
AudioStatus = Literal["running", "completed", "failed", "unknown"]
SfxModel = Literal["eleven_text_to_sound_v3"]
# The audio provider's models a sound effect is made with. The first is the one used when none is named.
SFX_MODELS: tuple[SfxModel, ...] = get_args(SfxModel)


class SfxParameters(BaseModel):
    """What a sound effect is made with besides its prompt. None leaves one to the audio provider."""

    duration_seconds: float | None = Field(default=None, ge=0.1, le=180)
    prompt_influence: Fraction | None = Field(
        default=None, description="How closely the sound follows the prompt, from 0 to 1"
    )
    loop: bool | None = Field(default=None, description="Whether the sound loops seamlessly")


class SfxFlow(BaseModel):
    """An ElevenLabs flow, the canvas a workspace's sound effects are made on, a node for each sound."""

    id: str
    name: str
    url: str = Field(description="Where it opens in ElevenLabs")
    created: datetime


class AudioTake(BaseModel):
    """One sound a call made."""

    generation_id: str
    session_id: str | None = None
    status: AudioStatus = Field(description="`unknown` when the agent's run ended before the take did")
    credits: float | None = Field(default=None, description="What it was charged, in the audio provider's credits")
    duration_seconds: float | None = None
    files: list[str] = Field(
        default_factory=list,
        description="The audio files saved from it, each by its path in the directory, with forward slashes",
    )
    deleted: bool = Field(default=False, description="Whether it was saved, and every file of it was deleted since")
    seed: int | None = Field(
        default=None, description="For speech, what its delivery came from; the same one again gives a similar delivery"
    )


class AudioCall(BaseModel):
    """One request to an audio provider for a sound of either kind, kept from the time it is made. One filled in and not
    sent has the status `draft`, and is kept as a form in a tab of the app."""

    id: str
    kind: SoundKind = "sfx"
    audio_provider: AudioProvider = "elevenlabs"
    run_id: str | None = Field(default=None, description="The agent's run that made it; None when no agent did")
    tool_call_id: str | None = Field(
        default=None, description="The agent's tool call that made it, as that run's events have it"
    )
    resumed_by: list[str] = Field(
        default_factory=list,
        description="The agent's later tool calls that went on with it, as after one stopped waiting for its takes",
    )
    time: datetime = Field(description="When the sound was requested")
    finished: datetime | None = Field(default=None, description="When every take finished; None until then")
    flow_id: str | None = Field(default=None, description="None until the sound has a node, as are the node's fields")
    node_id: str | None = None
    node_url: str | None = Field(default=None, description="Where the node opens in ElevenLabs")
    label: str | None = Field(
        default=None, description="The sound's name: its node's on the flow, or its file's once that was renamed"
    )
    prompt: str | None = Field(default=None, description="What the sound was made from; for speech, the text spoken")
    model: str | None = Field(default=None, description="The audio provider's own model ID")
    parameters: SfxParameters = Field(
        default_factory=SfxParameters, description="What a sound effect was made with; empty for speech"
    )
    speech: Speech | None = Field(default=None, description="What speech was made with; None for a sound effect")
    takes: list[AudioTake] = Field(default_factory=list)
    status: AudioStatus | Literal["draft"]
    error: str | None = None


class AudioCredits(BaseModel):
    """An account's credits with the audio provider, as they were last read, which is before each sound is made."""

    used: int
    limit: int
    resets: datetime | None = Field(default=None, description="When `used` next starts over")
    read: datetime = Field(description="When they were read; the audio provider's own count runs minutes behind")


class AudioRecord(BaseModel):
    """What made a sound of either kind in a workspace, kept in a file of its own so a project can commit it."""

    name: str = Field(description="The audio file's path in the directory, with forward slashes")
    kind: SoundKind = "sfx"
    audio_provider: AudioProvider = "elevenlabs"
    model: str | None = None
    prompt: str | None = Field(default=None, description="What the sound was made from; for speech, the text spoken")
    parameters: SfxParameters = Field(default_factory=SfxParameters)
    speech: Speech | None = Field(default=None, description="What speech was made with; None for a sound effect")
    seed: int | None = Field(default=None, description="For speech, what its delivery came from")
    duration_seconds: float = Field(description="As decoded from the file")
    credits: float | None = None
    flow_id: str | None = None
    node_id: str | None = None
    session_id: str | None = None
    generation_id: str | None = None
    saved: datetime


class AudioCreated(BaseModel):
    """The sounds saved from one provider call."""

    call: AudioCall = Field(description="The call that made the sound, with every take, or a draft of it")
    saved: list[AudioRecord] = Field(description="The record of each take saved, in the order they were made")
    credits: AudioCredits | None = Field(
        description="The account's credits before the sound was made; None when they were not read, as for speech"
    )
    tab: "AppTab | None" = Field(default=None, description="The app's tab the takes were added to, when one was named")


class AudioActivity(BaseModel):
    """What the agents that make a workspace's sounds did, run by run, and what they made."""

    runs: list[RunRecord] = Field(
        description="Every run, oldest first, several of them `running` when several agents work at once; one whose "
        "process is gone shows as failed"
    )
    events: list[RunEvent] = Field(
        description="Each run's together and in order, the runs oldest first; a run's begin with `started`, which has "
        "its request, and end with `finished` or `failed`, which has its result"
    )
    calls: list[AudioCall] = Field(description="Every call to make sounds, oldest first")
    chat_names: dict[str, str] = Field(
        description="The name of each chat that was given one, by the id of its first run, which its runs have as "
        "`chat`"
    )
    flow: SfxFlow | None = Field(description="The flow new sounds are made on; None when the next sound makes one")
    credits: AudioCredits | None = Field(description="None before the first sound")
    cursor: str | None = Field(
        description="Pass as `after` to get only the events from here on; None when there has been no run"
    )


# endregion


# region: Windows app

# How an agent with a skills folder of its own gets the Agent Skill: a link to the shared copy, or a copy of its own.
SkillMode = Literal["symlink", "copy"]


class InstalledSkill(BaseModel):
    """The Windows app's Agent Skill, where it is installed."""

    agents: list[str] = Field(description="The agents it is for, as the skills CLI names them")
    mode: SkillMode


class WindowsApp(BaseModel):
    """What the Windows app that started the app's server is like now."""

    version: str
    update: str | None = Field(description="The newer version there is to update to; None when there is none")
    updating: bool
    start_at_sign_in: bool = Field(description="Whether it starts when the person signs in to Windows")
    skill: InstalledSkill | None = Field(default=None, description="None when the Agent Skill is not installed")


class SkillAgent(BaseModel):
    """An agent the skills CLI knows, which the Windows app's Agent Skill can be installed for."""

    id: str
    name: str
    folder: str = Field(description="Where it reads its skills from")
    shares: bool = Field(description="Whether it reads the shared folder, which always has the skill")
    detected: bool = Field(description="Whether it is on this computer")


class SkillAgents(BaseModel):
    """The agents, as the skills CLI lists them."""

    home: str = Field(description="The person's folder, which the agents' folders are in")
    shared: str = Field(description="The shared folder")
    agents: list[SkillAgent]
    installed: list[str] = Field(description="The ids of the agents on this computer that have the skill")


# endregion

# region: App

ThemePreference = Literal["system", "light", "dark"]


class PaneLayout(BaseModel):
    """One side pane of the app at one of its widths: how wide it is, and whether it shows."""

    size: int | None = Field(default=None, ge=0, description="Its width in pixels; None for the default")
    open: bool = True


class AppLayout(BaseModel):
    """The app's side panes at one of its widths."""

    files: PaneLayout = Field(default_factory=PaneLayout)
    chat: PaneLayout = Field(default_factory=PaneLayout)


class DialogSize(BaseModel):
    """How large the person made one of the app's dialogs, in pixels; None for its own size that way."""

    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)


# What a list in the app is in the order of: the names in it, or when each last changed, the latest first.
FileSort = Literal["name", "latest"]


class ReferenceSorts(BaseModel):
    """What the lists of files to attach to a message are in the order of."""

    audio: FileSort = Field(
        default="name", description="The workspace's audio, apart from the file list's `audio_sort`"
    )
    used: FileSort = Field(default="latest", description="`latest` is the last given to an agent first")
    pinned: FileSort = Field(default="name", description="`latest` is the last pinned first")
    folders: FileSort = Field(default="name", description="The files in the pinned folders")


# What a hotkey does in the app.
HotkeyAction = Literal["record_computer", "record_microphone", "stop_recording"]
HOTKEY_ACTIONS: tuple[HotkeyAction, ...] = get_args(HotkeyAction)
# Why a hotkey does not work: another program has its keys, an earlier hotkey has them, or they cannot be one.
HotkeyProblem = Literal["taken", "used-twice", "not-a-hotkey"]


class Hotkeys(BaseModel):
    """The keys that record while the app runs, whatever program is in front. Each is modifiers and a key, such as
    Ctrl+Alt+F9, or None for no keys.

    Recorders commonly start on F9 and stop on F10. Those keys alone, or with one modifier, are other recorders' own or
    a debugger's.

    Keys are kept as they were given, so settings with some that cannot be a hotkey still read.
    """

    record_computer: str | None = Field(default="Ctrl+Alt+F8", description="Starts recording the computer's audio")
    record_microphone: str | None = Field(default="Ctrl+Alt+F9", description="Starts recording the microphone")
    stop_recording: str | None = Field(default="Ctrl+Alt+F10", description="Stops and saves every recording")


class HotkeyProblems(BaseModel):
    """Why each hotkey that does not work does not; None for one that does, or has no keys."""

    record_computer: HotkeyProblem | None = None
    record_microphone: HotkeyProblem | None = None
    stop_recording: HotkeyProblem | None = None


class AppHotkeys(BaseModel):
    """How the hotkeys in the app's settings are doing."""

    supported: bool = Field(description="Whether the app can take hotkeys on this system, which is on Windows")
    problems: HotkeyProblems


class SpeechTagGroup(BaseModel):
    """One named group of delivery tags shown in the speech transcript editor."""

    label: str
    tags: list[str] = Field(default_factory=list)


class AppSettings(BaseModel):
    """app-settings.json in the user's config directory: how the person set up the app, the same in every workspace."""

    theme: ThemePreference = Field(default="system", description="`system` follows the host's theme")
    wide: AppLayout = Field(default_factory=AppLayout, description="The panes from 1100 pixels wide")
    medium: AppLayout = Field(default_factory=AppLayout, description="The panes from 640 to 1100 pixels wide")
    left_pane: Literal["audio", "chats"] = Field(default="audio", description="What the pane on the left lists")
    audio_sort: FileSort = Field(default="name", description="What the audio files are listed by")
    chat_sort: FileSort = Field(
        default="latest", description="What the chats are listed by; `latest` is the last written in first"
    )
    reference_sorts: ReferenceSorts = Field(default_factory=ReferenceSorts)
    dialogs: dict[str, DialogSize] = Field(
        default_factory=dict, description="The dialogs the person resized, by the name the view has for each"
    )
    recording_device: RecordingDevice | None = Field(
        default=None, description="What a recording of the microphone is made from; None for the system's default"
    )
    hotkeys: Hotkeys = Field(default_factory=Hotkeys)
    speech_tag_groups: list[SpeechTagGroup] | None = Field(
        default=None,
        description="Delivery tag groups for speech transcripts, without brackets; None for the defaults",
    )
    composer_height: int | None = Field(
        default=None,
        ge=80,
        description="Height in pixels the person dragged the chat composer to; None for automatic",
    )


class AppTab(BaseModel):
    """A tab of the app: a named set of audio files, played from one list."""

    id: str = Field(description="Made up as the tab opens, and the same for as long as it is open")
    name: str
    audio: list[str] = Field(
        default_factory=list,
        description="The audio files in it, in the order they show, each by its path in the directory, with forward "
        "slashes",
    )
    new: bool = Field(
        default=False, description="Whether a sound was made for it since the person last clicked it or left it"
    )


class AppMaking(BaseModel):
    """A sound being made for a tab of the app, which shows a player on its way for each of its takes until then."""

    id: str
    tab: str = Field(description="The id of the tab")
    after: str | None = Field(
        description="The audio file of the tab its own go after; None for the first place. After every other once the "
        "tab no longer has it"
    )
    kind: SoundKind = "sfx"
    name: str = Field(description="The sound's name, which is its first file's path less the extension")
    prompt: str | None = Field(description="None when only the audio provider has it")
    takes: int
    started: datetime
    pid: int = Field(description="The process making it; when that is gone, so is the sound")
    opened: bool = Field(description="Whether the tab was opened for it, so closes again when nothing comes of it")


class AppDraft(BaseModel):
    """A sound filled in and not made: a form in a tab of the app, to look over and have made."""

    tab: str = Field(description="The id of the tab")
    after: str | None = Field(
        description="The audio file of the tab it goes after; None for the first place. After every other once the tab no "
        "longer has it"
    )
    takes: int
    call: AudioCall = Field(description="What it is to be made with, which was not sent")


class AppSfxPicks(SfxParameters):
    """What the person last picked in the chat for a request for sound effects. None leaves a pick to the agent, or
    to the tool's default.

    A model or an agent provider is kept by its name alone, so one kept that the tool no longer offers still reads.
    """

    audio_provider: AudioProvider = "elevenlabs"
    sfx_model: str | None = Field(default=None, description="The audio provider's model each sound is made with")
    takes: int = Field(default=1, ge=1, le=4, description="How many takes of each sound to make")
    agent_provider: str | None = None
    model: str | None = Field(default=None, description="The agent provider's model the agent runs on")
    reasoning_effort: str | None = None


class AppSpeechPicks(SpeechParameters):
    """What the person last picked for speech in the workspace. None leaves a pick to the agent, or to the tool's
    default.

    A voice is kept by its ID and name alone, so one kept that is no longer in ElevenLabs still reads.
    """

    voice_id: str | None = None
    voice: str | None = Field(default=None, description="The voice's name as last seen")
    takes: int = Field(default=1, ge=1, le=4, description="How many takes of each speech to make")


class AppState(BaseModel):
    """app/app.json in a data directory: what the person last picked in the app for the audio there."""

    closed_folders: list[str] = Field(
        default_factory=list, description="The folders closed in the file list, by their paths with forward slashes"
    )
    closed_reference_folders: list[str] = Field(
        default_factory=list, description="Those closed in the list of the audio to attach to a message"
    )
    closed_chats: list[str] = Field(
        default_factory=list, description="The chats closed over their sounds, each by the id of its first run"
    )
    tabs: list[AppTab] = Field(default_factory=list, description="The tabs, in the order they show")
    active: str | None = Field(default=None, description="The id of the tab shown")
    new_audio: list[str] = Field(
        default_factory=list,
        description="The sounds made that the person has not clicked, or left the tab of, since, by their names",
    )
    making: list[AppMaking] = Field(
        default_factory=list, description="The sounds being made for the tabs, in the order they were asked for"
    )
    drafts: list[AppDraft] = Field(
        default_factory=list, description="The sounds filled in and not made, in the order they were filled in"
    )
    kind: RequestKind = Field(
        default="sfx", description="What the chat is set to: making sound effects, making speech, or just chatting"
    )
    sfx: AppSfxPicks = Field(default_factory=AppSfxPicks, description="What a request from the chat is sent with")
    speech: AppSpeechPicks = Field(
        default_factory=AppSpeechPicks, description="What speech is made with from the chat or a new form"
    )
    revision: int = Field(
        default=0,
        ge=0,
        description="How many times it was kept. A save names the one it read, and is refused when another was kept "
        "since",
    )


class AppTabs(BaseModel):
    """The tabs open in the app for a workspace's audio."""

    tabs: list[AppTab] = Field(description="In the order they show")
    active: str | None = Field(description="The id of the tab shown; None when no tab is open")


class AppAudio(AudioListing):
    """The audio as the app lists it: every audio file in its workspace, how far what it keeps for them has come, and the
    sounds it could not find for certain."""

    revision: int = Field(
        description="The `revision` of what `read_app_state` returns, so a view that has an earlier one reads it again"
    )
    likely: list[AudioMove] = Field(
        description="Sounds that were moved and changed outside the tool, each with the file that may be it, which "
        "`relink_audio` links it to"
    )


class AppRecording(RecordingProgress):
    """A recording started in the app, which goes on whatever the app then shows."""

    id: str
    workspace: Path = Field(description="The one it is saved in, which need not be the one the app shows")
    name: str = Field(description="The audio file's path in the workspace's directory, with forward slashes")
    source: RecordingSource
    device: str | None = Field(description="The name of the microphone; None for the computer's audio")
    stopping: bool = Field(description="Whether it was stopped and is being saved")
    error: str | None = Field(
        description="What ended it early, with what was recorded until then saved; None while it goes on"
    )


class HotkeyFailure(BaseModel):
    """Why what a hotkey was pressed for was not done, for the app to say, since the press has nobody to answer."""

    number: int = Field(description="How many there were with it, so a view knows one it has not shown")
    message: str
    reason: str | None


class AppRecordings(BaseModel):
    """The recordings going in the app, and those that ended early, until each is stopped."""

    recordings: list[AppRecording] = Field(description="Oldest first")
    hotkey_failure: HotkeyFailure | None = Field(description="The last one; None when there was none")


class AppReferences(BaseModel):
    """app/references.json in a data directory: where the person finds files to attach to a message in the app."""

    pins: list[Path] = Field(default_factory=list, description="The files pinned, by their absolute paths")
    folders: list[Path] = Field(default_factory=list, description="The folders pinned to attach files from")
    last_folder: Path | None = Field(
        default=None, description="Where they last chose from in a dialog, where the next one opens"
    )


class ReferenceEntry(BaseModel):
    """A file the app offers to attach to a message."""

    name: str = Field(description="The file's name, or for the workspace's own audio its path in the directory")
    path: Path = Field(description="Absolute")
    audio: bool = Field(description="Whether it is an audio file, which the app can play")


class FolderReference(ReferenceEntry):
    """A file in a pinned folder, or in a folder inside it."""

    folder: str = Field(description="The folder it is in, from the pinned one, with forward slashes; empty for the top")
    modified: datetime = Field(description="When the file was last written")


class ReferenceFolderPage(BaseModel):
    """Some of the files in a pinned folder, in the order the folder lists them."""

    entries: list[FolderReference]
    after: str | None = Field(
        description="Where the next page starts, to pass back as `after`; None once every file is listed"
    )


class ReferenceLibrary(BaseModel):
    """The files the app offers to attach besides the workspace's audio, of what is still there."""

    pinned: list[ReferenceEntry]
    used: list[ReferenceEntry] = Field(description="What an agent here was given before, the latest first")
    folders: list[Path] = Field(description="The pinned folders, whose files `list_reference_folder` lists")


class OpenedWorkspaces(BaseModel):
    """app-workspaces.json in the user's config directory: the workspaces opened in the app, for any app to offer."""

    workspaces: list[Path] = Field(default_factory=list, description="Newest first, each once, at most 20")


class RecentWorkspace(BaseModel):
    """A workspace opened in the app before."""

    path: Path = Field(description="Absolute")
    missing: bool = Field(description="Whether it is no longer a folder on this machine")


class AppWorkspaces(BaseModel):
    """The workspace the app shows, and the ones it can switch to."""

    current: Path | None = Field(description="None before one is picked, or once its folder is gone")
    recent: list[RecentWorkspace] = Field(description="Those opened in the app, newest first")


# endregion
