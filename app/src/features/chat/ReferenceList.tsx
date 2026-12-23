import { useEffect, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import {
  listReferenceFolder,
  type FileSort,
  type ReferenceEntry,
  type ReferenceFolderPage,
} from "@/connection/api";
import { describe } from "@/connection/errors";
import { EntryRow, ListFrame } from "@/features/chat/ReferenceRows";
import { INDENT } from "@/features/files/AudioRow";
import { ExpandAllButton, SortButton } from "@/features/files/FileControls";
import { folderTree, foldersOf, rowsOf } from "@/features/files/tree";
import { updateSettings, useSettings } from "@/features/settings/settings";
import { baseName, byName, folderOf, joined } from "@/lib/paths";
import { cn } from "@/lib/utils";

const NONE: ReadonlySet<string> = new Set();

type Listed = { path: string } & ReferenceFolderPage;

/** The files in a pinned folder, a page at a time; null until the first is here. */
function useFolder(
  path: string | null,
  sort: FileSort,
  onProblem: (problem: string) => void,
) {
  const [read, setRead] = useState<Listed | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);

  useEffect(() => {
    if (path === null) {
      return;
    }
    let current = true;
    listReferenceFolder(path, sort, null).then(
      (page) => current && setRead({ path, ...page }),
      (cause: unknown) => {
        if (current) {
          onProblem(describe(cause));
          setRead({ path, entries: [], after: null });
        }
      },
    );
    return () => {
      current = false;
    };
  }, [path, sort, onProblem]);

  // What was listed in the other order goes on showing until the page in this one is here.
  const listed = read?.path === path ? read : null;
  const after = listed?.after ?? null;

  const loadMore = async () => {
    if (listed === null || after === null) {
      return;
    }
    setLoadingMore(true);
    try {
      const page = await listReferenceFolder(listed.path, sort, after);
      setRead((before) =>
        before?.path === listed.path && before.after === after
          ? {
              ...before,
              ...page,
              entries: [...before.entries, ...page.entries],
            }
          : before,
      );
    } catch (cause) {
      onProblem(describe(cause));
    } finally {
      setLoadingMore(false);
    }
  };

  return { listed, more: after !== null, loadingMore, loadMore };
}

/**
 * A list of files to attach with a click other than the workspace's audio: what was given to an agent before, what is
 * pinned, or the files in a pinned folder, in its folders.
 */
