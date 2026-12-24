import { useSyncExternalStore } from "react";

import {
  cancelSfx,
  chooseReferences,
  produceSfx,
  renameChat,
  steerSfx,
  type AppSfxPicks,
  type ProduceSfxArguments,
  type ReferenceEntry,
  type SentReference,
  type SfxModels,
} from "@/connection/api";
import { describe } from "@/connection/errors";
import { readSfxActivityOn, showChatName } from "@/features/chat/activity";
import type { Agent, SessionAgent } from "@/features/chat/agents";
import { useThreads, type Thread } from "@/features/chat/thread";
import { readDrop } from "@/features/files/drops";
import { listedDirectory, pathIn } from "@/features/files/listing";
import { onRenamed } from "@/features/files/renames";
import { newUploadId, sendFile } from "@/features/files/uploads";
import { updateAppState } from "@/features/workspaces/app-state";
import { movedPath, within } from "@/lib/paths";

/** What a new conversation's message is kept under until it is sent. */
export const NEW_CHAT = "new";

/** The conversation in view: one not started yet, or the one a run is a turn of. Null for the latest there is. */
type Selection = { kind: "new" } | { kind: "run"; id: string } | null;

/** A file that goes with a message, for the agent to work from. */
export type Reference = {
  /** Its path when it is on the machine the app runs on, and else the upload that holds it. */
  id: string;
  name: string;
  /** Whether it was sent up from the view. */
  uploaded: boolean;
  /** Whether some of it is still on its way up. */
  arriving: boolean;
  /** Why it did not arrive, when it did not. */
  error: string | null;
};

/** What the sounds of a request are made with, of what the app keeps for the workspace. */
export type SoundSettings = Pick<
  AppSfxPicks,
  | "audio_provider"
  | "sfx_model"
  | "duration_seconds"
  | "prompt_influence"
  | "loop"
  | "takes"
>;

/** A request that was sent and whose run is not listed yet, which starting its agent's process takes a moment. */
export type Pending = {
  /** The key of the conversation it goes on in; null for a new one. */
  thread: string | null;
  text: string;
  references: Reference[];
  /** ISO 8601. */
  sent: string;
  /** The run it started, once the server has said. */
  runId: string | null;
};

type Chat = {
  selected: Selection;
  /** The sound to scroll the conversation to, by its name, until it has been. */
  reveal: string | null;
  /** Whether to put the cursor in the message box, until it is there. */
  writing: boolean;
  /** What is written and not yet sent, by the conversation's key. */
  drafts: Record<string, string>;
  /** The files attached to it, by the same key. */
  references: Record<string, Reference[]>;
  /**
   * What the sounds of a conversation's next message are made with, by the same key, when a sound was inserted into it.
   * It stands in for the workspace's until the message is sent or cleared.
   */
  inserted: Record<string, SoundSettings>;
  pending: Pending | null;
  /** The model picked for the next message of a conversation, by its key, until the message is sent. */
  agents: Record<string, SessionAgent>;
  /** Whether the next request makes a new flow for the workspace. */
  newFlow: boolean;
  /** The runs asked to stop that have not yet. */
  stopping: ReadonlySet<string>;
  /** Whether a message to a working agent is on its way. */
  telling: boolean;
  error: string | null;
};

const EMPTY: Chat = {
  selected: null,
  reveal: null,
  writing: false,
  drafts: {},
  references: {},
  inserted: {},
  pending: null,
  agents: {},
  newFlow: false,
  stopping: new Set(),
  telling: false,
  error: null,
};

const listeners = new Set<() => void>();
let state = EMPTY;
// Counts the workspaces shown, so what was sent in one changes nothing in the next.
let generation = 0;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function set(change: Partial<Chat>) {
  state = { ...state, ...change };
  for (const listener of listeners) {
    listener();
  }
}

export function useChat(): Chat {
  return useSyncExternalStore(subscribe, () => state);
}

/** Forget the chat, for a workspace shown next, whose conversations are others. */
export function forgetChat() {
  generation += 1;
  state = EMPTY;
  for (const listener of listeners) {
    listener();
  }
}

