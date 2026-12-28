import { useEffect, useSyncExternalStore } from "react";

import { listAudio, type AppAudio, type AudioSummary } from "@/connection/api";
import { describe } from "@/connection/errors";
import { readAudioActivityOn } from "@/features/chat/activity";
import { changes } from "@/features/files/changes";
import type { Change } from "@/features/files/operations";
import { rekey } from "@/features/files/renames";
import { readWaveform } from "@/features/player/waveforms";
import { meetRecordings } from "@/features/recording/recordings";
import { tabInView } from "@/features/tabs/tabs";
import { followAppState } from "@/features/workspaces/app-state";
import { movedPath, within } from "@/lib/paths";
import { poll } from "@/lib/poll";

// How long a tab opened from outside the view waits for its waveforms, so one of long files opens without them.
const WAVEFORMS_MS = 1000;
// How long a recording that was stopped waits for its own, as long as those of a quarter of an hour take.
const SAVED_MS = 300;

type Audio = {
  listing: AppAudio | null;
  /** The files that show while they are still going up, each with the upload it goes up as. */
  arriving: ReadonlyMap<string, string>;
  error: string | null;
};

const NOTHING_ARRIVING: ReadonlyMap<string, string> = new Map();

const listeners = new Set<() => void>();
let state: Audio = { listing: null, arriving: NOTHING_ARRIVING, error: null };
// The listing as the server gave it, and what `changes` knows that read by.
let read: { listing: AppAudio; asked: number } | null = null;
// Counts the workspaces shown, so a listing asked for in one never lands in the next.
let generation = 0;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/**
 * The listing with the changes the server has not made yet, so they show at once. A listing may already have a change it
 * is given, so applying one twice leaves it as once.
 */
function applied(
  listing: AppAudio,
  waiting: Change[],
): Pick<Audio, "arriving"> & { listing: AppAudio } {
  if (waiting.length === 0) {
    return { listing, arriving: NOTHING_ARRIVING };
  }
  let { audio, folders } = listing;
  const arriving = new Map<string, string>();
  for (const change of waiting) {
    switch (change.kind) {
      case "move": {
        const after = (path: string) => movedPath(path, change.from, change.to);
        audio = audio.map((file) => ({ ...file, name: after(file.name) }));
        folders = folders.map(after);
        rekey(arriving, after);
        break;
      }
      case "folder":
        folders = [...folders, change.path];
        break;
      case "copy": {
        const source = audio.find((file) => file.name === change.from);
        if (source && !audio.some((file) => file.name === change.to)) {
          audio = [...audio, { ...source, name: change.to }];
        }
        break;
      }
      case "add":
        if (!audio.some((file) => file.name === change.path)) {
          const file = { name: change.path, size_bytes: 0, tracks: [] };
          audio = [...audio, { ...file, modified: "" }];
          arriving.set(change.path, change.source);
        }
        break;
      case "delete":
        audio = audio.filter((file) => !within(file.name, change.path));
        folders = folders.filter((folder) => !within(folder, change.path));
        break;
    }
  }
  return {
    listing: { ...listing, audio, folders: [...new Set(folders)] },
    arriving,
  };
}

/** Show the listing last read, with the changes the server has not made. */
function show(error: string | null) {
  const shown = read && applied(read.listing, changes.over(read.asked));
  state = {
    listing: shown?.listing ?? null,
    arriving: shown?.arriving ?? NOTHING_ARRIVING,
    error,
  };
  for (const listener of listeners) {
    listener();
  }
}

// A change shows as it is added, and stops being applied once the server has made it.
changes.subscribe(() => show(state.error));
// Once every change is made, what the server has is what shows, so it is read without waiting for the next poll.
changes.onDrained(() => void refreshAudio());

/** Read the waveforms of files, for at most `most` milliseconds. Those not read by then come later. */
async function waveformsOf(files: AudioSummary[], most: number) {
  await Promise.race([
    Promise.all(
      files.map(({ name, modified }) => readWaveform(name, modified)),
    ),
    new Promise((resolve) => setTimeout(resolve, most)),
  ]);
}

/** Read a listing, for `take` to show. */
async function list(): Promise<{ listing: AppAudio; asked: number }> {
  const asked = changes.asking();
  return { listing: await listAudio(), asked };
}

