import { useEffect, useSyncExternalStore } from "react";

import { viewAudio, type AudioView } from "@/connection/api";
import { describe } from "@/connection/errors";
import { onRenamed, rekey } from "@/features/files/renames";
import { movedPath } from "@/lib/paths";

// Enough for each bar of a waveform to have a slice of its own until it is 1600px wide.
const BINS = 400;

type Waveform = {
  /** When the file was last written as it was asked for, so a file written since is asked for again. */
  modified: string;
  /** Null until it is read; a file written since keeps showing what it was until then. */
  view: AudioView | null;
  /** Why it could not be read. */
  error: string | null;
};

const UNREAD: Waveform = { modified: "", view: null, error: null };

const listeners = new Set<() => void>();
// By the file's name, and the track's, so a file shows at once in another tab, or back in this one.
const waveforms = new Map<string, Waveform>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function keyOf(name: string, track: string | null): string {
  return track === null ? name : `${name}\n${track}`;
}

function show(key: string, waveform: Waveform) {
  waveforms.set(key, waveform);
  for (const listener of listeners) {
    listener();
  }
}

/** Read the waveform of a file, or of one of its tracks, unless it was asked for already. */
export async function readWaveform(
  name: string,
  modified: string,
  track: string | null = null,
): Promise<void> {
  const key = keyOf(name, track);
  const known = waveforms.get(key);
  if (known?.modified === modified) {
    return;
  }
  const asked = { modified, view: known?.view ?? null, error: null };
  show(key, asked);
  const answered = (answer: Partial<Waveform>) => {
    // Under the name the file has by now. Not once it was written again, or another workspace is shown.
    const at = [...waveforms].find(([, waveform]) => waveform === asked)?.[0];
    if (at !== undefined) {
      show(at, { ...asked, ...answer });
    }
  };
  try {
    answered({ view: await viewAudio(name, BINS, track) });
  } catch (cause) {
    answered({ view: null, error: describe(cause) });
  }
}

// A renamed file is the one it was, so its waveform is not read again.
onRenamed((from, to) => {
  rekey(waveforms, (key) => {
    const [name, ...track] = key.split("\n");
    return [movedPath(name, from, to), ...track].join("\n");
  });
  for (const listener of listeners) {
    listener();
  }
});

/** Forget the waveforms read, for a workspace shown next, which reads its own. */
export function forgetWaveforms() {
  waveforms.clear();
}

/**
 * How long a file, or one of its tracks, is and the peaks its waveform is drawn from, read when it first shows and when
 * it is written.
 */
export function useWaveform(
  name: string,
  modified: string,
  track: string | null = null,
): Waveform {
  useEffect(
    () => void readWaveform(name, modified, track),
    [name, modified, track],
  );
  return useSyncExternalStore(
    subscribe,
    () => waveforms.get(keyOf(name, track)) ?? UNREAD,
  );
}
