import { useSyncExternalStore } from "react";

import { saveTrack } from "@/connection/api";
import { refreshAudio } from "@/features/files/listing";
import { hearAll } from "@/features/player/playback";

const listeners = new Set<() => void>();
// The recordings whose programs show, by their names, so each is as it was left back in its tab.
const open = new Set<string>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Whether what each program played in a recording shows under it. */
export function useProgramsOpen(name: string): boolean {
  return useSyncExternalStore(subscribe, () => open.has(name));
}

/** Show or hide what each program played. Hidden, all of the recording is heard, since that is what then shows. */
export function togglePrograms(name: string) {
  if (open.delete(name)) {
    hearAll(name);
  } else {
    open.add(name);
  }
  for (const listener of listeners) {
    listener();
  }
}

/** Save what a program played as a file beside the recording, and return its name once the workspace lists it. */
export async function saveProgram(
  recording: string,
  program: string,
): Promise<string> {
  const { name } = await saveTrack(recording, program);
  await refreshAudio();
  return name;
}
