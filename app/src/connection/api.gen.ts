// Written by `uv run build-app.py types` from the tools the view calls, in
// src/audio_production/capabilities/app/view_tools.py. Change them there, not here.

export type AgentProviderArguments = {
  agent_provider: "codex" | "claude";
};

/** One agent provider on this machine: whether it is installed, and whether and how it is signed in. */
export type AgentProviderStatus = {
  agent_provider: "codex" | "claude";
  /** Whether the tool was installed with it, and so with its runtime */
  installed: boolean;
  /** Whether its runtime has credentials to run with */
  signed_in: boolean;
  /** How, in the runtime's own words, such as ChatGPT, an API key, or a cloud provider; None when not signed in */
  signed_in_with: string | null;
  /** What keeps it from running and how to fix that; None when it can run */
  problem: string | null;
};

/** Every agent provider the model-backed capabilities can run through, in `AGENT_PROVIDERS` order. */
export type AgentProviders = {
  agent_providers: AgentProviderStatus[];
};

/** The audio as the app lists it: every audio file in its workspace, how far what it keeps for them has come, and the sounds it could not find for certain. */
export type AppAudio = {
  /** The top-level directory of the user's project */
  workspace: string;
  /** Where its audio is kept: its .audio-production */
  directory: string;
  /** Where the tool keeps its data for the audio */
  data_directory: string;
  audio: AudioSummary[];
  /** Every folder in the directory, by its path with forward slashes, whether or not it holds audio */
  folders: string[];
  /** The `revision` of what `read_app_state` returns, so a view that has an earlier one reads it again */
  revision: number;
  /** Sounds that were moved and changed outside the tool, each with the file that may be it, which `relink_audio` links it to */
  likely: AudioMove[];
};

/** A sound filled in and not made: a form in a tab of the app, to look over and have made. */
export type AppDraft = {
  /** The id of the tab */
  tab: string;
  /** The audio file of the tab it goes after; None for the first place. After every other once the tab no longer has it */
  after: string | null;
  takes: number;
  /** What it is to be made with, which was not sent */
  call: AudioCall;
};

/** How the hotkeys in the app's settings are doing. */
export type AppHotkeys = {
  /** Whether the app can take hotkeys on this system, which is on Windows */
  supported: boolean;
  problems: HotkeyProblems;
};

/** The app's side panes at one of its widths. */
export type AppLayout = {
  files: PaneLayout;
  chat: PaneLayout;
};

/** A sound being made for a tab of the app, which shows a player on its way for each of its takes until then. */
export type AppMaking = {
  id: string;
  /** The id of the tab */
  tab: string;
  /** The audio file of the tab its own go after; None for the first place. After every other once the tab no longer has it */
  after: string | null;
  kind: "sfx" | "speech";
  /** The sound's name, which is its first file's path less the extension */
  name: string;
  /** None when only the audio provider has it */
  prompt: string | null;
  takes: number;
  started: string;
  /** The process making it; when that is gone, so is the sound */
  pid: number;
  /** Whether the tab was opened for it, so closes again when nothing comes of it */
  opened: boolean;
};

/** A recording started in the app, which goes on whatever the app then shows. */
export type AppRecording = {
  /** How much is recorded, less the time it was paused */
  seconds: number;
  /** How long it is by now, with what was heard and is not in `seconds` yet, which runs some tenths of a second behind; None while that is not known, as while it is paused */
  elapsed_seconds: number | null;
  paused: boolean;
  /** How much of the recording each of `peaks` is of */
  peak_seconds: number;
  /** The loudest sample of each `peak_seconds` of the last 30 seconds recorded, oldest first */
  peaks: number[];
  id: string;
  /** The one it is saved in, which need not be the one the app shows */
  workspace: string;
  /** The audio file's path in the workspace's directory, with forward slashes */
  name: string;
  source: "computer" | "microphone";
  /** The name of the microphone; None for the computer's audio */
  device: string | null;
  /** Whether it was stopped and is being saved */
  stopping: boolean;
  /** What ended it early, with what was recorded until then saved; None while it goes on */
  error: string | null;
};

/** The recordings going in the app, and those that ended early, until each is stopped. */
export type AppRecordings = {
  /** Oldest first */
  recordings: AppRecording[];
  /** The last one; None when there was none */
  hotkey_failure: HotkeyFailure | null;
};

/** app-settings.json in the user's config directory: how the person set up the app, the same in every workspace. */
export type AppSettings = {
  /** `system` follows the host's theme */
  theme: "system" | "light" | "dark";
  /** The panes from 1100 pixels wide */
  wide: AppLayout;
  /** The panes from 640 to 1100 pixels wide */
  medium: AppLayout;
  /** What the pane on the left lists */
  left_pane: "audio" | "chats";
  /** What the audio files are listed by */
  audio_sort: "name" | "latest";
  /** What the chats are listed by; `latest` is the last written in first */
  chat_sort: "name" | "latest";
  reference_sorts: ReferenceSorts;
  /** The dialogs the person resized, by the name the view has for each */
  dialogs: Record<string, DialogSize>;
  /** What a recording of the microphone is made from; None for the system's default */
  recording_device: RecordingDevice | null;
  hotkeys: Hotkeys;
  /** Delivery tag groups for speech transcripts, without brackets; None for the defaults */
  speech_tag_groups: SpeechTagGroup[] | null;
  /** Height in pixels the person dragged the chat composer to; None for automatic */
  composer_height: number | null;
};

