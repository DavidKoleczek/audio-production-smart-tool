import { useSyncExternalStore } from "react";

import { listRecordingDevices, type RecordingDevices } from "@/connection/api";
import { describe } from "@/connection/errors";

type State = {
  /** Null until read. */
  connected: RecordingDevices | null;
  error: string | null;
};

const listeners = new Set<() => void>();
let state: State = { connected: null, error: null };
let pending: Promise<void> | null = null;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Read which microphones are connected, as when a menu that names them opens. */
export function refreshDevices(): Promise<void> {
  if (pending !== null) {
    return pending;
  }
  pending = (async () => {
    try {
      state = { connected: await listRecordingDevices(), error: null };
    } catch (cause) {
      state = { connected: null, error: describe(cause) };
    } finally {
      pending = null;
    }
    for (const listener of listeners) {
      listener();
    }
  })();
  return pending;
}

/** The microphones connected as they were last read. */
export function useDevices(): State {
  return useSyncExternalStore(subscribe, () => state);
}

/** The name of the system's default microphone, when it is known and there is one. */
export function defaultName(connected: RecordingDevices | null): string | null {
  return (
    connected?.devices.find(({ id }) => id === connected.default)?.name ?? null
  );
}