export function ReferenceList({
  title,
  kind,
  folder,
  entries,
  empty,
  attached,
  pinned,
  onToggle,
  onPin,
  closed: kept,
  onClosed,
  query,
  onQuery,
  onProblem,
  notice,
}: {
  title: string;
  /** Which of the lists it is, as `reference_sorts` in the settings names them. */
  kind: "used" | "pinned" | "folders";
  /** The pinned folder it is of, by its path; null for the other lists. */
  folder: string | null;
  /** The files of the other lists, the latest first; null until they are read. */
  entries: ReferenceEntry[] | null;
  /** What to say of one that has none. */
  empty: string;
  /** The files attached to the message, and those pinned, by their paths. */
  attached: ReadonlySet<string>;
  pinned: ReadonlySet<string>;
  onToggle: (entry: ReferenceEntry) => void;
  onPin: (path: string) => void;
  /** The folders in it that are closed. */
  closed: ReadonlySet<string>;
  onClosed: (closed: ReadonlySet<string>) => void;
  query: string;
  onQuery: (query: string) => void;
  /** Stays the same from one render to the next. */
  onProblem: (problem: string) => void;
  notice: ReactNode;
}) {
  const { settings } = useSettings();
  const sort = settings.reference_sorts[kind];
  const { listed, more, loadingMore, loadMore } = useFolder(
    folder,
    sort,
    onProblem,
  );

  // Each file with where it is in its list: in a folder, its path from there. What is not in one comes from anywhere.
  const placed = listed?.entries.map((entry) => ({
    entry,
    at: joined(entry.folder, entry.name),
  }));
  const flat = entries?.map((entry) => ({ entry, at: entry.name }));
  if (sort === "name") {
    flat?.sort((a, b) => byName(baseName(a.at), baseName(b.at)));
  }
  const all = (folder === null ? flat : placed) ?? null;
  const needle = query.trim().toLowerCase();
  // In folders, a filter finds what is in a folder of that name too, as in the list of the audio.
  const shown = (all ?? []).filter(({ at }) =>
    at.toLowerCase().includes(needle),
  );

  const times = new Map(
    listed?.entries.map(({ folder: inside, name, modified }) => [
      joined(inside, name),
      Date.parse(modified),
    ]),
  );
  const tree =
    folder === null
      ? null
      : folderTree(
          shown.map(({ at }) => ({ path: at, folder: false })),
          sort === "latest" ? (at) => times.get(at) ?? 0 : undefined,
        );
  const folders = tree ? foldersOf(tree).map(({ path }) => path) : [];
  // A filter opens every folder, since what it found may be in a closed one.
  const closed = needle ? NONE : kept;
  const byPlace = new Map(shown.map(({ entry, at }) => [at, entry]));

  const toggleFolder = (path: string) => {
    const next = new Set(kept);
    if (!next.delete(path)) {
      next.add(path);
    }
    onClosed(next);
  };

  const line = (entry: ReferenceEntry, at: string, indent: number) => (
    <EntryRow
      key={entry.path}
      entry={entry}
      label={baseName(at)}
      folder={tree ? "" : folderOf(at)}
      indent={indent}
      attached={attached.has(entry.path)}
      pinned={pinned.has(entry.path)}
      onToggle={() => onToggle(entry)}
      onPin={() => onPin(entry.path)}
    />
  );

  let list: ReactNode;
  if (all === null) {
    list = (
      <p className="flex items-center justify-center gap-2 px-1 py-6 text-caption text-ink-muted">
        <LoadingMark />
        Looking in {title}...
      </p>
    );
  } else if (shown.length === 0) {
    list = (
      <p className="px-1 py-6 text-center text-caption text-ink-muted">
        {needle && all.length > 0
          ? `Nothing ${more ? "listed so far " : ""}in ${title} matches ${query.trim()}.`
          : folder === null
            ? empty
            : `${title} has no files${more ? " so far" : ""}.`}
      </p>
    );
  } else {
    list = (
      <ul aria-label={title} className="flex flex-col gap-px">
        {tree
          ? rowsOf(tree, closed).map((row) => {
              const entry = byPlace.get(row.path);
              if (entry && !row.folder) {
                return line(
                  entry,
                  row.path,
                  (folders.length > 0 ? 24 : 4) + row.depth * INDENT,
                );
              }
              return (
                <li key={`${row.path}/`}>
                  <button
                    type="button"
                    aria-expanded={row.open}
                    title={row.path}
                    disabled={needle !== ""}
                    onClick={() => toggleFolder(row.path)}
                    style={{ paddingLeft: 8 + row.depth * INDENT }}
                    className="flex h-6.5 w-full min-w-0 items-center gap-1 rounded-sm pr-2 text-left whitespace-nowrap -outline-offset-2 enabled:hover:bg-hover"
                  >
                    <Icon
                      name="chevron"
                      className={cn(
                        "text-ink-muted transition-transform",
                        !row.open && "-rotate-90",
                      )}
                    />
                    <Icon name="folder" className="mr-1 text-ink-muted" />
                    <span className="min-w-0 truncate">
                      {baseName(row.path)}
                    </span>
                  </button>
                </li>
              );
            })
          : shown.map(({ entry, at }) => line(entry, at, 4))}
      </ul>
    );
  }

  return (
    <ListFrame
      title={title}
      path={folder ?? undefined}
      query={query}
      onQuery={onQuery}
      controls={
        <>
          <SortButton
            sort={sort}
            onSort={(next) =>
              updateSettings((current) => ({
                ...current,
                reference_sorts: { ...current.reference_sorts, [kind]: next },
              }))
            }
          />
          {folder !== null && (
            <ExpandAllButton
              what="folders"
              anyOpen={folders.some((path) => !closed.has(path))}
              disabled={folders.length === 0 || needle !== ""}
              onToggle={(open) => onClosed(new Set(open ? [] : folders))}
            />
          )}
        </>
      }
      notice={notice}
    >
      <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
        {list}
        {more && (
          <div className="flex items-center justify-center gap-3 py-4">
            <span className="mono-annotation text-ink-muted">
              {all?.length ?? 0} files listed
            </span>
            <Button
              size="sm"
              variant="secondary"
              disabled={loadingMore}
              onClick={() => void loadMore()}
            >
              {loadingMore && <LoadingMark />}
              Load more
            </Button>
          </div>
        )}
      </div>
    </ListFrame>
  );
}
