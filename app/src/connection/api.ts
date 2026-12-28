import type { CallToolResult } from "@modelcontextprotocol/client";

import type {
  AgentProviderArguments,
  AgentProviders,
  AppAudio,
  AppHotkeys,
  AppRecording,
  AppRecordings,
  AppSettings,
  AppState,
  AppWorkspaces,
  AudioImports,
  AudioProviders,
  AudioView,
  CreateChatGPTArguments,
  CreateSfxArguments,
  CreateSpeechArguments,
  ElevenLabsKeyStatus,
  InstallSkillArguments,
  IntelligenceModels,
  ProduceAudioArguments,
  RecordAudioArguments,
  RecordingDevices,
  ReferenceEntry,
  ReferenceFolderPage,
  ReferenceLibrary,
  SavedTrack,
  SentReference,
  AudioActivity,
  AudioCall,
  SfxModels,
  SkillAgents,
  ViewTools,
  Voices,
  WindowsApp,
} from "@/connection/api.gen";
import { app } from "@/connection/app";
import { AppError } from "@/connection/errors";
import { answered, UNREACHABLE, until } from "@/connection/online";

const AUDIO_PREFIX = "audio-production://audio/";
const REFERENCE_PREFIX = "audio-production://reference/";
const VOICE_PREFIX = "audio-production://voice/";

// What the server takes and returns is written from its own tools, so a call here cannot name what it does not have.
export type * from "@/connection/api.gen";

/** `FileSort` in schemas.py: what a list of files is in the order of. */
export type FileSort = AppSettings["audio_sort"];
export type SoundKind = AudioCall["kind"];
/** What a message to the agent is for: a kind of sound, or just to chat. */
export type RequestKind = AppState["kind"];
export type SpeechFormat = NonNullable<CreateSpeechArguments["output_format"]>;
export type SpeechFilter = NonNullable<CreateSpeechArguments["filter"]>;
export type SpeechRoom = NonNullable<CreateSpeechArguments["room"]>;
export type SpeechBackground = NonNullable<CreateSpeechArguments["background"]>;

// How many parts of an audio file are read at once.
const READS_AT_ONCE = 4;
// A window that asks the person for something stays open for as long as they take to answer it.
const DIALOG_TIMEOUT_MS = 3_600_000;
// Copying, converting, or deleting a long recording, or many files, takes a while.
const FILES_TIMEOUT_MS = 600_000;
// Asking an agent provider's runtime something starts it first, and so does starting a run.
const RUNTIME_TIMEOUT_MS = 120_000;
// Listing the agents a skill can be installed for gets the skills CLI ready first, which can mean downloading Node.
const SKILL_TIMEOUT_MS = 340_000;
// Making a sound starts a runtime, waits its turn on the flow, and then waits for the takes.
const SOUND_TIMEOUT_MS = 300_000;
// A long speech transcript can take several minutes.
const SPEECH_TIMEOUT_MS = 900_000;

// What a call fails with when the app no longer shows the workspace the view does.
const WORKSPACE_LOST: ReadonlySet<string | null> = new Set([
  "workspace-changed",
  "no-workspace",
  "no-such-workspace",
]);

// The workspace the view shows, which every call names, so the server refuses one sent as the app switched rather
// than make it in the other workspace; null before one is picked.
let shown: string | null = null;
let lost: () => void = () => {};

/** Name `workspace` in every call from now on. */
export function showWorkspace(workspace: string | null) {
  shown = workspace;
}

/** Call `listener` whenever a call finds the app shows another workspace, none, or one whose folder is gone. */
export function onWorkspaceLost(listener: () => void) {
  lost = listener;
}

let untilThere: (path: string) => Promise<void> = () => Promise.resolve();

/**
 * Have what is asked of the server about a file wait for `there`, which resolves once the server has something at the
 * path, since the view shows a file under a new name before the server has given it.
 */
export function holdUntil(there: (path: string) => Promise<void>) {
  untilThere = there;
}

function textOf(result: CallToolResult): string {
  return result.content
    .flatMap((block) => (block.type === "text" ? [block.text] : []))
    .join("\n");
}

async function call(
  name: string,
  args: Record<string, unknown>,
  timeout?: number,
): Promise<CallToolResult> {
  const result = await answered(
    app.callServerTool(
      {
        name,
        arguments: shown === null ? args : { ...args, workspace: shown },
      },
      timeout ? { timeout } : undefined,
    ),
  );
  if (result.isError) {
    const failure = result.structuredContent as
      { reason?: string | null } | undefined;
    if (WORKSPACE_LOST.has(failure?.reason ?? null)) {
      lost();
    }
    throw new AppError(
      textOf(result) || `\`${name}\` failed.`,
      failure?.reason ?? null,
    );
  }
  return result;
}