/** What the person last picked in the chat for a request for sound effects. None leaves a pick to the agent, or to the tool's default. A model or an agent provider is kept by its name alone, so one kept that the tool no longer offers still reads. */
export type AppSfxPicks = {
  duration_seconds: number | null;
  /** How closely the sound follows the prompt, from 0 to 1 */
  prompt_influence: number | null;
  /** Whether the sound loops seamlessly */
  loop: boolean | null;
  audio_provider: "elevenlabs" | "chatgpt";
  /** The audio provider's model each sound is made with */
  sfx_model: string | null;
  /** How many takes of each sound to make */
  takes: number;
  agent_provider: string | null;
  /** The agent provider's model the agent runs on */
  model: string | null;
  reasoning_effort: string | null;
};

/** What the person last picked for speech in the workspace. None leaves a pick to the agent, or to the tool's default. A voice is kept by its ID and name alone, so one kept that is no longer in ElevenLabs still reads. */
export type AppSpeechPicks = {
  /** How even the delivery is, from 0, the most expressive, to 1 */
  stability: number | null;
  /** How close it keeps to the voice, from 0 to 1 */
  similarity: number | null;
  /** How close it keeps to the recordings a professional voice clone was trained on, from 0 to 1 */
  clone_strength: number | null;
  /** Its code, one of `SPEECH_LANGUAGES`; detected from the text when None */
  language: string | null;
  output_format: "mp3_44100_192" | "wav_48000" | "opus_48000_192" | "mp3_44100_128" | null;
  /** What the voice is heard through */
  filter: "none" | "phone" | "low_quality_phone" | "bright_phone" | "old_radio" | "cheap_microphone" | "robot" | null;
  /** Where the voice is */
  room: "none" | "small_room" | "big_room" | "hall" | "tunnel" | "street" | "valley" | "forest" | null;
  /** How much of the room is heard, from 0 to 1 */
  echo: number | null;
  /** What is heard behind the voice */
  background: "none" | "cafe" | "call_center" | "city" | "keyboard" | null;
  /** How far away the voice is, from 0, close, to 1 */
  distance: number | null;
  /** Where the voice is from side to side, from -1, left, to 1, right */
  position: number | null;
  voice_id: string | null;
  /** The voice's name as last seen */
  voice: string | null;
  /** How many takes of each speech to make */
  takes: number;
};

/** app/app.json in a data directory: what the person last picked in the app for the audio there. */
export type AppState = {
  /** The folders closed in the file list, by their paths with forward slashes */
  closed_folders: string[];
  /** Those closed in the list of the audio to attach to a message */
  closed_reference_folders: string[];
  /** The chats closed over their sounds, each by the id of its first run */
  closed_chats: string[];
  /** The tabs, in the order they show */
  tabs: AppTab[];
  /** The id of the tab shown */
  active: string | null;
  /** The sounds made that the person has not clicked, or left the tab of, since, by their names */
  new_audio: string[];
  /** The sounds being made for the tabs, in the order they were asked for */
  making: AppMaking[];
  /** The sounds filled in and not made, in the order they were filled in */
  drafts: AppDraft[];
  /** What the chat is set to: making sound effects, making speech, or just chatting */
  kind: "sfx" | "speech" | "chat";
  /** What a request from the chat is sent with */
  sfx: AppSfxPicks;
  /** What speech is made with from the chat or a new form */
  speech: AppSpeechPicks;
  /** How many times it was kept. A save names the one it read, and is refused when another was kept since */
  revision: number;
};

/** A tab of the app: a named set of audio files, played from one list. */
export type AppTab = {
  /** Made up as the tab opens, and the same for as long as it is open */
  id: string;
  name: string;
  /** The audio files in it, in the order they show, each by its path in the directory, with forward slashes */
  audio: string[];
  /** Whether a sound was made for it since the person last clicked it or left it */
  new: boolean;
};

/** The workspace the app shows, and the ones it can switch to. */
export type AppWorkspaces = {
  /** None before one is picked, or once its folder is gone */
  current: string | null;
  /** Those opened in the app, newest first */
  recent: RecentWorkspace[];
};

/** What the agents that make a workspace's sounds did, run by run, and what they made. */
export type AudioActivity = {
  /** Every run, oldest first, several of them `running` when several agents work at once; one whose process is gone shows as failed */
  runs: RunRecord[];
  /** Each run's together and in order, the runs oldest first; a run's begin with `started`, which has its request, and end with `finished` or `failed`, which has its result */
  events: RunEvent[];
  /** Every call to make sounds, oldest first */
  calls: AudioCall[];
  /** The name of each chat that was given one, by the id of its first run, which its runs have as `chat` */
  chat_names: Record<string, string>;
  /** The flow new sounds are made on; None when the next sound makes one */
  flow: SfxFlow | null;
  /** None before the first sound */
  credits: AudioCredits | null;
  /** Pass as `after` to get only the events from here on; None when there has been no run */
  cursor: string | null;
};

/** One request to an audio provider for a sound of either kind, kept from the time it is made. One filled in and not sent has the status `draft`, and is kept as a form in a tab of the app. */
export type AudioCall = {
  id: string;
  kind: "sfx" | "speech";
  audio_provider: "elevenlabs" | "chatgpt";
  /** The agent's run that made it; None when no agent did */
  run_id: string | null;
  /** The agent's tool call that made it, as that run's events have it */
  tool_call_id: string | null;
  /** The agent's later tool calls that went on with it, as after one stopped waiting for its takes */
  resumed_by: string[];
  /** When the sound was requested */
  time: string;
  /** When every take finished; None until then */
  finished: string | null;
  /** None until the sound has a node, as are the node's fields */
  flow_id: string | null;
  node_id: string | null;
  /** Where the node opens in ElevenLabs */
  node_url: string | null;
  /** The sound's name: its node's on the flow, or its file's once that was renamed */
  label: string | null;
  /** What the sound was made from; for speech, the text spoken */
  prompt: string | null;
  /** The audio provider's own model ID */
  model: string | null;
  /** What a sound effect was made with; empty for speech */
  parameters: SfxParameters;
  /** What speech was made with; None for a sound effect */
  speech: Speech | null;
  takes: AudioTake[];
  status: "running" | "completed" | "failed" | "unknown" | "draft";
  error: string | null;
};

