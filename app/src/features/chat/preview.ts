import { useSyncExternalStore } from "react";

import { readReferenceAudio } from "@/connection/api";
import { describe } from "@/connection/errors";
import { pausePlayback } from "@/features/player/playback";

/** The file being heard before it is attached, by its path; null for none. One is heard at a time. */
type Preview = {
  path: string | null;
  /** Whether its audio is being read, to play once it is here. */
  loading: boolean;
  playing: boolean;
  /** Why it could not be played. */
  error: string | null;
};

const SILENT: Preview = {
  path: null,
  loading: false,
  playing: false,
  error: null,
};

const listeners = new Set<() => void>();
let state = SILENT;
// What plays the file at `state.path`, once its audio is here.
let element: HTMLAudioElement | null = null;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function show(next: Preview) {
  state = next;
  for (const listener of listeners) {
    listener();
  }
}

/** Stop what is heard, and let go of its audio. */
export function stopPreview() {
  if (element) {
    element.pause();
    URL.revokeObjectURL(element.src);
    element = null;
  }
  show(SILENT);
}

/** Play a file the app offers to attach from its start, in place of whatever plays, or stop it while it plays. */
export async function togglePreview(path: string): Promise<void> {
  const heard = state.path === path && (state.loading || state.playing);
  stopPreview();
  if (heard) {
    return;
  }
  pausePlayback();
  const asked = { path, loading: true, playing: false, error: null };
  show(asked);
  try {
    const audio = await readReferenceAudio(path);
    // Stopped, or another file asked for, since.
    if (state !== asked) {
      return;
    }
    const player = new Audio(URL.createObjectURL(audio));
    element = player;
    // Also what the browser pauses, as with a key for media.
    player.addEventListener("pause", () => {
      if (element === player) {
        stopPreview();
      }
    });
    show({ path, loading: false, playing: true, error: null });
    await player.play();
  } catch (cause) {
    // One stopped as it started to play fails too.
    if (state === asked || (state.path === path && state.playing)) {
      stopPreview();
      show({ ...SILENT, error: describe(cause) });
    }
  }
}

export function usePreview(): Preview {
  return useSyncExternalStore(subscribe, () => state);
}
