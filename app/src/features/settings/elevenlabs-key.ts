import { useSyncExternalStore } from "react";

import {
  clearElevenLabsKey,
  enterElevenLabsKey,
  readElevenLabsKey,
  type ElevenLabsKeyStatus,
} from "@/connection/api";
import { describe } from "@/connection/errors";

type KeyState = {
  /** Null until read. */
  status: ElevenLabsKeyStatus | null;
  open: boolean;
  asking: boolean;
  error: string | null;
};

const listeners = new Set<() => void>();
const changeListeners = new Set<(status: ElevenLabsKeyStatus) => void>();
let state: KeyState = {
  status: null,
  open: false,
  asking: false,
  error: null,
};
let reading = false;

function notify() {
  for (const listener of listeners) {
    listener();
  }
}

function set(change: Partial<KeyState>) {
  state = { ...state, ...change };
  notify();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Run `listener` whenever the ElevenLabs API key status changes after a save or clear. */
export function onKeyChanged(
  listener: (status: ElevenLabsKeyStatus) => void,
): () => void {
  changeListeners.add(listener);
  return () => {
    changeListeners.delete(listener);
  };
}

/** Read the ElevenLabs API key status from the server. */
export async function refreshElevenLabsKey(): Promise<ElevenLabsKeyStatus | null> {
  if (reading) {
    return state.status;
  }
  reading = true;
  try {
    const status = await readElevenLabsKey();
    set({ status, error: null });
    return status;
  } catch (cause) {
    set({ error: describe(cause) });
    return null;
  } finally {
    reading = false;
  }
}

/** Open the ElevenLabs API key dialog from anywhere in the app. */
export function openKeyDialog() {
  set({ open: true, error: null });
  void refreshElevenLabsKey();
}

export function closeKeyDialog() {
  set({ open: false, error: null });
}

export function dismissKeyError() {
  set({ error: null });
}

/** Prompt for a new ElevenLabs API key in a local server dialog and update status. */
export async function promptElevenLabsKey(): Promise<void> {
  set({ asking: true, error: null });
  try {
    const status = await enterElevenLabsKey();
    set({ status, asking: false });
    for (const listener of changeListeners) {
      listener(status);
    }
  } catch (cause) {
    set({ asking: false, error: describe(cause) });
  }
}

/** Remove the saved ElevenLabs API key from the credential store. */
export async function removeElevenLabsKey(): Promise<void> {
  set({ error: null });
  try {
    const status = await clearElevenLabsKey();
    set({ status });
    for (const listener of changeListeners) {
      listener(status);
    }
  } catch (cause) {
    set({ error: describe(cause) });
  }
}

export function useElevenLabsKey(): KeyState {
  return useSyncExternalStore(subscribe, () => state);
}