/** The sounds saved from one provider call. */
export type AudioCreated = {
  /** The call that made the sound, with every take, or a draft of it */
  call: AudioCall;
  /** The record of each take saved, in the order they were made */
  saved: AudioRecord[];
  /** The account's credits before the sound was made; None when they were not read, as for speech */
  credits: AudioCredits | null;
  /** The app's tab the takes were added to, when one was named */
  tab: AppTab | null;
};

/** An account's credits with the audio provider, as they were last read, which is before each sound is made. */
export type AudioCredits = {
  used: number;
  limit: number;
  /** When `used` next starts over */
  resets: string | null;
  /** When they were read; the audio provider's own count runs minutes behind */
  read: string;
};

/** What was brought into a workspace, by the paths it has in the directory, with forward slashes. */
export type AudioImports = {
  audio: string[];
  /** The folders made, each before those in it */
  folders: string[];
  refused: AudioRefusal[];
};

/** An audio file or a folder that was renamed or moved, by its paths in the directory with forward slashes. */
export type AudioMove = {
  /** The one it had */
  name: string;
  /** The one it has now */
  new_name: string;
};

/** Whether one agent provider is signed in to an audio provider, so its agents can make audio there. */
export type AudioProviderSignIn = {
  agent_provider: "codex" | "claude";
  signed_in: boolean;
  /** The command that signs it in, run once in a terminal */
  sign_in: string;
  /** What kept the agent provider from being asked, such as it not being installed; None when it was */
  problem: string | null;
};

/** One service the tool's agents make audio with, and whether each agent provider is signed in to it. */
export type AudioProviderStatus = {
  audio_provider: "elevenlabs" | "chatgpt";
  /** The MCP server address or connector name */
  mcp_server: string;
  /** One entry per connection. ChatGPT uses Codex for every agent. */
  agent_providers: AudioProviderSignIn[];
};

/** Every audio provider, in `AUDIO_PROVIDERS` order. */
export type AudioProviders = {
  audio_providers: AudioProviderStatus[];
};

/** What made a sound of either kind in a workspace, kept in a file of its own so a project can commit it. */
export type AudioRecord = {
  /** The audio file's path in the directory, with forward slashes */
  name: string;
  kind: "sfx" | "speech";
  audio_provider: "elevenlabs" | "chatgpt";
  model: string | null;
  /** What the sound was made from; for speech, the text spoken */
  prompt: string | null;
  parameters: SfxParameters;
  /** What speech was made with; None for a sound effect */
  speech: Speech | null;
  /** For speech, what its delivery came from */
  seed: number | null;
  /** As decoded from the file */
  duration_seconds: number;
  credits: number | null;
  flow_id: string | null;
  node_id: string | null;
  session_id: string | null;
  generation_id: string | null;
  saved: string;
};

/** A file or a folder that was not brought into a workspace, and why. */
export type AudioRefusal = {
  /** Its name, or for one inside a folder brought in, its path from that folder */
  name: string;
  reason: string | null;
  message: string;
};

/** What became of the sounds and recordings whose files were renamed, moved, or deleted outside the tool. */
export type AudioRelinking = {
  /** Those found under another name */
  relinked: AudioMove[];
  /** Files that hold what a sound made here does, as a copy or one put back from the trash does, now linked to what made it */
  linked: string[];
  /** Sounds with no file, each with one that has its file name and other content. Not relinked */
  likely: AudioMove[];
  /** Sounds with no file, and none that may be theirs */
  gone: string[];
};

/** An audio file in a workspace. */
export type AudioSummary = {
  /** Its path in the directory, with forward slashes */
  name: string;
  size_bytes: number;
  /** When the file was last written */
  modified: string;
  /** For a recording of what the computer plays, the programs that played in it, in the order they were first heard. What each played is kept as a track of its own */
  tracks: string[];
};

/** One sound a call made. */
export type AudioTake = {
  generation_id: string;
  session_id: string | null;
  /** `unknown` when the agent's run ended before the take did */
  status: "running" | "completed" | "failed" | "unknown";
  /** What it was charged, in the audio provider's credits */
  credits: number | null;
  duration_seconds: number | null;
  /** The audio files saved from it, each by its path in the directory, with forward slashes */
  files: string[];
  /** Whether it was saved, and every file of it was deleted since */
  deleted: boolean;
  /** For speech, what its delivery came from; the same one again gives a similar delivery */
  seed: number | null;
};

/** An audio file's duration, and its waveform as peaks. */
export type AudioView = {
  name: string;
  /** The program whose track this is of; None for the file itself */
  track: string | null;
  duration_seconds: number;
  /** The loudest sample of each slice of the file, in order, the slices all as long as each other */
  peaks: number[];
};

export type CancelAudioArguments = {
  /** The run to stop */
  run_id: string;
};

export type ChangeWindowsAppArguments = {
  /** Whether it starts when the person signs in to Windows; None to leave it */
  start_at_sign_in?: boolean | null;
};

export type ChooseAudioArguments = {
  /** The folder to put what they choose in; None for the top */
  folder?: string | null;
  /** True to ask for a folder of audio, and not for files */
  folders?: boolean;
};