/** Call one of the tools the server has for the view, with what it takes, for what it returns. */
async function callTool<Name extends keyof ViewTools>(
  name: Name,
  args: ViewTools[Name]["arguments"],
  timeout?: number,
): Promise<ViewTools[Name]["result"]> {
  const result = await call(name, args, timeout);
  if (!result.structuredContent) {
    throw new AppError(
      `\`${name}\` returned nothing. Check that the server is Audio Production.`,
    );
  }
  return result.structuredContent as ViewTools[Name]["result"];
}

/**
 * As `callTool`, for a read, or a save of what the person picked, which do as well late or twice: while the server does
 * not answer it waits, and is sent again once the server does.
 */
async function callOnceAnswered<Name extends keyof ViewTools>(
  name: Name,
  args: ViewTools[Name]["arguments"],
  timeout?: number,
): Promise<ViewTools[Name]["result"]> {
  for (;;) {
    try {
      return await callTool(name, args, timeout);
    } catch (cause) {
      if (!(cause instanceof AppError && cause.reason === UNREACHABLE)) {
        throw cause;
      }
      await until(true);
    }
  }
}

/** The audio files and the folders in the app's workspace, and the revision of what the app keeps for them. */
export async function listAudio(): Promise<AppAudio> {
  const listing = await callOnceAnswered("list_audio", {});
  if (!Array.isArray(listing.audio)) {
    throw new AppError(
      "`list_audio` returned no audio. Check that the server is this version of Audio Production.",
    );
  }
  return listing;
}

/** How long the file, or one of its tracks, is, and its loudest sample in each of `bins` slices, for drawing its waveform. */
export async function viewAudio(
  name: string,
  bins: number,
  track: string | null,
): Promise<AudioView> {
  await untilThere(name);
  return callOnceAnswered("view_audio", { name, bins, track });
}

/** Rename an audio file, or move it, and return the name it took. */
export async function moveAudio(name: string, to: string): Promise<string> {
  return (await callTool("move_audio", { name, new_name: to })).name;
}

/** Copy an audio file, and return the name of the copy. */
export async function copyAudio(name: string, to: string): Promise<string> {
  const args = { name, new_name: to };
  return (await callTool("copy_audio", args, FILES_TIMEOUT_MS)).name;
}

/** Move an audio file to the machine's trash. */
export async function deleteAudio(name: string): Promise<void> {
  await callTool("delete_audio", { name }, FILES_TIMEOUT_MS);
}

/** Make a folder, and return the name it took. */
export async function createFolder(name: string): Promise<string> {
  return (await callTool("create_folder", { name })).name;
}

/** Rename a folder, or move it with everything in it, and return the name it took. */
export async function moveFolder(name: string, to: string): Promise<string> {
  return (await callTool("move_folder", { name, new_name: to })).name;
}

/** Move a folder with the audio in it to the machine's trash, and return the files left in it, which are not audio. */
export async function deleteFolder(name: string): Promise<string[]> {
  return (await callTool("delete_folder", { name }, FILES_TIMEOUT_MS)).left;
}

/** Send the piece of a file that goes at `offset`, as base64. The same piece again lands where it did. */
export async function uploadFile(
  upload: string,
  name: string,
  offset: number,
  data: string,
): Promise<void> {
  await callOnceAnswered("upload_file", { upload, name, offset, data });
}

/** Bring a file that was sent up into `folder`, null for the top. */
export function importAudio(
  upload: string,
  folder: string | null,
): Promise<AudioImports> {
  return callTool("import_audio", { upload, folder }, FILES_TIMEOUT_MS);
}

/** Ask the person for audio files, or for a folder of them, and bring what they choose into `folder`, null for the top. */
export function chooseAudio(
  folder: string | null,
  folders: boolean,
): Promise<AudioImports> {
  return callTool("choose_audio", { folder, folders }, DIALOG_TIMEOUT_MS);
}

/** Link the sound `name`, which was moved and changed outside the app, to the file that may be it. */
export async function relinkAudio(name: string): Promise<void> {
  await callTool("relink_audio", { name });
}

