import type { ReactNode } from "react";

import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import type { ReferenceEntry } from "@/connection/api";
import { togglePreview, usePreview } from "@/features/chat/preview";
import { cn } from "@/lib/utils";

/** Where a list of files to attach shows: under its title, with a filter and what else organizes it. */
export function ListFrame({
  title,
  path,
  query,
  onQuery,
  controls,
  notice,
  children,
}: {
  title: string;
  /** Where the list is from on the machine, for a pinned folder. */
  path?: string;
  /** What is typed in the filter. */
  query: string;
  onQuery: (query: string) => void;
  /** The buttons after the filter. */
  controls: ReactNode;
  /** Shows between the title and the list. */
  notice: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="flex min-w-0 flex-1 flex-col">
      <header className="flex h-9 shrink-0 items-center gap-0.5 border-b border-line pr-1.5 pl-3">
        <span title={path} className="min-w-0 flex-1 truncate text-label">
          {title}
        </span>
        <label className="mr-1 flex h-6 w-40 min-w-0 items-center gap-1.5 rounded-sm border border-line-control bg-field pr-1 pl-2 text-ink-muted focus-within:border-ink focus-within:bg-panel">
          <Icon name="search" />
          <input
            type="search"
            value={query}
            placeholder="Filter"
            aria-label={`Filter ${title}`}
            onChange={(event) => onQuery(event.target.value)}
            onKeyDown={(event) => {
              // Clears what is typed first, and closes the window once there is none.
              if (event.key === "Escape" && query) {
                event.stopPropagation();
                onQuery("");
              }
            }}
            className="min-w-0 flex-1 bg-transparent text-label font-normal text-ink outline-none placeholder:text-ink-muted [&::-webkit-search-cancel-button]:hidden"
          />
        </label>
        {controls}
      </header>
      {notice}
      {children}
    </div>
  );
}

/** Plays an audio file the app offers to attach, or stops it. */
export function PreviewButton({
  path,
  label,
  tabIndex,
}: {
  path: string;
  label: string;
  tabIndex?: number;
}) {
  const preview = usePreview();
  const heard = preview.path === path;
  return (
    <button
      type="button"
      tabIndex={tabIndex}
      aria-label={heard ? `Stop ${label}` : `Play ${label}`}
      title={heard ? "Stop" : "Play"}
      onClick={() => void togglePreview(path)}
      className={cn(
        "grid size-6 shrink-0 place-items-center rounded-sm hover:text-ink",
        heard ? "text-accent-ink" : "text-ink-muted",
      )}
    >
      {heard && preview.loading ? (
        <LoadingMark />
      ) : (
        <Icon name={heard ? "stop-filled" : "play"} />
      )}
    </button>
  );
}

/** Pins a file, or unpins it. It shows once its line, a `group`, is pointed at, and while the file is pinned. */
export function PinButton({
  label,
  pinned,
  onPin,
  tabIndex,
}: {
  label: string;
  pinned: boolean;
  onPin: () => void;
  tabIndex?: number;
}) {
  return (
    <button
      type="button"
      tabIndex={tabIndex}
      aria-pressed={pinned}
      aria-label={pinned ? `Unpin ${label}` : `Pin ${label}`}
      title={pinned ? "Unpin" : "Pin, to find it in Pinned"}
      onClick={onPin}
      className={cn(
        "grid size-6 shrink-0 place-items-center rounded-sm group-hover:opacity-100 group-has-focus-visible:opacity-100 hover:text-ink",
        pinned ? "text-accent-ink" : "text-ink-muted opacity-0",
      )}
    >
      <Icon name={pinned ? "pinned" : "pin"} />
    </button>
  );
}

/** A file as a line to click, which attaches it or takes it off. An audio file is played from it first. */
export function EntryRow({
  entry,
  label,
  folder,
  indent,
  attached,
  pinned,
  onToggle,
  onPin,
}: {
  entry: ReferenceEntry;
  label: string;
  /** The folder it is in, in a list that is not by folder. */
  folder: string;
  indent: number;
  attached: boolean;
  pinned: boolean;
  onToggle: () => void;
  onPin: () => void;
}) {
  return (
    <li className="group relative">
      {attached && (
        <span className="absolute inset-y-1 left-0 w-0.5 rounded-sm bg-accent" />
      )}
      <button
        type="button"
        aria-pressed={attached}
        title={entry.path}
        onClick={onToggle}
        style={{ paddingLeft: indent + 28 }}
        className="flex h-6.5 w-full min-w-0 items-center gap-1.5 rounded-sm pr-8 text-left whitespace-nowrap -outline-offset-2 hover:bg-hover"
      >
        <span className={cn("min-w-0 truncate", attached && "font-medium")}>
          {label}
        </span>
        {folder && (
          // Gives way before the name does.
          <span className="min-w-0 shrink-9999 truncate text-caption text-ink-muted">
            {folder}
          </span>
        )}
        <span className="flex-1" />
        {attached && <Icon name="check" className="text-accent-ink" />}
      </button>
      <span style={{ left: indent }} className="absolute top-px">
        {entry.audio ? (
          <PreviewButton path={entry.path} label={label} />
        ) : (
          <span className="grid size-6 place-items-center text-ink-muted">
            <Icon name="file" />
          </span>
        )}
      </span>
      <span className="absolute top-px right-1">
        <PinButton label={label} pinned={pinned} onPin={onPin} />
      </span>
    </li>
  );
}