export type ChooseWorkspaceArguments = {
  /** True to ask for a new workspace's folder: one they pick or make in the dialog, or name there, which is then made */
  new?: boolean;
};

/** The files the person chose in the file dialog. */
export type ChosenReferences = {
  /** Empty when they cancelled */
  references: ReferenceEntry[];
};

/** The folder the person chose in the folder dialog. */
export type ChosenWorkspace = {
  /** None when they cancelled */
  path: string | null;
};

/** A parameter that is None gets its default, whatever the sound had. */
export type CreateChatGPTArguments = {
  name: string;
  prompt: string;
  duration_seconds?: number | null;
  loop?: boolean | null;
  takes?: number | null;
  tab?: string | null;
};

/** A parameter that is None gets ElevenLabs's default, whatever the sound had. */
export type CreateSfxArguments = {
  duration_seconds?: number | null;
  /** How closely the sound follows the prompt, from 0 to 1 */
  prompt_influence?: number | null;
  /** Whether the sound loops seamlessly */
  loop?: boolean | null;
  /** The sound to make again, by its name or a file's it was saved as; or a new one's */
  name: string;
  /** What ElevenLabs makes the sound from */
  prompt: string;
  /** The ElevenLabs model to use for the take */
  sfx_model?: "eleven_text_to_sound_v3" | null;
  /** How many takes to make */
  takes?: number | null;
  /** The name of the tab to show the sound in */
  tab?: string | null;
  /** Whose sign-in to ElevenLabs to use; None for the first installed */
  agent_provider?: "codex" | "claude" | null;
};

/** A parameter that is None gets ElevenLabs's default, whatever the speech had. */
export type CreateSpeechArguments = {
  /** How even the delivery is, from 0, the most expressive, to 1 */
  stability?: number | null;
  /** How close it keeps to the voice, from 0 to 1 */
  similarity?: number | null;
  /** How close it keeps to the recordings a professional voice clone was trained on, from 0 to 1 */
  clone_strength?: number | null;
  /** Its code, one of `SPEECH_LANGUAGES`; detected from the text when None */
  language?: string | null;
  output_format?: "mp3_44100_192" | "wav_48000" | "opus_48000_192" | "mp3_44100_128" | null;
  /** What the voice is heard through */
  filter?: "none" | "phone" | "low_quality_phone" | "bright_phone" | "old_radio" | "cheap_microphone" | "robot" | null;
  /** Where the voice is */
  room?: "none" | "small_room" | "big_room" | "hall" | "tunnel" | "street" | "valley" | "forest" | null;
  /** How much of the room is heard, from 0 to 1 */
  echo?: number | null;
  /** What is heard behind the voice */
  background?: "none" | "cafe" | "call_center" | "city" | "keyboard" | null;
  /** How far away the voice is, from 0, close, to 1 */
  distance?: number | null;
  /** Where the voice is from side to side, from -1, left, to 1, right */
  position?: number | null;
  /** The speech to make again, by its name or a file's it was saved as; or a new one's */
  name: string;
  /** What to say, with any [tags] for the delivery */
  text: string;
  /** One of the user's voices, by its ID or its name */
  voice: string;
  /** How many takes to make */
  takes?: number | null;
  /** The name of the tab to show the speech in */
  tab?: string | null;
};

/** How large the person made one of the app's dialogs, in pixels; None for its own size that way. */
export type DialogSize = {
  width: number | null;
  height: number | null;
};

/** Source of the ElevenLabs API key; never contains the key itself. */
export type ElevenLabsKeyStatus = {
  /** Active key source: ELEVENLABS_API_KEY, the OS credential store, or None if unset */
  source: "environment" | "saved" | null;
  /** Whether a key is saved in the OS credential store */
  saved: boolean;
};

/** ElevenLabs API key status after prompting for a key. */
export type EnteredKey = {
  /** Active key source: ELEVENLABS_API_KEY, the OS credential store, or None if unset */
  source: "environment" | "saved" | null;
  /** Whether a key is saved in the OS credential store */
  saved: boolean;
  /** Whether a key was submitted rather than cancelled */
  entered: boolean;
};

/** A file in a pinned folder, or in a folder inside it. */
export type FolderReference = {
  /** The file's name, or for the workspace's own audio its path in the directory */
  name: string;
  /** Absolute */
  path: string;
  /** Whether it is an audio file, which the app can play */
  audio: boolean;
  /** The folder it is in, from the pinned one, with forward slashes; empty for the top */
  folder: string;
  /** When the file was last written */
  modified: string;
};

export type ForgetWorkspaceArguments = {
  /** As `read_app_workspaces` returns it */
  path: string;
};

/** Why what a hotkey was pressed for was not done, for the app to say, since the press has nobody to answer. */
export type HotkeyFailure = {
  /** How many there were with it, so a view knows one it has not shown */
  number: number;
  message: string;
  reason: string | null;
};

/** Why each hotkey that does not work does not; None for one that does, or has no keys. */
export type HotkeyProblems = {
  record_computer: "taken" | "used-twice" | "not-a-hotkey" | null;
  record_microphone: "taken" | "used-twice" | "not-a-hotkey" | null;
  stop_recording: "taken" | "used-twice" | "not-a-hotkey" | null;
};

/** The keys that record while the app runs, whatever program is in front. Each is modifiers and a key, such as Ctrl+Alt+F9, or None for no keys. Recorders commonly start on F9 and stop on F10. Those keys alone, or with one modifier, are other recorders' own or a debugger's. Keys are kept as they were given, so settings with some that cannot be a hotkey still read. */
export type Hotkeys = {
  /** Starts recording the computer's audio */
  record_computer: string | null;
  /** Starts recording the microphone */
  record_microphone: string | null;
  /** Stops and saves every recording */
  stop_recording: string | null;
};

