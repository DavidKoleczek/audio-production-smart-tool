import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuTrigger,
  MenuItem,
  MenuSeparator,
} from "@/components/ui/menu";
import { NewDot } from "@/components/ui/new-dot";
import { Tooltip } from "@/components/ui/tooltip";
import { RecordButtons } from "@/features/recording/RecordButtons";
import { RecordingDot } from "@/features/recording/RecordingDot";
import { NameField } from "@/features/tabs/NameField";
import { tabPanelId, type Tab } from "@/features/tabs/tabs";
import { useReorder } from "@/lib/reorder";
import { cn } from "@/lib/utils";

function TabItem({
  tab,
  current,
  playing,
  recording,
  making,
  removable,
  others,
  after,
  dragging,
  renaming,
  onDragStart,
  onActivate,
  onRename,
  onRenamed,
  onRemoveAll,
  onClose,
  onCloseOthers,
  onCloseAfter,
  onCloseAll,
}: {
  tab: Tab;
  current: boolean;
  /** Whether a file in this tab is currently playing. */
  playing: boolean;
  /** Whether a file in this tab is being recorded. */
  recording: boolean;
  /** Whether a sound is being made for this tab. */
  making: boolean;
  /** Whether it has files that can be taken out of it. */
  removable: boolean;
  /** Whether there are other tabs, and whether any of them are after this one. */
  others: boolean;
  after: boolean;
  /** Whether it is being dragged along the strip. */
  dragging: boolean;
  /** Whether its name is being typed in place. */
  renaming: boolean;
  onDragStart: (event: PointerEvent) => void;
  onActivate: () => void;
  /** Start typing another name for it. */
  onRename: () => void;
  /** The name typed, or null to keep the one it has, and whether a key ended the typing. */
  onRenamed: (name: string | null, byKey: boolean) => void;
  /** Take its files out of it. */
  onRemoveAll: () => void;
  onClose: () => void;
  onCloseOthers: () => void;
  onCloseAfter: () => void;
  onCloseAll: () => void;
}) {
  const item = useRef<HTMLDivElement>(null);
  // The tab in view is brought into the strip, as when it opens past its end.
  useEffect(() => {
    if (current) {
      item.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }, [current]);
  return (
    <ContextMenu>
      <ContextMenuTrigger
        ref={item}
        role="presentation"
        // A drag in the field selects what is typed there.
        onPointerDown={renaming ? undefined : onDragStart}
        className={cn(
          "group relative flex h-full max-w-56 min-w-24 shrink-0 items-center border-r border-line select-none",
          current
            ? "-mb-px bg-canvas text-ink"
            : "text-ink-muted hover:bg-hover",
          dragging && "z-10 shadow-popover",
        )}
      >
        {current && (
          <span
            aria-hidden
            className="absolute inset-x-0 top-0 h-0.5 bg-accent"
          />
        )}
        {renaming ? (
          <span className="flex h-full min-w-0 flex-1 items-center pr-2 pl-3">
            <NameField
              name={tab.name}
              onKeep={onRenamed}
              onDrop={() => onRenamed(null, true)}
            />
          </span>
        ) : (
          <button
            type="button"
            role="tab"
            id={`tab-${tab.id}`}
            aria-selected={current}
            aria-controls={tabPanelId(tab)}
            tabIndex={current ? 0 : -1}
            title={playing ? `${tab.name} (playing)` : tab.name}
            // A press brings the tab into view, as in a browser, so one dragged is the one that shows.
            onPointerDown={(event) => event.button === 0 && onActivate()}
            onClick={onActivate}
            onDoubleClick={onRename}
            // The middle button closes a tab, as in a browser, rather than starting to scroll.
            onMouseDown={(event) =>
              event.button === 1 && event.preventDefault()
            }
            onAuxClick={(event) => event.button === 1 && onClose()}
            className="flex h-full min-w-0 flex-1 cursor-default items-center gap-1.5 pr-1 pl-3 outline-none focus-visible:focus-ring"
          >
            {recording && <RecordingDot />}
            {making && <LoadingMark />}
            {playing && <Icon name="speaker" className="text-accent-ink" />}
            <span className="min-w-0 truncate">{tab.name}</span>
            {tab.new && <NewDot />}
          </button>
        )}
        <button
          type="button"
          aria-label={`Close ${tab.name}`}
          title="Close"
          onClick={onClose}
          className={cn(
            "mr-1.5 grid size-5 shrink-0 place-items-center rounded-sm text-ink-muted hover:bg-hover hover:text-ink focus-visible:focus-ring focus-visible:outline-none",
            !current &&
              "opacity-0 group-focus-within:opacity-100 group-hover:opacity-100",
          )}
        >
          <Icon name="close" />
        </button>
      </ContextMenuTrigger>
      <ContextMenuContent>
        <MenuItem onClick={onRename}>Rename</MenuItem>
        <MenuItem disabled={!removable} onClick={onRemoveAll}>
          Remove all from tab
        </MenuItem>
        <MenuSeparator />
        <MenuItem onClick={onClose}>Close</MenuItem>
        <MenuItem disabled={!others} onClick={onCloseOthers}>
          Close other tabs
        </MenuItem>
        <MenuItem disabled={!after} onClick={onCloseAfter}>
          Close all to the right
        </MenuItem>
        <MenuItem onClick={onCloseAll}>Close all tabs</MenuItem>
      </ContextMenuContent>
    </ContextMenu>
  );
}

/**
 * The tabs open over the players, one for each set of audio files being worked on, in the order they opened or were
 * dragged into. A double click on a tab, or F2, types another name for it in place. A right click on a tab renames
 * it, takes all its files out of it, or closes it, the others, those after it, or every tab.
 */
export function TabStrip({
  tabs,
  active,
  playing,
  recording,
  making,
  onActivate,
  onRename,
  onRemoveAll,
  onClose,
  onCloseOthers,
  onCloseAfter,
  onCloseAll,
  onMove,
  onNew,
}: {
  tabs: Tab[];
  active: string;
  /** The file currently playing, if any. */
  playing: string | null;
  /** The files being recorded. */
  recording: ReadonlySet<string>;
  /** The tabs a sound is being made for, by their ids. */
  making: ReadonlySet<string>;
  onActivate: (id: string) => void;
  onRename: (id: string, name: string) => void;
  /** Take these files, which are all of a tab's but those being recorded, out of it. */
  onRemoveAll: (id: string, names: string[]) => void;
  onClose: (id: string) => void;
  onCloseOthers: (id: string) => void;
  onCloseAfter: (id: string) => void;
  onCloseAll: () => void;
  /** Put a tab at an index among the tabs. */
  onMove: (id: string, index: number) => void;
  onNew: () => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  const reorder = useReorder(list, onMove);
  // The tab whose name is being typed in place, by its id.
  const [renaming, setRenaming] = useState<string | null>(null);

  const focusOn = (id: string) =>
    requestAnimationFrame(() =>
      list.current
        ?.querySelector<HTMLElement>(`#tab-${CSS.escape(id)}`)
        ?.focus(),
    );

  // The arrows go to the tab beside, which comes into view, as in any list of tabs.
  const keys = (event: KeyboardEvent) => {
    if (event.key === "F2") {
      event.preventDefault();
      setRenaming(active);
      return;
    }
    const at = tabs.findIndex((tab) => tab.id === active);
    const by =
      event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    const next =
      event.key === "Home"
        ? tabs[0]
        : event.key === "End"
          ? tabs.at(-1)
          : by !== 0
            ? tabs[(at + by + tabs.length) % tabs.length]
            : undefined;
    if (!next) {
      return;
    }
    event.preventDefault();
    onActivate(next.id);
    focusOn(next.id);
  };

  return (
    <div className="@container/strip flex h-9 shrink-0 border-b border-line bg-panel">
      <div
        ref={list}
        role="tablist"
        aria-label="Tabs"
        onKeyDown={keys}
        className="flex min-w-0 scrollbar-none overflow-x-auto"
      >
        {tabs.map((tab, index) => (
          <TabItem
            key={tab.id}
            tab={tab}
            current={tab.id === active}
            playing={playing !== null && tab.audio.includes(playing)}
            recording={tab.audio.some((name) => recording.has(name))}
            making={making.has(tab.id)}
            removable={tab.audio.some((name) => !recording.has(name))}
            others={tabs.length > 1}
            after={index < tabs.length - 1}
            dragging={reorder.dragging === tab.id}
            renaming={renaming === tab.id}
            onDragStart={(event) => reorder.start(tab.id, event)}
            onActivate={() => onActivate(tab.id)}
            onRename={() => setRenaming(tab.id)}
            onRenamed={(name, byKey) => {
              setRenaming(null);
              if (name !== null) {
                onRename(tab.id, name);
              }
              // The keys go on from the tab, where they were before its name was typed.
              if (byKey) {
                focusOn(tab.id);
              }
            }}
            onRemoveAll={() =>
              onRemoveAll(
                tab.id,
                tab.audio.filter((name) => !recording.has(name)),
              )
            }
            onClose={() => !reorder.dragged() && onClose(tab.id)}
            onCloseOthers={() => onCloseOthers(tab.id)}
            onCloseAfter={() => onCloseAfter(tab.id)}
            onCloseAll={onCloseAll}
          />
        ))}
      </div>
      <Tooltip content="New tab">
        <Button
          size="sm"
          icon
          aria-label="New tab"
          onClick={onNew}
          className="mx-1.5 my-auto shrink-0"
        >
          <Icon name="add" />
        </Button>
      </Tooltip>
      <div onDoubleClick={onNew} className="min-w-4 flex-1" />
      <RecordButtons />
    </div>
  );
}
