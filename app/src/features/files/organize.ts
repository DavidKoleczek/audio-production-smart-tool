import { useSyncExternalStore } from "react";

import {
  chooseAudio,
  copyAudio,
  createFolder,
  deleteAudio,
  deleteFolder,
  importAudio,
  moveAudio,
  moveFolder,
} from "@/connection/api";
import { AppError, describe } from "@/connection/errors";
import { detachAudio } from "@/features/chat/chat";
import { changes } from "@/features/files/changes";
import type { Dropped } from "@/features/files/drops";
import type { Change, Failure } from "@/features/files/operations";
import { newUploadId, sendFile } from "@/features/files/uploads";
import {
  dropFromTabs,
  flushAppState,
  rereadAppState,
} from "@/features/workspaces/app-state";
import {
  folderOf,
  freeName,
  joined,
  movedPath,
  splitName,
  within,
} from "@/lib/paths";

// The extensions a file is kept under, as `AUDIO_SUFFIXES` in the library. Any other comes in as a FLAC of its sound.
const AUDIO = /\.(wav|mp3|flac|ogg|oga|opus|m4a|aac|aiff?|wma)$/i;

// The files being brought in, each by the upload it goes up as.
const files = new Map<string, File>();
// The name each had where it came from, for what could not be brought in.
const names = new Map<string, string>();

async function bring(upload: string, folder: string): Promise<string> {
  const file = files.get(upload);
  if (!file) {
    throw new AppError("That file is no longer held. Import it again.");
  }
  try {
    await sendFile(upload, file);
    const { audio, refused } = await importAudio(upload, folder || null);
    if (audio.length === 0) {
      throw new AppError(
        refused[0]?.message ?? "It did not come in.",
        refused[0]?.reason ?? null,
      );
    }
    return audio[0];
  } finally {
    files.delete(upload);
  }
}

async function make(change: Change): Promise<string> {
  switch (change.kind) {
    case "folder":
      return createFolder(change.path);
    case "move":
      return (change.folder ? moveFolder : moveAudio)(change.from, change.to);
    case "copy":
      return copyAudio(change.from, change.to);
    case "add":
      return bring(change.source, folderOf(change.path));
    case "delete":
      if (!change.folder) {
        await deleteAudio(change.path);
      } else if ((await deleteFolder(change.path)).length > 0) {
        throw new AppError(
          "Its audio was deleted. The other files in it were left.",
        );
      }
      return change.path;
  }
}

changes.runWith(async (change) => {
  // The server renames the files of the tabs itself, in what was last saved.
  await flushAppState();
  try {
    return await make(change);
  } finally {
    await rereadAppState();
  }
});

/** Rename an audio file or a folder, or move it to another folder. It shows at once, and goes back if it is refused. */
export function move(from: string, to: string, folder: boolean) {
  changes.add({ kind: "move", from, to, folder });
}

/** Make a folder, which shows at once. */
export function makeFolder(path: string) {
  changes.add({ kind: "folder", path });
}

/**
 * Copy an audio file, or a folder with what is in it of `folders` and `audio`, which are every folder and audio file
 * there is. A copied folder is made here, folder by folder and file by file.
 */
export function copy(
  from: string,
  to: string,
  folder: boolean,
  folders: string[],
  audio: string[],
) {
  if (!folder) {
    changes.add({ kind: "copy", from, to });
    return;
  }
  makeFolder(to);
  // Sorted, so each folder is made before the ones in it.
  for (const each of folders.filter((each) => each !== from).sort()) {
    if (within(each, from)) {
      makeFolder(movedPath(each, from, to));
    }
  }
  for (const each of audio) {
    if (within(each, from)) {
      changes.add({ kind: "copy", from: each, to: movedPath(each, from, to) });
    }
  }
}

/**
 * Delete an audio file, or a folder with the audio in it. It goes at once, and comes back if it could not be deleted.
 */
export function remove(path: string, folder: boolean) {
  dropFromTabs(path);
  detachAudio(path);
  changes.add({ kind: "delete", path, folder });
}

/** The name a file comes in under. */
function comesInAs(name: string): string {
  return AUDIO.test(name) ? name : `${splitName(name)[0]}.flac`;
}

/**
 * Bring files and folders from outside into `folder`, each of which shows at once and is there for real once it has
 * gone up. A folder comes in with the folders in it, and of its files only the audio. `taken` says whether a path is in
 * use, whatever its case.
 */
export function bringIn(
  dropped: Dropped,
  folder: string,
  taken: (path: string) => boolean,
) {
  const used = new Set<string>();
  const free = (path: string, isFolder: boolean) => {
    const name = freeName(
      path,
      isFolder,
      (each) => taken(each) || used.has(each.toLowerCase()),
    );
    used.add(name.toLowerCase());
    return name;
  };
  // Where each folder dropped goes, which has a number when its name is taken.
  const tops = new Map<string, string>();
  const placed = (path: string) => {
    const top = path.split("/")[0];
    let to = tops.get(top);
    if (to === undefined) {
      to = free(joined(folder, top), true);
      tops.set(top, to);
    }
    return movedPath(path, top, to);
  };
  for (const each of dropped.folders) {
    makeFolder(placed(each));
  }
  for (const { path, file } of dropped.files) {
    const inside = path.includes("/");
    if (inside && !AUDIO.test(file.name)) {
      continue;
    }
    const upload = newUploadId();
    files.set(upload, file);
    names.set(upload, file.name);
    const into = inside ? placed(folderOf(path)) : folder;
    changes.add({
      kind: "add",
      path: free(joined(into, comesInAs(file.name)), false),
      source: upload,
    });
  }
}

/**
 * Ask the person for audio files, or with `folders` for a folder of them, in the machine's own dialog, and bring them
 * into `folder`, "" for the top. Returns the names of the files that came in. What could not is reported as a failure.
 */
export async function bringInChosen(
  folders: boolean,
  folder: string,
): Promise<string[]> {
  try {
    const { audio, refused } = await chooseAudio(folder || null, folders);
    for (const { name, message, reason } of refused) {
      report(`${name} was not imported.`, new AppError(message, reason));
    }
    return audio;
  } catch (cause) {
    report("Nothing was imported.", cause);
    return [];
  }
}

/** The name a file brought in had where it came from, by its upload. */
export function broughtName(upload: string): string | null {
  return names.get(upload) ?? null;
}

/**
 * Drop the changes not yet made, the files waiting to go up, and what could not be done, for a workspace shown next.
 * They name files and folders by their paths in the one shown before.
 */
export function forgetChanges() {
  changes.forget();
  files.clear();
  names.clear();
}

/** The changes that could not be made, until a later one is made or they are dismissed. */
export function useFailures(): Failure[] {
  return useSyncExternalStore(changes.subscribe, changes.failures);
}

export const dismissFailures = changes.dismiss;

/** Tell of something that could not be done outside these changes, with the ones that failed. */
export function report(what: string, cause: unknown) {
  changes.report(what, describe(cause));
}