export type ImportUploadArguments = {
  /** As `upload_file` was sent it, with the whole file */
  upload: string;
  /** The folder to put it in; None for the top */
  folder?: string | null;
};

export type InstallSkillArguments = {
  /** Ids from `list_skill_agents`; those that read the shared folder have it anyway */
  agents: string[];
  /** How an agent with a folder of its own gets it: a link to the shared copy, or a copy */
  mode: "symlink" | "copy";
};

/** The Windows app's Agent Skill, where it is installed. */
export type InstalledSkill = {
  /** The agents it is for, as the skills CLI names them */
  agents: string[];
  mode: "symlink" | "copy";
};

/** What runs a model-backed capability: the agent provider, the AI model, and the reasoning effort. */
export type IntelligenceChoice = {
  agent_provider: "codex" | "claude";
  model: string;
  reasoning_effort: "low" | "medium" | "high" | "xhigh" | "max" | "ultra" | "persistent";
};

/** One AI model a model-backed capability can run on, and the reasoning efforts it takes. */
export type IntelligenceModel = {
  agent_provider: "codex" | "claude";
  /** The agent provider's own model ID */
  id: string;
  label: string;
  reasoning_efforts: ("low" | "medium" | "high" | "xhigh" | "max" | "ultra" | "persistent")[];
  /** Whether the model hears audio a tool returns, so it can listen to what it made */
  hearing: boolean;
};

/** The AI models to pick from for model-backed capabilities. */
export type IntelligenceModels = {
  /** Those of the agent providers that are installed */
  models: IntelligenceModel[];
  /** What a model-backed capability runs with when given no agent provider, model, or reasoning effort */
  default: IntelligenceChoice;
  /** What each agent provider's models run at when given no reasoning effort */
  default_reasoning_efforts: Record<string, "low" | "medium" | "high" | "xhigh" | "max" | "ultra" | "persistent">;
};

/** What was not deleted with a folder. */
export type LeftFiles = {
  /** The files in it that are not audio, by their paths, which the folder keeps */
  left: string[];
};

export type ListReferenceFolderArguments = {
  /** One of the `folders` of `read_reference_library` */
  path: string;
  /** The `after` of the page before, for the one after it */
  after?: string | null;
  /** What the files in each folder are listed by, the same for every page */
  sort?: "name" | "latest";
};

export type MoveArguments = {
  /** Its path in .audio-production */
  name: string;
  /** The path to give it; when it is taken, the next free one like it is used */
  new_name: string;
};

/** What a tool made or moved. */
export type NamedPath = {
  /** The path it has in .audio-production */
  name: string;
};

/** What a tool that takes nothing takes. */
export type NoArguments = Record<string, never>;

/** What a tool that returns nothing returns. */
export type NoResult = Record<string, never>;

export type OpenWorkspaceArguments = {
  /** The project's top-level directory; its .audio-production opens the project too */
  path: string;
};

/** One side pane of the app at one of its widths: how wide it is, and whether it shows. */
export type PaneLayout = {
  /** Its width in pixels; None for the default */
  size: number | null;
  open: boolean;
};

export type PathArguments = {
  /** Its path in .audio-production */
  name: string;
};

export type PinReferenceArguments = {
  /** A file the app offers to attach, or to unpin one of the pinned folders too */
  path: string;
  /** Whether to pin it or to unpin it */
  pinned: boolean;
};

/** The folder the person chose in the folder dialog, which is then pinned. */
export type PinnedFolder = {
  /** None when they cancelled */
  path: string | null;
};

export type ProduceAudioArguments = {
  /** How even the delivery is, from 0, the most expressive, to 1 */
  stability?: number | null;
  /** How close it keeps to the voice, from 0 to 1 */
  similarity?: number | null;
  /** How close it keeps to the recordings a professional voice clone was trained on, from 0 to 1 */
  clone_strength?: number | null;
  /** Its code, one of `SPEECH_LANGUAGES`; detected from the text when None */
  language?: string | null;
  output_format?: "mp3_44100_192" | "wav_48000" | "opus_48000_192" | "mp3_44100_128" | null;
  /** What the voice is heard through */
  filter?: "none" | "phone" | "low_quality_phone" | "bright_phone" | "old_radio" | "cheap_microphone" | "robot" | null;
  /** Where the voice is */
  room?: "none" | "small_room" | "big_room" | "hall" | "tunnel" | "street" | "valley" | "forest" | null;
  /** How much of the room is heard, from 0 to 1 */
  echo?: number | null;
  /** What is heard behind the voice */
  background?: "none" | "cafe" | "call_center" | "city" | "keyboard" | null;
  /** How far away the voice is, from 0, close, to 1 */
  distance?: number | null;
  /** Where the voice is from side to side, from -1, left, to 1, right */
  position?: number | null;
  duration_seconds?: number | null;
  /** How closely the sound follows the prompt, from 0 to 1 */
  prompt_influence?: number | null;
  /** Whether the sound loops seamlessly */
  loop?: boolean | null;
  audio_provider?: "elevenlabs" | "chatgpt" | null;
  /** What the person wants, for the agent. Can be empty with a transcript */
  prompt?: string;
  /** What the request is for, unless the prompt says otherwise */
  kind?: "sfx" | "speech" | "chat" | null;
  /** The exact words to speak */
  transcript?: string | null;
  /** The voice of the speech, by its ID or its name */
  voice?: string | null;
  /** Fill sounds in as forms in tabs without making them */
  draft?: boolean;
  /** Files for the agent to work from */
  references?: SentReference[];
  /** The audio provider's model each sound is made with */
  sfx_model?: "eleven_text_to_sound_v3" | null;
  /** How many takes of each sound to make */
  takes?: number | null;
  /** Make a new flow for the workspace and work on it from now on */
  new_flow?: boolean;
  /** The chat to go on in, by any run in it; None starts an agent in a new one */
  chat?: string | null;
  /** Another than the last session of the chat ran on starts a new session in it */
  agent_provider?: "codex" | "claude" | null;
  /** The agent provider's model, as `list_intelligence_models` has it */
  model?: string | null;
  reasoning_effort?: "low" | "medium" | "high" | "xhigh" | "max" | "ultra" | "persistent" | null;
};