/** The conversation in view: the one picked, or else the one something last happened in. */
export function useShownThread(): Thread | null {
  const threads = useThreads();
  const { selected } = useChat();
  if (selected === null) {
    return threads.reduce<Thread | null>(
      (latest, thread) =>
        latest === null || Date.parse(thread.latest) > Date.parse(latest.latest)
          ? thread
          : latest,
      null,
    );
  }
  if (selected.kind === "new") {
    return null;
  }
  return (
    threads.find((thread) =>
      thread.turns.some((turn) => turn.id === selected.id),
    ) ?? null
  );
}

/** Bring a conversation into view, scrolled to the sound `reveal` when one is named. */
export function selectThread(key: string, reveal: string | null = null) {
  set({ selected: { kind: "run", id: key }, reveal, error: null });
}

export function revealed() {
  set({ reveal: null });
}

/** Bring a conversation not started yet into view, for the person to write its message. */
export function newChat() {
  set({
    selected: { kind: "new" },
    reveal: null,
    writing: true,
    error: null,
  });
}

/** Send the next message of a conversation to `agent`, in a new session when its last one ran on another provider. */
export function pickAgent(key: string, agent: SessionAgent) {
  set({ agents: { ...state.agents, [key]: agent } });
}

export function setDraft(key: string, text: string) {
  const inserted = { ...state.inserted };
  if (text.trim() === "") {
    delete inserted[key];
  }
  set({ drafts: { ...state.drafts, [key]: text }, inserted });
}

/** Add `text` to what is written under `key`, on lines of its own. */
export function insertIntoDraft(key: string, text: string) {
  const before = (state.drafts[key] ?? "").trimEnd();
  setDraft(key, before ? `${before}\n\n${text}` : text);
}

/**
 * Bring the message of a conversation into view with `text` added to it, for the person to go on from. Its sounds are
 * made with `settings`, and those of later messages with what the workspace has.
 */
export function writeMessage(
  thread: Thread | null,
  text: string,
  settings: SoundSettings,
) {
  if (thread) {
    selectThread(thread.key);
  }
  const key = thread?.key ?? NEW_CHAT;
  insertIntoDraft(key, text);
  set({
    inserted: { ...state.inserted, [key]: settings },
    newFlow: false,
    writing: true,
  });
}

/** The cursor is in the message box. */
export function wroteMessage() {
  set({ writing: false });
}

function referencesOf(key: string): Reference[] {
  return state.references[key] ?? [];
}

function setReferences(key: string, references: Reference[]) {
  set({ references: { ...state.references, [key]: references } });
}

/** Make every reference what `after` makes of it, whichever message it is with. */
function mapReferences(after: (reference: Reference) => Reference) {
  const references = Object.entries(state.references).map(([key, each]) => [
    key,
    each.map(after),
  ]);
  set({ references: Object.fromEntries(references) });
}

function changeReference(id: string, change: Partial<Reference>) {
  mapReferences((reference) =>
    reference.id === id ? { ...reference, ...change } : reference,
  );
}

// The workspace's audio is attached by where it is, so it goes on being what is attached once it is renamed.
onRenamed((from, to) => {
  const directory = listedDirectory();
  if (directory === null) {
    return;
  }
  mapReferences((reference) => {
    if (reference.id !== pathIn(directory, reference.name)) {
      return reference;
    }
    const name = movedPath(reference.name, from, to);
    return { ...reference, id: pathIn(directory, name), name };
  });
});

/** Take an audio file of the workspace, or the files in a folder of it, off every message, as once it is deleted. */
export function detachAudio(path: string) {
  const directory = listedDirectory();
  if (directory === null) {
    return;
  }
  const references = Object.entries(state.references).map(([key, each]) => [
    key,
    each.filter(
      ({ id, name }) => id !== pathIn(directory, name) || !within(name, path),
    ),
  ]);
  set({ references: Object.fromEntries(references) });
}

/**
 * Attach files to the message under `key`. They go up at once, one after another, so a long one is on its way while the
 * person writes.
 */