/** List the audio again now, as once a file is saved. */
export async function refreshAudio(): Promise<void> {
  const shownIn = generation;
  // Not one for the workspace shown before, nor one answered after a later one.
  const stands = (next: { asked: number }) =>
    shownIn === generation && (read === null || next.asked >= read.asked);
  const take = (next: { listing: AppAudio; asked: number }) => {
    if (stands(next)) {
      read = next;
      changes.seen("listing", next.asked);
      show(null);
    }
  };
  try {
    let next = await list();
    if (!stands(next)) {
      return;
    }
    // The listing says how far what the app keeps has come, so a tab an agent opened shows within a poll. Its files,
    // their waveforms, and the calls that made them are read first, or each would show as missing, then as empty, then
    // with no prompt, before it shows as it is.
    await followAppState(next.listing.revision, async (picked) => {
      // A recording a hotkey started is known as one first, or it would show as a file. Its waveform is drawn as it
      // comes.
      const recorded = await meetRecordings(next.listing.workspace);
      const audio = tabInView(picked).audio.filter(
        (name) => !recorded.has(name),
      );
      const inTab = () =>
        applied(next.listing, changes.over(next.asked)).listing.audio.filter(
          ({ name }) => audio.includes(name),
        );
      if (inTab().length < audio.length) {
        next = await list();
      }
      if (state.listing !== null && shownIn === generation) {
        await Promise.all([
          waveformsOf(inTab(), WAVEFORMS_MS),
          readAudioActivityOn(),
        ]);
      }
      take(next);
    });
    if (read?.asked !== next.asked) {
      take(next);
    }
  } catch (cause) {
    if (shownIn === generation) {
      show(`Could not list the audio. ${describe(cause)}`);
    }
  }
}

/**
 * List the audio with the recordings just saved, and read their waveforms, for them to show as files. A file that is not
 * listed shows as missing, and one whose waveform is not read as empty.
 */
export async function showSaved(
  recordings: { workspace: string; name: string }[],
): Promise<void> {
  await refreshAudio();
  const { listing } = state;
  const saved = (listing?.audio ?? []).filter((file) =>
    recordings.some(
      ({ workspace, name }) =>
        workspace === listing?.workspace && name === file.name,
    ),
  );
  await waveformsOf(saved, SAVED_MS);
}

/** Forget the audio listed, for a workspace shown next, which lists its own. */
export function forgetAudio() {
  generation += 1;
  read = null;
  show(null);
}

/** The audio in the app's workspace, polled. Call it in one place, since each call polls. */
export function useAudio(): Audio {
  useEffect(() => poll(refreshAudio), []);
  return useSyncExternalStore(subscribe, () => state);
}

/** The audio last listed, for what shows it beside the one place that polls. */
export function useListedAudio(): AppAudio | null {
  return useSyncExternalStore(subscribe, () => state.listing);
}

/** The files last listed that are still on their way in from outside, each with the upload it goes up as. */
export function useArrivingAudio(): ReadonlyMap<string, string> {
  return useSyncExternalStore(subscribe, () => state.arriving);
}

/** Where the audio last listed is kept; null before any is listed. */
export function listedDirectory(): string | null {
  return state.listing?.directory ?? null;
}

/** A directory as the app shows it, by its last two folders, such as `my-project\.audio-production`. */
export function shortDirectory(path: string): string {
  const separator = path.includes("\\") ? "\\" : "/";
  return path.split(separator).filter(Boolean).slice(-2).join(separator);
}

/** What the file manager is called on the machine the app runs on, whose directory is `directory`. */
export function fileManager(directory: string): string {
  if (directory.includes("\\")) {
    return "File Explorer";
  }
  return navigator.userAgent.includes("Mac") ? "Finder" : "file manager";
}

/** What the trash is called on the machine the app runs on, whose directory is `directory`. */
export function trashName(directory: string): string {
  return directory.includes("\\") ? "Recycle Bin" : "trash";
}

/** The path of the file or folder named `name` on the machine the app runs on; that of the directory for "". */
export function pathIn(directory: string, name: string): string {
  const separator = directory.includes("\\") ? "\\" : "/";
  return name
    ? directory + separator + name.replaceAll("/", separator)
    : directory;
}