/** Show a file or a folder in the machine's file manager, or with null the folder the audio is in. */
export async function showInFileManager(name: string | null): Promise<void> {
  if (name !== null) {
    await untilThere(name);
  }
  await callTool("show_in_file_manager", { name });
}

type AudioPart = {
  bytes: Uint8Array<ArrayBuffer>;
  /** How long the whole file is, in bytes. */
  size: number;
  type: string | undefined;
};

/** One part of the audio at a URI, from `offset` in bytes: as much as the server sends in one read. */
async function readAudioPart(
  uriAt: (offset: number) => string,
  offset: number,
): Promise<AudioPart> {
  const uri = uriAt(offset);
  const result = await answered(app.readServerResource({ uri }));
  const content = result.contents[0];
  if (!content || !("blob" in content)) {
    throw new AppError(`${uri} came back without its file.`);
  }
  const text = atob(content.blob);
  const bytes = new Uint8Array(text.length);
  for (let index = 0; index < text.length; index += 1) {
    bytes[index] = text.charCodeAt(index);
  }
  const size = content._meta?.size;
  return {
    bytes,
    size: typeof size === "number" ? size : offset + bytes.length,
    type: content.mimeType,
  };
}

/**
 * The audio at a URI, for playing from an object URL: the view's content security policy lets it load audio from nowhere
 * else. A format a browser does not play arrives as a FLAC made from the file. It is read in parts, a few at once, since
 * a browser ends a view sent a whole long file in one message.
 */
async function readWhole(uriAt: (offset: number) => string): Promise<Blob> {
  const first = await readAudioPart(uriAt, 0);
  const parts = [first.bytes];
  const offsets: number[] = [];
  if (first.bytes.length > 0) {
    for (
      let offset = first.bytes.length;
      offset < first.size;
      offset += first.bytes.length
    ) {
      offsets.push(offset);
    }
  }
  for (let next = 0; next < offsets.length; next += READS_AT_ONCE) {
    const read = await Promise.all(
      offsets
        .slice(next, next + READS_AT_ONCE)
        .map((offset) => readAudioPart(uriAt, offset)),
    );
    if (read.some((part) => part.size !== first.size)) {
      throw new AppError(
        "The file changed while it was being read. Play it again.",
      );
    }
    parts.push(...read.map((part) => part.bytes));
  }
  return new Blob(parts, { type: first.type });
}

/** The audio of a file, or of one of its tracks, for playing. */
export async function readAudio(
  name: string,
  track: string | null,
): Promise<Blob> {
  await untilThere(name);
  const path = name.split("/").map(encodeURIComponent).join("/");
  const of = track === null ? "" : `&track=${encodeURIComponent(track)}`;
  return readWhole((offset) => `${AUDIO_PREFIX}${path}?offset=${offset}${of}`);
}

/** The audio of a file the app offers to attach, by its path on the machine the app runs on, for playing. */
export function readReferenceAudio(path: string): Promise<Blob> {
  return readWhole(
    (offset) =>
      `${REFERENCE_PREFIX}${encodeURIComponent(path)}?offset=${offset}`,
  );
}

/** The preview clip of one of the user's ElevenLabs voices, by its ID, for playing. */
export function readVoicePreview(voiceId: string): Promise<Blob> {
  return readWhole(
    (offset) =>
      `${VOICE_PREFIX}${encodeURIComponent(voiceId)}?offset=${offset}`,
  );
}

/** How the person set up the app, the same in every workspace. */
export function readAppSettings(): Promise<AppSettings> {
  return callOnceAnswered("read_app_settings", {});
}

/** Keep the app's settings for the person, replacing the ones kept before. */
export function saveAppSettings(settings: AppSettings): Promise<AppSettings> {
  return callOnceAnswered("save_app_settings", { settings });
}

/** What the person last picked in the app for the audio in its workspace. */
export function readAppState(): Promise<AppState> {
  return callOnceAnswered("read_app_state", {});
}

/** Keep what the person picked for the audio in the app's workspace, replacing what was kept before. */
export function saveAppState(state: AppState): Promise<AppState> {
  return callOnceAnswered("save_app_state", { state });
}

/** The workspace the app shows, and those opened in it, newest first. */
export function readAppWorkspaces(): Promise<AppWorkspaces> {
  return callOnceAnswered("read_app_workspaces", {});
}

/** Show the audio in the workspace at `path`, keeping it as the one opened last. */
export function openAppWorkspace(path: string): Promise<AppWorkspaces> {
  return callTool("open_app_workspace", { path });
}

