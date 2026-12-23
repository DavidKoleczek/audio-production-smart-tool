import { useEffect } from "react";

import type { AppAudio, FileSort } from "@/connection/api";
import { useExplorer } from "@/features/files/explorer/useExplorer";
import { bringIn, copy, makeFolder, move } from "@/features/files/organize";
import { onRenamed } from "@/features/files/renames";
import type { Entry } from "@/features/files/tree";
import { topmost } from "@/lib/paths";

const NONE: ReadonlySet<string> = new Set();

/** The order a list of the workspace's audio is in, and the folders closed in it. Each list has its own. */
export type Arrangement = {
  sort: FileSort;
  onSort: (sort: FileSort) => void;
  closed: string[];
  /** Takes what gives the folders to close from those closed now. */
  onClosed: (change: (closed: string[]) => string[]) => void;
};

/**
 * The audio files and folders of the app's workspace as an `Explorer` shows them. What the person does in it to a file
 * or a folder is done.
 */
export function useAudioTree({
  listing,
  arriving,
  recording,
  query,
  arrangement,
  onPick,
  onDelete,
}: {
  listing: AppAudio | null;
  /** The files still on their way in from outside. */
  arriving: ReadonlyMap<string, string>;
  /** The files being recorded. */
  recording: ReadonlySet<string>;
  /** Leaves only the files with this in their path; empty for everything. */
  query: string;
  arrangement: Arrangement;
  onPick: (name: string) => void;
  /** Ask whether to delete these files and folders, none of them inside another. */
  onDelete: (entries: Entry[]) => void;
}) {
  const { sort, closed, onClosed } = arrangement;
  const needle = query.trim().toLowerCase();
  const files = new Map(
    (listing?.audio ?? []).map((file) => [file.name, file]),
  );
  const names = [...files.keys()];
  const folders = listing?.folders ?? [];
  const every: Entry[] = [
    ...folders.map((path) => ({ path, folder: true })),
    ...names.map((path) => ({ path, folder: false })),
  ];
  const entries = needle
    ? every.filter(
        (entry) => !entry.folder && entry.path.toLowerCase().includes(needle),
      )
    : every;
  const taken = new Set(every.map((entry) => entry.path.toLowerCase()));
  const isTaken = (path: string) => taken.has(path.toLowerCase());

  const explorer = useExplorer({
    entries,
    every,
    changed:
      sort === "latest"
        ? (path) => {
            // One still on its way in is the latest there is.
            const modified = files.get(path)?.modified;
            return modified ? Date.parse(modified) : Infinity;
          }
        : undefined,
    // While filtering, expand all folders so matches inside closed folders show.
    closed: needle ? NONE : new Set(closed),
    fixed: new Set([...recording, ...arriving.keys()]),
    onPick,
    onToggle: (folder, open) =>
      onClosed((before) =>
        before.filter((each) => each !== folder).concat(open ? [] : [folder]),
      ),
    onMove: move,
    onCopy: (from, to, folder) => copy(from, to, folder, folders, names),
    onNewFolder: makeFolder,
    onDelete: (picked) => {
      const tops = new Set(topmost(picked.map((entry) => entry.path)));
      onDelete(picked.filter((entry) => tops.has(entry.path)));
    },
    onFiles: (dropped, folder) => bringIn(dropped, folder, isTaken),
  });
  const { follow } = explorer;
  useEffect(() => onRenamed(follow), [follow]);

  return {
    listing,
    explorer,
    arrangement,
    /** Every file, by its name. */
    files,
    /** Whether there is nothing at all to show, whatever the filter. */
    empty: every.length === 0,
    filtering: needle !== "",
    /** Whether something has the path, whatever its case. */
    isTaken,
  };
}

export type AudioTree = ReturnType<typeof useAudioTree>;