export type ReadAudioActivityArguments = {
  /** The `cursor` of an earlier result, for only the events since */
  after?: string | null;
};

export type ReadHotkeysArguments = {
  /** Let go of the hotkeys for the next 2 seconds, so the person can type the keys of one in the app */
  hold?: boolean;
};

/** A workspace opened in the app before. */
export type RecentWorkspace = {
  /** Absolute */
  path: string;
  /** Whether it is no longer a folder on this machine */
  missing: boolean;
};

export type RecordAudioArguments = {
  /** Everything the computer plays, or a microphone */
  source: "computer" | "microphone";
  /** The id of the microphone, as `list_recording_devices` returns it; None for the system's default */
  device?: string | null;
};

export type RecordingArguments = {
  /** As `read_recordings` returns it */
  id: string;
};

/** A microphone or another audio input of this computer. */
export type RecordingDevice = {
  /** The system's own ID for it, which it keeps when it is connected again */
  id: string;
  name: string;
};

/** The audio inputs connected to this computer. */
export type RecordingDevices = {
  devices: RecordingDevice[];
  /** The id of the one the system uses when none is picked; None when none is connected */
  default: string | null;
};

/** A file the app offers to attach to a message. */
export type ReferenceEntry = {
  /** The file's name, or for the workspace's own audio its path in the directory */
  name: string;
  /** Absolute */
  path: string;
  /** Whether it is an audio file, which the app can play */
  audio: boolean;
};

/** Some of the files in a pinned folder, in the order the folder lists them. */
export type ReferenceFolderPage = {
  entries: FolderReference[];
  /** Where the next page starts, to pass back as `after`; None once every file is listed */
  after: string | null;
};

/** The files the app offers to attach besides the workspace's audio, of what is still there. */
export type ReferenceLibrary = {
  pinned: ReferenceEntry[];
  /** What an agent here was given before, the latest first */
  used: ReferenceEntry[];
  /** The pinned folders, whose files `list_reference_folder` lists */
  folders: string[];
};

/** What the lists of files to attach to a message are in the order of. */
export type ReferenceSorts = {
  /** The workspace's audio, apart from the file list's `audio_sort` */
  audio: "name" | "latest";
  /** `latest` is the last given to an agent first */
  used: "name" | "latest";
  /** `latest` is the last pinned first */
  pinned: "name" | "latest";
  /** The files in the pinned folders */
  folders: "name" | "latest";
};

export type RenameChatArguments = {
  name: string;
  /** Any run in the chat */
  run_id: string;
};

/** One line of a run's events.jsonl. */
export type RunEvent = {
  time: string;
  run_id: string;
  kind: "started" | "agent" | "steered" | "finished" | "failed";
  /** What happened, for a person to read */
  text: string;
  data: Record<string, unknown>;
};

/** One request to an agent, as runs.json keeps it while it runs and after. */
export type RunRecord = {
  id: string;
  prompt: string;
  /** What it was sent with, such as the model and what the person picked */
  request: Record<string, unknown>;
  /** Who asked, such as `app` */
  origin: string | null;
  /** What ran the agent */
  agent_provider: "codex" | "claude" | null;
  /** The agent's session, which a later run can resume */
  session_id: string | null;
  /** The id of the first run of the chat it is in, its own when it started one */
  chat: string;
  status: "running" | "done" | "failed" | "cancelled" | "timed-out";
  /** The process running it; a `running` run whose process is gone has crashed */
  pid: number;
  started: string;
  last_event: string | null;
  finished: string | null;
  usage: RunUsage | null;
  error: string | null;
};

/** What an agent's run used: the tokens its agent provider reported, and what they cost. */
export type RunUsage = {
  input_tokens: number;
  output_tokens: number;
  /** US dollars, when the agent provider reports it; None if unknown */
  cost: number | null;
};

export type SaveSettingsArguments = {
  /** What `read_app_settings` returns, changed */
  settings: AppSettings;
};

export type SaveStateArguments = {
  /** What `read_app_state` returns, changed */
  state: AppState;
};

export type SaveTrackArguments = {
  /** The recording's path in .audio-production */
  recording: string;
  /** The program, one of the recording's `tracks` as `list_audio` returns them */
  track: string;
};

/** One program's track of a recording, saved as an audio file of its own. */
export type SavedTrack = {
  /** The new audio file's path in the directory, with forward slashes */
  name: string;
  recording: string;
  /** The program it is of */
  track: string;
  duration_seconds: number;
};

/** A file for an agent to work from: one sent up from the view, or one on this machine the app offers. */
export type SentReference = {
  /** As `upload_file` was sent it, with the whole file */
  upload: string | null;
  /** An audio file of the workspace, or a file that `read_reference_library`, `list_reference_folder`, or `choose_references` returned */
  path: string | null;
};

/** An ElevenLabs flow, the canvas a workspace's sound effects are made on, a node for each sound. */
export type SfxFlow = {
  id: string;
  name: string;
  /** Where it opens in ElevenLabs */
  url: string;
  created: string;
};

