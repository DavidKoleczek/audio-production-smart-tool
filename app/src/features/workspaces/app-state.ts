import { useSyncExternalStore } from "react";

import { readAppState, saveAppState, type AppState } from "@/connection/api";
import { DEFAULT_APP_STATE } from "@/connection/api.gen";
import { AppError } from "@/connection/errors";
import { keep } from "@/connection/kept";
import { changes } from "@/features/files/changes";
import { pathAfter } from "@/features/files/operations";
import { onRenamed } from "@/features/files/renames";
import { holdOnly, renamePlayback } from "@/features/player/playback";
import { movedPath, within } from "@/lib/paths";

/** What is kept, with every file and folder it names at the path `after` gives it. */
function withPaths(state: AppState, after: (path: string) => string): AppState {
  const moved = (paths: string[]) => [...new Set(paths.map(after))];
  return {
    ...state,
    tabs: state.tabs.map((tab) => ({ ...tab, audio: moved(tab.audio) })),
    new_audio: moved(state.new_audio),
    closed_folders: moved(state.closed_folders),
    closed_reference_folders: moved(state.closed_reference_folders),
    making: state.making.map((each) => ({
      ...each,
      after: each.after === null ? null : after(each.after),
    })),
    drafts: state.drafts.map((each) => ({
      ...each,
      after: each.after === null ? null : after(each.after),
    })),
  };
}

const store = keep<AppState>({
  // What shows until it is read, and when it cannot be.
  initial: DEFAULT_APP_STATE,
  // The server names a file by the name it has there until a change on its way is made.
  read: async () => {
    const asked = changes.asking();
    const read = await readAppState();
    const waiting = changes.over(asked);
    return withPaths(read, (path) => pathAfter(path, waiting));
  },
  save: saveAppState,
  what: "what you picked here",
  // The audio read for a file is held for as long as a tab has the file, whoever changed the tabs.
  onChange: (state) =>
    holdOnly(new Set(state.tabs.flatMap((tab) => tab.audio))),
  // The next save names the revision this one was kept at.
  saved: (current, kept) =>
    current.revision === kept.revision
      ? current
      : { ...current, revision: kept.revision },
  // Kept from outside the view since it was read, as when an agent makes a sound for a tab.
  replaced: (cause) =>
    cause instanceof AppError && cause.reason === "state-changed",
});

// The audio a tab plays from goes by its new name first, or it would be let go of as no tab's.
onRenamed((from, to) => {
  renamePlayback((name) => movedPath(name, from, to));
  store.follow((state) =>
    withPaths(state, (path) => movedPath(path, from, to)),
  );
});

/** Take a file that is being deleted, or those in a folder that is, out of the tabs, as the server then does. */
export function dropFromTabs(path: string) {
  const left = (paths: string[]) => paths.filter((each) => !within(each, path));
  store.follow((state) => ({
    ...state,
    tabs: state.tabs.map((tab) => ({ ...tab, audio: left(tab.audio) })),
    new_audio: left(state.new_audio),
  }));
}

/** Read what is picked again, once the server has renamed or deleted files in it as asked from here. */
export const rereadAppState = () =>
  store.reread((current, read) => ({ ...current, revision: read.revision }));

/** Read what the person last picked for the audio in the app's workspace, before its tabs open. */
export const loadAppState = () => store.load();

/** Change what is picked at once, and save it for the app's workspace once the person stops changing it. */
export const updateAppState = store.update;

/** Save a change still waiting, and wait until the server has it. */
export const flushAppState = store.flush;

/** Forget what is picked, for a workspace shown next, which reads its own; a change still waiting is dropped. */
export const forgetAppState = store.forget;

/**
 * Read what is picked again when the server keeps another `revision` of it than the one here, as once a tab was opened
 * from outside the view. It takes effect once `ready` is done with it.
 */
export async function followAppState(
  revision: number,
  ready: (state: AppState) => Promise<void>,
): Promise<void> {
  if (revision !== store.snapshot().value.revision) {
    await store.load(ready);
  }
}

/** What is picked now, for a change that is made only when it differs. */
export function appStateNow(): AppState {
  return store.snapshot().value;
}

export function useAppState(): { state: AppState; error: string | null } {
  const { value, error } = useSyncExternalStore(
    store.subscribe,
    store.snapshot,
  );
  return { state: value, error };
}
