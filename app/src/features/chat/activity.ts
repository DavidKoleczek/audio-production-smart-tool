import { useEffect, useSyncExternalStore } from "react";

import {
  readAudioActivity,
  type RunEvent,
  type RunRecord,
  type AudioCall,
  type AudioCredits,
  type SfxFlow,
} from "@/connection/api";
import { AppError, describe } from "@/connection/errors";
import { changes } from "@/features/files/changes";
import { pathAfter, type Change } from "@/features/files/operations";
import { splitName, within } from "@/lib/paths";
import { poll } from "@/lib/poll";

/** What the agents that make the workspace's sound effects did, as far as it has been read. */
export type Activity = {
  /** Whether it has been read for the workspace shown. */
  read: boolean;
  /** Every run, oldest first. */
  runs: RunRecord[];
  /** Each run's events so far, in order, by the run's id. */
  events: ReadonlyMap<string, RunEvent[]>;
  /** Every ElevenLabs call the runs made, oldest first. */
  calls: AudioCall[];
  /** The names chats were given, each by the id of the chat's first run. */
  chat_names: Record<string, string>;
  /** The flow new sounds are made on. */
  flow: SfxFlow | null;
  credits: AudioCredits | null;
  error: string | null;
};

const NOTHING: Activity = {
  read: false,
  runs: [],
  events: new Map(),
  calls: [],
  chat_names: {},
  flow: null,
  credits: null,
  error: null,
};

const listeners = new Set<() => void>();
let state = NOTHING;
// Where the last read ended, so the next brings only the events since.
let cursor: string | null = null;
// The calls as the server last gave them, and what `changes` knows that read by.
let calls: { read: AudioCall[]; asked: number } = { read: [], asked: 0 };
// What the last read had besides events, as text, so a read that changed nothing draws nothing again.
let seen = "";
// Counts the workspaces shown, so what was asked for in one never lands in the next.
let generation = 0;
// Reads go one at a time, since two from the same cursor would bring the same events twice.
let last: Promise<void> = Promise.resolve();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The calls with the changes to files the server had not made when they were read, so each shows where it is. */
function applied(calls: AudioCall[], waiting: Change[]): AudioCall[] {
  if (waiting.length === 0) {
    return calls;
  }
  const deleted = (path: string) =>
    waiting.some(
      (change) => change.kind === "delete" && within(path, change.path),
    );
  return calls.map((call) => {
    const takes = call.takes.map((take) => {
      const files = take.files
        .map((file) => pathAfter(file, waiting))
        .filter((file) => !deleted(file));
      const gone = take.files.length > 0 && files.length === 0;
      return { ...take, files, deleted: take.deleted || gone };
    });
    // A sound goes by its file's name once that is renamed.
    const at = call.takes
      .flatMap((take) => take.files)
      .find((file) => splitName(file)[0] === call.label);
    const label = at ? splitName(pathAfter(at, waiting))[0] : call.label;
    return { ...call, takes, label };
  });
}

function show(next: Activity) {
  state = next;
  for (const listener of listeners) {
    listener();
  }
}

// A change shows as it is made here, before the calls are read again.
changes.subscribe(() => {
  if (calls.read.length > 0) {
    const next = applied(calls.read, changes.over(calls.asked));
    if (JSON.stringify(next) !== JSON.stringify(state.calls)) {
      show({ ...state, calls: next });
    }
  }
});

async function refresh(): Promise<void> {
  const shownIn = generation;
  const after = cursor;
  const asked = changes.asking();
  try {
    const {
      events: read,
      cursor: next,
      ...rest
    } = await readAudioActivity(after);
    if (shownIn !== generation) {
      return;
    }
    cursor = next;
    calls = { read: rest.calls, asked };
    rest.calls = applied(rest.calls, changes.over(asked));
    changes.seen("activity", asked);
    const text = JSON.stringify(rest);
    if (
      read.length === 0 &&
      text === seen &&
      state.read &&
      state.error === null
    ) {
      return;
    }
    seen = text;
    let events = state.events;
    if (read.length > 0 || after === null) {
      const grown = new Map(after === null ? [] : state.events);
      for (const event of read) {
        grown.set(event.run_id, [...(grown.get(event.run_id) ?? []), event]);
      }
      events = grown;
    }
    show({ read: true, ...rest, events, error: null });
  } catch (cause) {
    if (shownIn !== generation) {
      return;
    }
    if (
      after !== null &&
      cause instanceof AppError &&
      cause.reason === "invalid-request"
    ) {
      // The cursor names runs no longer kept, as once the workspace's data was cleared, so the next read starts over.
      cursor = null;
      seen = "";
      return;
    }
    show({
      ...state,
      error: `Could not read what the agents did. ${describe(cause)}`,
    });
  }
}

/** Read what the agents did since the last read, after any read on its way, as once a run was started or stopped. */
export function readAudioActivityOn(): Promise<void> {
  last = last.then(refresh);
  return last;
}

/** Show a chat under a name it is being given, until the next read says what it goes by. */
export function showChatName(key: string, name: string) {
  // The next read shows whatever it has, so the name goes again when it was not kept.
  seen = "";
  show({ ...state, chat_names: { ...state.chat_names, [key]: name } });
}

/** Forget what was read, for a workspace shown next, which reads its own. */
export function forgetAudioActivity() {
  generation += 1;
  cursor = null;
  calls = { read: [], asked: 0 };
  seen = "";
  last = Promise.resolve();
  show(NOTHING);
}

/** Keep reading what the workspace's agents do. Call it in one place, since each call polls. */
export function usePolledActivity() {
  useEffect(() => poll(readAudioActivityOn), []);
}

/** What the workspace's agents did, as last read. */
export function useActivity(): Activity {
  return useSyncExternalStore(subscribe, () => state);
}