/** The audio provider's models a sound effect is made with. */
export type SfxModels = {
  models: "eleven_text_to_sound_v3"[];
  /** The one a request that names none is made with */
  default: "eleven_text_to_sound_v3";
};

/** What a sound effect is made with besides its prompt. None leaves one to the audio provider. */
export type SfxParameters = {
  duration_seconds: number | null;
  /** How closely the sound follows the prompt, from 0 to 1 */
  prompt_influence: number | null;
  /** Whether the sound loops seamlessly */
  loop: boolean | null;
};

export type ShowFileArguments = {
  /** An audio file's or a folder's path in .audio-production; None for .audio-production */
  name?: string | null;
};

/** An agent the skills CLI knows, which the Windows app's Agent Skill can be installed for. */
export type SkillAgent = {
  id: string;
  name: string;
  /** Where it reads its skills from */
  folder: string;
  /** Whether it reads the shared folder, which always has the skill */
  shares: boolean;
  /** Whether it is on this computer */
  detected: boolean;
};

/** The agents, as the skills CLI lists them. */
export type SkillAgents = {
  /** The person's folder, which the agents' folders are in */
  home: string;
  /** The shared folder */
  shared: string;
  agents: SkillAgent[];
  /** The ids of the agents on this computer that have the skill */
  installed: string[];
};

/** What speech was made with besides its text. A choice is kept by its name alone, so one kept that the tool no longer offers still reads. */
export type Speech = {
  voice_id: string;
  /** The voice's name then */
  voice: string;
  stability: number;
  similarity: number;
  /** None when it was left to ElevenLabs */
  clone_strength: number | null;
  /** None when it was detected from the text */
  language: string | null;
  /** ElevenLabs's own name for it */
  output_format: string;
  filter: string | null;
  room: string | null;
  /** None without a room */
  echo: number | null;
  background: string | null;
  distance: number;
  position: number;
};

/** One named group of delivery tags shown in the speech transcript editor. */
export type SpeechTagGroup = {
  label: string;
  tags: string[];
};

/** What started this server. */
export type StartedBy = {
  /** None when it was not the Windows app */
  windows_app: WindowsApp | null;
};

/** The run a request from the chat started. */
export type StartedRun = {
  /** As `read_audio_activity` then has it */
  run_id: string;
};

export type SteerAudioArguments = {
  message: string;
  /** The run of the agent to tell */
  run_id: string;
  /** Files for the agent to work from */
  references?: SentReference[];
};

export type UploadFileArguments = {
  /** The view's own id for the upload, 16 to 64 lowercase hex digits */
  upload: string;
  /** The file's name */
  name: string;
  /** Where in the file the piece goes, in bytes */
  offset: number;
  /** The piece, as base64 */
  data: string;
};

export type ViewAudioArguments = {
  /** The audio file's path in .audio-production, such as footsteps/gravel.wav */
  name: string;
  /** How many peaks to return */
  bins?: number;
  /** A program in the file's `tracks`, for what it played; None for the file itself */
  track?: string | null;
};

/** One of the user's voices in ElevenLabs: one they made, or one they saved from its library. */
export type Voice = {
  id: string;
  name: string;
  description: string | null;
  /** What ElevenLabs lists it by, such as its gender, age, and accent */
  labels: Record<string, string>;
  /** Whether it is the user's own; False for one saved from the library */
  made: boolean;
  /** Whether it is a professional voice clone trained for Eleven v4 */
  takes_clone_strength: boolean;
  /** How many times what speech usually costs it does */
  price: number;
  /** When its owner takes it out of the library; None when they do not */
  withdrawn: string | null;
  /** A clip of it, which is free to play */
  preview_url: string | null;
};

/** The user's voices in ElevenLabs, those they made first. */
export type Voices = {
  voices: Voice[];
};

/** What the Windows app that started the app's server is like now. */
export type WindowsApp = {
  version: string;
  /** The newer version there is to update to; None when there is none */
  update: string | null;
  updating: boolean;
  /** Whether it starts when the person signs in to Windows */
  start_at_sign_in: boolean;
  /** None when the Agent Skill is not installed */
  skill: InstalledSkill | null;
};

/** `AppSettings()` in Python. */
export const DEFAULT_APP_SETTINGS: AppSettings = {
  "theme": "system",
  "wide": {
    "files": {
      "size": null,
      "open": true
    },
    "chat": {
      "size": null,
      "open": true
    }
  },
  "medium": {
    "files": {
      "size": null,
      "open": true
    },
    "chat": {
      "size": null,
      "open": true
    }
  },
  "left_pane": "audio",
  "audio_sort": "name",
  "chat_sort": "latest",
  "reference_sorts": {
    "audio": "name",
    "used": "latest",
    "pinned": "name",
    "folders": "name"
  },
  "dialogs": {},
  "recording_device": null,
  "hotkeys": {
    "record_computer": "Ctrl+Alt+F8",
    "record_microphone": "Ctrl+Alt+F9",
    "stop_recording": "Ctrl+Alt+F10"
  },
  "speech_tag_groups": null,
  "composer_height": null
};

/** `AppState()` in Python. */
export const DEFAULT_APP_STATE: AppState = {
  "closed_folders": [],
  "closed_reference_folders": [],
  "closed_chats": [],
  "tabs": [],
  "active": null,
  "new_audio": [],
  "making": [],
  "drafts": [],
  "kind": "sfx",
  "sfx": {
    "duration_seconds": null,
    "prompt_influence": null,
    "loop": null,
    "audio_provider": "elevenlabs",
    "sfx_model": null,
    "takes": 1,
    "agent_provider": null,
    "model": null,
    "reasoning_effort": null
  },
  "speech": {
    "stability": null,
    "similarity": null,
    "clone_strength": null,
    "language": null,
    "output_format": null,
    "filter": null,
    "room": null,
    "echo": null,
    "background": null,
    "distance": null,
    "position": null,
    "voice_id": null,
    "voice": null,
    "takes": 1
  },
  "revision": 0
};