/**
 * Ask the person for a workspace in their folder dialog; null if they cancel. With `isNew` the dialog is for a new
 * one, whose folder they pick or make there.
 */
export async function chooseAppWorkspace(
  isNew = false,
): Promise<string | null> {
  const chosen = await callTool(
    "choose_app_workspace",
    { new: isNew },
    DIALOG_TIMEOUT_MS,
  );
  return chosen.path;
}

/** Drop the workspace at `path` from those offered, leaving its folder as it is. */
export function forgetAppWorkspace(path: string): Promise<AppWorkspaces> {
  return callTool("forget_app_workspace", { path });
}

/** Start recording into the app's workspace; resolves once it is recording. */
export function recordAudio(
  request: RecordAudioArguments,
): Promise<AppRecording> {
  return callTool("record_audio", request);
}

/** The recordings going in the app, in any workspace, and those that ended early. */
export function readRecordings(): Promise<AppRecordings> {
  return callOnceAnswered("read_recordings", {});
}

export function pauseRecording(id: string): Promise<AppRecordings> {
  return callTool("pause_recording", { id });
}

export function resumeRecording(id: string): Promise<AppRecordings> {
  return callTool("resume_recording", { id });
}

/** End a recording, or let go of one that ended early; resolves once its file is saved. */
export function stopRecording(id: string): Promise<AppRecordings> {
  return callTool("stop_recording", { id });
}

/** Save what one program played in a recording as an audio file beside it. */
export async function saveTrack(
  recording: string,
  track: string,
): Promise<SavedTrack> {
  await untilThere(recording);
  return callTool("save_track", { recording, track });
}

/** The microphones and other audio inputs connected to the computer. */
export function listRecordingDevices(): Promise<RecordingDevices> {
  return callOnceAnswered("list_recording_devices", {});
}

/** Whether each hotkey works; with `hold`, they are let go of for the next 2 seconds. */
export function readHotkeys(hold: boolean): Promise<AppHotkeys> {
  return callOnceAnswered("read_hotkeys", { hold });
}

/** Ask the person for files for an agent to work from, in the machine's own dialog; none if they cancel. */
export async function chooseReferences(): Promise<ReferenceEntry[]> {
  return (await callTool("choose_references", {}, DIALOG_TIMEOUT_MS))
    .references;
}

/** The files the app offers to attach besides the workspace's audio, and the folders pinned to attach files from. */
export function readReferenceLibrary(): Promise<ReferenceLibrary> {
  return callOnceAnswered("read_reference_library", {});
}

/**
 * A page of the files in a pinned folder, those of each folder in it as `sort` says; `after` is what the page before
 * gave, null for the first.
 */
export function listReferenceFolder(
  path: string,
  sort: FileSort,
  after: string | null,
): Promise<ReferenceFolderPage> {
  return callOnceAnswered("list_reference_folder", { path, sort, after });
}

/** Pin a file the app offers to attach, or unpin a file or a folder. */
export async function pinReference(
  path: string,
  pinned: boolean,
): Promise<void> {
  await callTool("pin_reference", { path, pinned });
}

/** Ask the person for a folder to attach files from, and pin it; null if they cancel. */
export async function pinReferenceFolder(): Promise<string | null> {
  return (await callTool("pin_reference_folder", {}, DIALOG_TIMEOUT_MS)).path;
}

/**
 * Start an agent in the app's workspace on a request for sounds, and return its run's id. The agent runs in a
 * process of its own, so it goes on when the app closes.
 */
export async function produceAudio(
  request: ProduceAudioArguments,
): Promise<string> {
  const started = await callTool("produce_audio", request, RUNTIME_TIMEOUT_MS);
  return started.run_id;
}

/** Each Sound take can stay pending for up to sixteen minutes. */
export async function createChatGPTSfx(
  request: CreateChatGPTArguments,
): Promise<void> {
  await callTool(
    "create_chatgpt_sfx",
    request,
    (request.takes ?? 1) * 1_200_000,
  );
}

/** Make a sound in ElevenLabs with no agent; resolves once it is saved. */
export async function createElevenlabsSfx(
  request: CreateSfxArguments,
): Promise<void> {
  await callTool("create_elevenlabs_sfx", request, SOUND_TIMEOUT_MS);
}

/** Make speech in ElevenLabs with no agent; resolves once it is saved. */
export async function createElevenlabsSpeech(
  request: CreateSpeechArguments,
): Promise<void> {
  await callTool("create_elevenlabs_speech", request, SPEECH_TIMEOUT_MS);
}