export async function attachFiles(key: string, files: File[]): Promise<void> {
  const sent = files.map((file) => ({ id: newUploadId(), file }));
  setReferences(key, [
    ...referencesOf(key),
    ...sent.map(({ id, file }) => ({
      id,
      name: file.name,
      uploaded: true,
      arriving: true,
      error: null,
    })),
  ]);
  for (const { id, file } of sent) {
    const attached = Object.values(state.references).some((references) =>
      references.some((reference) => reference.id === id),
    );
    if (!attached) {
      continue;
    }
    try {
      await sendFile(id, file);
      changeReference(id, { arriving: false });
    } catch (cause) {
      changeReference(id, { arriving: false, error: describe(cause) });
    }
  }
}

/** Attach the files of a drop. Call it in the drop's handler, as `readDrop` says. */
export async function attachDropped(
  key: string,
  transfer: DataTransfer,
): Promise<void> {
  const droppedIn = generation;
  const { folders, files } = await readDrop(transfer);
  if (droppedIn !== generation) {
    return;
  }
  if (folders.length > 0) {
    set({
      error: `${folders[0]} is a folder. Attach the files in it instead.`,
    });
  }
  // One in a folder is by its path from it.
  const loose = files.filter(({ path }) => !path.includes("/"));
  await attachFiles(
    key,
    loose.map(({ file }) => file),
  );
}

/** Attach files that are on the machine the app runs on, each once. */
export function attachEntries(key: string, entries: ReferenceEntry[]) {
  const attached = new Set(referencesOf(key).map((reference) => reference.id));
  setReferences(key, [
    ...referencesOf(key),
    ...entries
      .filter((entry) => !attached.has(entry.path))
      .map((entry) => ({
        id: entry.path,
        name: entry.name,
        uploaded: false,
        arriving: false,
        error: null,
      })),
  ]);
}

/** Attach a file the app offers, or take it off when it is attached. */
export function toggleEntry(key: string, entry: ReferenceEntry) {
  if (referencesOf(key).some((reference) => reference.id === entry.path)) {
    removeReference(key, entry.path);
  } else {
    attachEntries(key, [entry]);
  }
}

/** Ask the person for files to attach, in the machine's own dialog. Fails when the dialog cannot show. */
export async function attachChosen(key: string): Promise<void> {
  const askedIn = generation;
  const chosen = await chooseReferences();
  if (askedIn === generation) {
    attachEntries(key, chosen);
  }
}

export function removeReference(key: string, id: string) {
  setReferences(
    key,
    referencesOf(key).filter((reference) => reference.id !== id),
  );
}

export function setNewFlow(newFlow: boolean) {
  set({ newFlow });
}

export function dismissChatError() {
  set({ error: null });
}

/** Change what a request is sent with, which the app keeps for the workspace. */
export function updatePicks(change: Partial<AppSfxPicks>) {
  updateAppState((current) => ({
    ...current,
    sfx: { ...current.sfx, ...change },
  }));
}

/** Change what the sounds of the next message of a conversation are made with. */
export function updateSoundSettings(
  key: string,
  change: Partial<SoundSettings>,
) {
  const inserted = state.inserted[key];
  if (inserted) {
    set({ inserted: { ...state.inserted, [key]: { ...inserted, ...change } } });
  } else {
    updatePicks(change);
  }
}

/** The files as the tools take them. */
function sentOf(references: Reference[]): SentReference[] {
  return references.map(({ id, uploaded }) =>
    uploaded ? { upload: id, path: null } : { upload: null, path: id },
  );
}

/** The request as the tool takes it: the message, what was picked, and the agent it goes to. */
function requestOf(
  text: string,
  references: Reference[],
  thread: Thread | null,
  agent: Agent,
  picks: AppSfxPicks,
  sfx: SfxModels | null,
  newFlow: boolean,
): ProduceSfxArguments {
  return {
    prompt: text,
    audio_provider: picks.audio_provider,
    references: sentOf(references),
    // One picked that is no longer offered is left to the tool.
    sfx_model:
      picks.audio_provider === "chatgpt"
        ? null
        : (sfx?.models.find((model) => model === picks.sfx_model) ?? null),
    duration_seconds: picks.duration_seconds,
    prompt_influence:
      picks.audio_provider === "chatgpt" ? null : picks.prompt_influence,
    loop: picks.loop,
    takes: picks.takes,
    new_flow: picks.audio_provider === "elevenlabs" && newFlow,
    chat: thread?.key ?? null,
    agent_provider: agent.entry.agent_provider,
    model: agent.entry.id,
    reasoning_effort: agent.effort,
  };
}

