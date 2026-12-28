import { useEffect, useSyncExternalStore } from "react";

import {
  chooseAppWorkspace,
  forgetAppWorkspace,
  onWorkspaceLost,
  openAppWorkspace,
  readAppWorkspaces,
  showWorkspace,
  type AppWorkspaces,
} from "@/connection/api";
import { describe } from "@/connection/errors";
import { forgetAudioActivity } from "@/features/chat/activity";
import { forgetChat } from "@/features/chat/chat";
import { forgetGenerating } from "@/features/chat/generating";
import { forgetThreads } from "@/features/chat/thread";
import { forgetAudio } from "@/features/files/listing";
import { forgetChanges } from "@/features/files/organize";
import { forgetPlayback } from "@/features/player/playback";
import { forgetWaveforms } from "@/features/player/waveforms";
import { flushAppState, forgetAppState } from "@/features/workspaces/app-state";

// How often the view asks for a workspace while it has none, so one opened from a session comes up.
const POLL_MS = 1000;

type State = {
  /** Null until read. */
  workspaces: AppWorkspaces | null;
  /** The workspace the view shows: the app's, null before one is picked or once its folder is gone. */
  shown: string | null;
  error: string | null;
  /** Whether a switch the person asked for is on its way. */
  switching: boolean;
};

const listeners = new Set<() => void>();
let state: State = {
  workspaces: null,
  shown: null,
  error: null,
  switching: false,
};
// Switches go one at a time, so the workspace shown is the one the server answered the last with.
let switching: Promise<unknown> = Promise.resolve();
let pending = 0;

/**
 * Forget what the stores hold, which is the last workspace's: they keep it by file name, and would show its audio
 * for this one's of the same name. A change still waiting to be saved is dropped, since it names the last one's files.
 */
function forgetWorkspace() {
  forgetChanges();
  forgetAppState();
  forgetPlayback();
  forgetWaveforms();
  forgetAudio();
  forgetAudioActivity();
  forgetThreads();
  forgetChat();
  forgetGenerating();
}

function set(next: Partial<Omit<State, "shown">>) {
  const workspaces = next.workspaces ?? state.workspaces;
  const shown = workspaces?.current ?? null;
  if (shown !== state.shown) {
    // Before the workspace renders, so nothing of the last one shows in it.
    forgetWorkspace();
    showWorkspace(shown);
  }
  state = { ...state, ...next, shown };
  for (const listener of listeners) {
    listener();
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Read the workspace the app shows, and those opened in it, again. */
export async function refreshWorkspaces(): Promise<void> {
  try {
    set({ workspaces: await readAppWorkspaces() });
  } catch (cause) {
    set({ error: `Could not read the workspaces: ${describe(cause)}` });
  }
}

// A call found the app on another workspace, as after a switch from another view or a session, or on one gone.
onWorkspaceLost(() => void refreshWorkspaces());

/** Switch the app as `ask` does, after any switch already on its way; resolves with whether it did. */
function switchTo(ask: () => Promise<AppWorkspaces>): Promise<boolean> {
  pending += 1;
  set({ switching: true, error: null });
  const asking = switching
    // What is waiting to be saved for the workspace shown is saved before the switch. Each call names the workspace as
    // it is sent, so what is saved goes to the one it was made in.
    .then(flushAppState)
    .then(ask)
    .then(
      (workspaces) => {
        pending -= 1;
        set({ workspaces, switching: pending > 0 });
        return true;
      },
      (cause: unknown) => {
        pending -= 1;
        set({ error: describe(cause), switching: pending > 0 });
        return false;
      },
    );
  switching = asking;
  return asking;
}

/** Switch the app to the workspace at `path`; resolves with whether it did. */
export function openWorkspace(path: string): Promise<boolean> {
  return switchTo(() => openAppWorkspace(path));
}

/**
 * Ask the person for a workspace in their folder dialog, and switch to it; resolves with whether it did. With `isNew`
 * the dialog is for a new one, whose folder they pick or make there.
 */
export async function chooseWorkspace(isNew = false): Promise<boolean> {
  set({ error: null });
  try {
    const path = await chooseAppWorkspace(isNew);
    return path !== null && (await openWorkspace(path));
  } catch (cause) {
    set({ error: describe(cause) });
    return false;
  }
}

/** Drop the workspace at `path` from those offered, leaving its folder as it is. */
export async function forgetRecent(path: string): Promise<void> {
  try {
    set({ workspaces: await forgetAppWorkspace(path), error: null });
  } catch (cause) {
    set({ error: describe(cause) });
  }
}

/** The workspace the view shows, and those to switch to. */
export function useWorkspaces(): State {
  return useSyncExternalStore(subscribe, () => state);
}

/** While `waiting`, read the workspaces again every second, so one opened from a session or another view comes up. */
export function useWorkspaceWait(waiting: boolean) {
  useEffect(() => {
    if (!waiting) {
      return;
    }
    const timer = setInterval(() => void refreshWorkspaces(), POLL_MS);
    return () => clearInterval(timer);
  }, [waiting]);
}

/** The last part of a path on the machine the app runs on, whichever way its slashes lean: a folder's name. */
export function folderName(path: string): string {
  const trimmed = path.replace(/[\\/]+$/, "");
  return trimmed.slice(
    Math.max(trimmed.lastIndexOf("/"), trimmed.lastIndexOf("\\")) + 1,
  );
}