/** The user's voices in ElevenLabs, for speech. */
export function listVoices(): Promise<Voices> {
  return callTool("list_voices", {}, RUNTIME_TIMEOUT_MS);
}

/** Send a message to the agent of the run `runId` while it works, with files for it to work from. */
export async function steerAudio(
  runId: string,
  message: string,
  references: SentReference[],
): Promise<void> {
  await callTool("steer_audio", { message, run_id: runId, references });
}

/** Ask the agent of the run `runId` to stop. */
export async function cancelAudio(runId: string): Promise<void> {
  await callTool("cancel_audio", { run_id: runId });
}

/** Give the chat that has the run `runId` another name. */
export async function renameChat(name: string, runId: string): Promise<void> {
  await callTool("rename_chat", { name, run_id: runId });
}

/** What the workspace's agents did and made; with `after`, a cursor an earlier read gave, only the events since. */
export function readAudioActivity(
  after: string | null,
): Promise<AudioActivity> {
  return callOnceAnswered("read_audio_activity", { after });
}

/** The ElevenLabs models a sound effect is made with. */
export function listSfxModels(): Promise<SfxModels> {
  return callOnceAnswered("list_sfx_models", {});
}

/** The AI models an agent runs on, and the default. */
export function listIntelligenceModels(): Promise<IntelligenceModels> {
  return callOnceAnswered("list_intelligence_models", {});
}

/** Each agent provider, and whether and how it is signed in. */
export function listAgentProviders(): Promise<AgentProviders> {
  return callOnceAnswered("list_agent_providers", {}, RUNTIME_TIMEOUT_MS);
}

/** Each audio provider, and whether each agent provider is signed in to it. */
export function listAudioProviders(): Promise<AudioProviders> {
  return callOnceAnswered("list_audio_providers", {}, RUNTIME_TIMEOUT_MS);
}

/** Sign an agent provider in to ElevenLabs in a terminal window and the browser, and return once it is. */
export async function signInAudioProvider(
  agentProvider: AgentProviderArguments["agent_provider"],
): Promise<void> {
  await callTool(
    "sign_in_audio_provider",
    { agent_provider: agentProvider },
    DIALOG_TIMEOUT_MS,
  );
}

/** Where the ElevenLabs API key comes from. The key itself never reaches the view. */
export function readElevenLabsKey(): Promise<ElevenLabsKeyStatus> {
  return callOnceAnswered("read_elevenlabs_key", {});
}

/** Have the person type the key into a window on the machine the server runs on, which saves it there. */
export function enterElevenLabsKey(): Promise<ElevenLabsKeyStatus> {
  return callTool("enter_elevenlabs_key", {}, DIALOG_TIMEOUT_MS);
}

/** Forget the saved key. */
export function clearElevenLabsKey(): Promise<ElevenLabsKeyStatus> {
  return callTool("clear_elevenlabs_key", {});
}

/** What the Windows app is like; null when it is not what started the server. */
export async function readWindowsApp(): Promise<WindowsApp | null> {
  return (await callTool("read_windows_app", {})).windows_app;
}

export function changeWindowsApp(
  changes: ViewTools["change_windows_app"]["arguments"],
): Promise<WindowsApp> {
  return callTool("change_windows_app", changes);
}

/** Have the Windows app look for a newer version. */
export function checkForUpdate(): Promise<WindowsApp> {
  return callTool("check_for_update", {});
}

/** Have the Windows app install the newer version, which ends the server. */
export function installUpdate(): Promise<WindowsApp> {
  return callTool("install_update", {});
}

/** Have the Windows app install the tool again with an agent provider it lacks, which ends the server. */
export function installAgentProvider(
  agentProvider: AgentProviderArguments["agent_provider"],
): Promise<WindowsApp> {
  return callTool("install_agent_provider", { agent_provider: agentProvider });
}

/** The agents the Agent Skill can be installed for. */
export function listSkillAgents(): Promise<SkillAgents> {
  return callTool("list_skill_agents", {}, SKILL_TIMEOUT_MS);
}

export function installSkill(
  agents: string[],
  mode: InstallSkillArguments["mode"],
): Promise<WindowsApp> {
  return callTool("install_skill", { agents, mode }, SKILL_TIMEOUT_MS);
}

export function removeSkill(): Promise<WindowsApp> {
  return callTool("remove_skill", {}, SKILL_TIMEOUT_MS);
}