/** Put a message that could not be sent back in the box, with its files and the settings inserted with it. */
function putBack(
  key: string,
  text: string,
  references: Reference[],
  settings: SoundSettings | undefined,
) {
  setDraft(key, text);
  setReferences(key, [...references, ...referencesOf(key)]);
  if (settings) {
    set({ inserted: { ...state.inserted, [key]: settings } });
  }
}

/**
 * Send what is written under `key`, with the files attached: to the agent at work in `thread` as a message, or else as
 * a request that starts an agent, in the thread or in a new one. The message shows at once, and is back in the box if
 * it cannot be sent.
 */
export async function sendMessage(
  key: string,
  thread: Thread | null,
  agent: Agent,
  picks: AppSfxPicks,
  sfx: SfxModels | null,
): Promise<void> {
  const text = (state.drafts[key] ?? "").trim();
  const references = referencesOf(key);
  const settings = state.inserted[key];
  const waiting = references.some((each) => each.arriving || each.error);
  if (!text || waiting || state.pending !== null || state.telling) {
    return;
  }
  const sentIn = generation;
  if (thread?.live) {
    set({ telling: true, error: null });
    setDraft(key, "");
    setReferences(key, []);
    try {
      await steerSfx(thread.live.id, text, sentOf(references));
      void readSfxActivityOn();
    } catch (cause) {
      if (sentIn === generation) {
        putBack(key, text, references, settings);
        set({ error: describe(cause) });
      }
    } finally {
      if (sentIn === generation) {
        set({ telling: false });
      }
    }
    return;
  }
  const pending: Pending = {
    thread: thread?.key ?? null,
    text,
    references,
    sent: new Date().toISOString(),
    runId: null,
  };
  // What a new conversation is written in gives way to its message box, and is back when it did not start.
  const writing = thread === null;
  set({ pending, writing, error: null });
  setDraft(key, "");
  setReferences(key, []);
  try {
    const runId = await produceSfx(
      requestOf(text, references, thread, agent, picks, sfx, state.newFlow),
    );
    if (sentIn !== generation) {
      return;
    }
    set({
      pending: { ...pending, runId },
      selected: { kind: "run", id: runId },
      newFlow: false,
    });
    // The run was kept before the server answered, so this read lists it, and the message gives way to it.
    await readSfxActivityOn();
    if (sentIn === generation) {
      // The thread's last session is now the one of the agent picked.
      const agents = { ...state.agents };
      delete agents[key];
      set({ pending: null, agents });
    }
  } catch (cause) {
    if (sentIn === generation) {
      putBack(key, text, references, settings);
      set({ pending: null, writing, error: describe(cause) });
    }
  }
}

/** Ask the agent of `runId` to stop, which shows until its run has ended. */
export async function stopRun(runId: string): Promise<void> {
  const askedIn = generation;
  set({ stopping: new Set([...state.stopping, runId]), error: null });
  try {
    await cancelSfx(runId);
    void readSfxActivityOn();
  } catch (cause) {
    if (askedIn === generation) {
      const stopping = new Set(state.stopping);
      stopping.delete(runId);
      set({ stopping, error: describe(cause) });
    }
  }
}

/** Give a conversation another name. An empty name leaves it the one it has. */
export async function renameThread(
  thread: Thread,
  typed: string,
): Promise<void> {
  const name = typed.trim();
  if (name === "" || name === thread.title) {
    return;
  }
  const askedIn = generation;
  showChatName(thread.key, name);
  try {
    await renameChat(name, thread.key);
  } catch (cause) {
    if (askedIn === generation) {
      set({ error: `The chat was not renamed. ${describe(cause)}` });
    }
  }
  void readSfxActivityOn();
}