/** `AudioImports()` in Python. */
export const DEFAULT_AUDIO_IMPORTS: AudioImports = {
  "audio": [],
  "folders": [],
  "refused": []
};

/** `AudioRelinking()` in Python. */
export const DEFAULT_AUDIO_RELINKING: AudioRelinking = {
  "relinked": [],
  "linked": [],
  "likely": [],
  "gone": []
};

/** `NoResult()` in Python. */
export const DEFAULT_NO_RESULT: NoResult = {};

/** Each tool the view calls: what it takes, and what it returns. */
export type ViewTools = {
  list_audio: { arguments: NoArguments; result: AppAudio };
  view_audio: { arguments: ViewAudioArguments; result: AudioView };
  move_audio: { arguments: MoveArguments; result: NamedPath };
  copy_audio: { arguments: MoveArguments; result: NamedPath };
  delete_audio: { arguments: PathArguments; result: NoResult };
  create_folder: { arguments: PathArguments; result: NamedPath };
  move_folder: { arguments: MoveArguments; result: NamedPath };
  delete_folder: { arguments: PathArguments; result: LeftFiles };
  upload_file: { arguments: UploadFileArguments; result: NoResult };
  import_audio: { arguments: ImportUploadArguments; result: AudioImports };
  choose_audio: { arguments: ChooseAudioArguments; result: AudioImports };
  relink_audio: { arguments: PathArguments; result: AudioRelinking };
  show_in_file_manager: { arguments: ShowFileArguments; result: NoResult };
  read_app_settings: { arguments: NoArguments; result: AppSettings };
  save_app_settings: { arguments: SaveSettingsArguments; result: AppSettings };
  read_app_state: { arguments: NoArguments; result: AppState };
  save_app_state: { arguments: SaveStateArguments; result: AppState };
  read_app_workspaces: { arguments: NoArguments; result: AppWorkspaces };
  open_app_workspace: { arguments: OpenWorkspaceArguments; result: AppWorkspaces };
  choose_app_workspace: { arguments: ChooseWorkspaceArguments; result: ChosenWorkspace };
  forget_app_workspace: { arguments: ForgetWorkspaceArguments; result: AppWorkspaces };
  record_audio: { arguments: RecordAudioArguments; result: AppRecording };
  read_recordings: { arguments: NoArguments; result: AppRecordings };
  pause_recording: { arguments: RecordingArguments; result: AppRecordings };
  resume_recording: { arguments: RecordingArguments; result: AppRecordings };
  stop_recording: { arguments: RecordingArguments; result: AppRecordings };
  save_track: { arguments: SaveTrackArguments; result: SavedTrack };
  list_recording_devices: { arguments: NoArguments; result: RecordingDevices };
  read_hotkeys: { arguments: ReadHotkeysArguments; result: AppHotkeys };
  choose_references: { arguments: NoArguments; result: ChosenReferences };
  read_reference_library: { arguments: NoArguments; result: ReferenceLibrary };
  list_reference_folder: { arguments: ListReferenceFolderArguments; result: ReferenceFolderPage };
  pin_reference: { arguments: PinReferenceArguments; result: NoResult };
  pin_reference_folder: { arguments: NoArguments; result: PinnedFolder };
  produce_audio: { arguments: ProduceAudioArguments; result: StartedRun };
  create_chatgpt_sfx: { arguments: CreateChatGPTArguments; result: AudioCreated };
  create_elevenlabs_sfx: { arguments: CreateSfxArguments; result: AudioCreated };
  create_elevenlabs_speech: { arguments: CreateSpeechArguments; result: AudioCreated };
  list_voices: { arguments: NoArguments; result: Voices };
  steer_audio: { arguments: SteerAudioArguments; result: NoResult };
  cancel_audio: { arguments: CancelAudioArguments; result: NoResult };
  rename_chat: { arguments: RenameChatArguments; result: NoResult };
  read_audio_activity: { arguments: ReadAudioActivityArguments; result: AudioActivity };
  list_sfx_models: { arguments: NoArguments; result: SfxModels };
  list_intelligence_models: { arguments: NoArguments; result: IntelligenceModels };
  list_agent_providers: { arguments: NoArguments; result: AgentProviders };
  list_audio_providers: { arguments: NoArguments; result: AudioProviders };
  sign_in_audio_provider: { arguments: AgentProviderArguments; result: NoResult };
  read_elevenlabs_key: { arguments: NoArguments; result: ElevenLabsKeyStatus };
  enter_elevenlabs_key: { arguments: NoArguments; result: EnteredKey };
  clear_elevenlabs_key: { arguments: NoArguments; result: ElevenLabsKeyStatus };
  read_windows_app: { arguments: NoArguments; result: StartedBy };
  change_windows_app: { arguments: ChangeWindowsAppArguments; result: WindowsApp };
  check_for_update: { arguments: NoArguments; result: WindowsApp };
  install_update: { arguments: NoArguments; result: WindowsApp };
  install_agent_provider: { arguments: AgentProviderArguments; result: WindowsApp };
  list_skill_agents: { arguments: NoArguments; result: SkillAgents };
  install_skill: { arguments: InstallSkillArguments; result: WindowsApp };
  remove_skill: { arguments: NoArguments; result: WindowsApp };
};
