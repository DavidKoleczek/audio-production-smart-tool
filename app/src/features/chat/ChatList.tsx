import { useEffect, useRef, useState } from "react";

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
import { loadOffered, modelLabel, useOffered } from "@/features/chat/agents";
import { renameThread, useShownThread } from "@/features/chat/chat";
import { currentWork, useThreads, type Thread } from "@/features/chat/thread";
import { AudioRow, type AudioActions } from "@/features/files/AudioRow";
import { ExpandAllButton, SortButton } from "@/features/files/FileControls";
import { updateSettings, useSettings } from "@/features/settings/settings";
import { NameField } from "@/features/tabs/NameField";
import { updateAppState, useAppState } from "@/features/workspaces/app-state";
import { byName } from "@/lib/paths";
import { ago, useNow } from "@/lib/time";
import { useTreeKeys } from "@/lib/tree-keys";
import { cn } from "@/lib/utils";

/** Whether a chat has `query` in its name, in what was asked in it, or in the name of a sound it made. */
function matches(thread: Thread, query: string): boolean {
  return [
    thread.title,
    ...thread.sounds,
    ...thread.turns.flatMap((turn) =>
      turn.blocks.flatMap((block) =>
        block.kind === "message" ? [block.text] : [],
      ),
    ),
  ].some((text) => text.toLowerCase().includes(query));
}

/** The sounds a chat made that are still there. */
function soundsOf(thread: Thread, listed: ReadonlySet<string>): string[] {
  return thread.sounds.filter((name) => listed.has(name));
}

/** Open chats over their sounds, or close them, by their keys. */
function setOpen(keys: string[], open: boolean) {
  updateAppState((before) => ({
    ...before,
    closed_chats: before.closed_chats
      .filter((key) => !keys.includes(key))
      .concat(open ? [] : keys),
  }));
}

/** What arranges the list of chats: the order, and every chat closed over its sounds or open. */
export function ChatControls({ listed }: { listed: ReadonlySet<string> }) {
  const threads = useThreads();
  const { settings } = useSettings();
  const { closed_chats: closed } = useAppState().state;
  const opening = threads
    .filter((thread) => soundsOf(thread, listed).length > 0)
    .map((thread) => thread.key);
  return (
    <>
      <SortButton
        sort={settings.chat_sort}
        onSort={(chat_sort) =>
          updateSettings((current) => ({ ...current, chat_sort }))
        }
      />
      <ExpandAllButton
        what="chats"
        anyOpen={opening.some((key) => !closed.includes(key))}
        disabled={opening.length === 0}
        onToggle={(open) => setOpen(opening, open)}
      />
    </>
  );
}

/** What a chat's agent does now, or how its last run ended when it failed, then the agent and when. */
function Standing({ thread }: { thread: Thread }) {
  const { models } = useOffered();
  const now = useNow();
  if (thread.live) {
    const current = currentWork(thread.live);
    return (
      <span className="flex min-w-0 items-center gap-1.5 text-accent-ink">
        <LoadingMark />
        <span className="truncate">
          {current ? `${current.doing} ${current.target}` : "Working"}
        </span>
      </span>
    );
  }
  const last = thread.turns.at(-1);
  const end = last?.blocks.findLast((block) => block.kind === "ended");
  const model = last?.request.model;
  return (
    <span className="flex min-w-0 gap-2">
      {end && end.status !== "done" && (
        <span
          className={cn(
            "shrink-0",
            end.status === "cancelled" ? "text-ink" : "text-danger",
          )}
        >
          {end.status === "cancelled"
            ? "Stopped"
            : end.status === "timed-out"
              ? "Timed out"
              : "Failed"}
        </span>
      )}
      <span className="shrink-0">{ago(thread.latest, now)}</span>
      {typeof model === "string" && (
        <span className="truncate">{modelLabel(models, model)}</span>
      )}
    </span>
  );
}

/**
 * The workspace's chats, by name or the one last written in first, each over the sounds it made. A click on a chat shows
 * it, and its sounds do as they do in the list of files. F2 types another name for a chat in place, as its menu does.
 */
export function ChatList({
  query,
  listed,
  marked,
  fresh,
  playing,
  onRename,
  actions,
}: {
  /** Leaves only the chats that have it, in lower case; empty for all. */
  query: string;
  /** The audio files there are, so a sound since deleted is left out. */
  listed: ReadonlySet<string>;
  /** The files of the tab in view. */
  marked: ReadonlySet<string>;
  /** The files made that the person has not looked at. A closed chat shows that it has one. */
  fresh: ReadonlySet<string>;
  /** The file currently playing, if any. */
  playing: string | null;
  /** A sound was given another name in its folder, without the extension. */
  onRename: (name: string, typed: string) => void;
  actions: AudioActions;
}) {
  const list = useRef<HTMLDivElement>(null);
  const threads = useThreads();
  const shown = useShownThread();
  const { settings } = useSettings();
  const { closed_chats: closed } = useAppState().state;
  // The chat whose name is being typed in place, by its key.
  const [naming, setNaming] = useState<string | null>(null);

  useEffect(() => {
    void loadOffered();
  }, []);

  // By when the person last wrote in each, so two agents at work do not keep trading places.
  const asked = (thread: Thread) =>
    Date.parse(thread.turns.at(-1)?.started ?? thread.latest);
  const chats = threads
    .filter((thread) => query === "" || matches(thread, query))
    .sort(
      (a, b) =>
        (settings.chat_sort === "name" ? byName(a.title, b.title) : 0) ||
        asked(b) - asked(a),
    )
    .map((thread) => ({
      thread,
      open: !closed.includes(thread.key),
      sounds: soundsOf(thread, listed).map((name) => ({
        id: `${thread.key}/${name}`,
        name,
      })),
    }));

  const act = (id: string) => {
    for (const { thread, sounds } of chats) {
      const sound = sounds.find((each) => each.id === id);
      if (sound) {
        actions.onPick(sound.name);
      } else if (thread.key === id) {
        actions.onShowChat(thread);
      }
    }
  };
  const keys = useTreeKeys(
    list,
    chats.flatMap(({ thread, open, sounds }) => [
      { id: thread.key, parent: null, open: sounds.length > 0 ? open : null },
      ...(open
        ? sounds.map(({ id }) => ({ id, parent: thread.key, open: null }))
        : []),
    ]),
    (key, open) => setOpen([key], open),
    act,
  );

  /** Take the field a chat's name was typed in away. After a key, the keys go on from the chat's line. */
  const named = (key: string, byKey: boolean) => {
    setNaming(null);
    if (byKey) {
      requestAnimationFrame(() =>
        list.current
          ?.querySelector<HTMLElement>(`[data-row="${CSS.escape(key)}"]`)
          ?.focus(),
      );
    }
  };

  return (
    <div
      ref={list}
      role="tree"
      aria-label="Chats"
      aria-multiselectable
      onFocus={keys.onFocus}
      onKeyDown={keys.onKeyDown}
      className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto px-1.5 py-2 select-none"
    >
      {chats.map(({ thread, open, sounds }) => {
        const inView = thread.key === shown?.key;
        const names = sounds.map(({ name }) => name);
        return (
          <div
            key={thread.key}
            role="none"
            className={cn("shrink-0 rounded-md", inView && "bg-field")}
          >
            <ContextMenu>
              <ContextMenuTrigger
                role="treeitem"
                aria-level={1}
                aria-expanded={sounds.length > 0 ? open : undefined}
                aria-current={inView || undefined}
                data-row={thread.key}
                tabIndex={keys.isStop(thread.key) ? 0 : -1}
                onClick={() => naming !== thread.key && act(thread.key)}
                onKeyDown={(event) => {
                  if (event.key === "F2") {
                    event.preventDefault();
                    setNaming(thread.key);
                  }
                }}
                className="flex items-start gap-1 rounded-md py-1 pr-2 pl-1.5 outline-none hover:bg-hover focus-visible:focus-ring"
              >
                {sounds.length > 0 ? (
                  <Button
                    size="sm"
                    icon
                    tabIndex={-1}
                    aria-label={open ? "Hide its sounds" : "Show its sounds"}
                    onClick={(event) => {
                      event.stopPropagation();
                      setOpen([thread.key], !open);
                    }}
                    className="size-5 text-ink-muted hover:text-ink"
                  >
                    <Icon
                      name="chevron"
                      className={cn(
                        "transition-transform",
                        !open && "-rotate-90",
                      )}
                    />
                  </Button>
                ) : (
                  <span className="w-5 shrink-0" />
                )}
                <div className="flex min-w-0 flex-1 flex-col">
                  <span className="flex min-w-0 items-center gap-1.5">
                    {naming === thread.key ? (
                      <NameField
                        name={thread.title}
                        onKeep={(typed, byKey) => {
                          named(thread.key, byKey);
                          void renameThread(thread, typed);
                        }}
                        onDrop={() => named(thread.key, true)}
                      />
                    ) : (
                      <span
                        title={thread.title}
                        className={cn("truncate", inView && "font-medium")}
                      >
                        {thread.title}
                      </span>
                    )}
                    {!open && names.some((name) => fresh.has(name)) && (
                      <NewDot />
                    )}
                  </span>
                  <span className="flex min-w-0 mono-annotation text-ink-muted">
                    <Standing thread={thread} />
                  </span>
                </div>
              </ContextMenuTrigger>
              <ContextMenuContent>
                <MenuItem
                  disabled={names.length === 0}
                  onClick={() => actions.onAddAll(names)}
                >
                  Add its sounds to tab
                </MenuItem>
                <MenuItem
                  disabled={names.length === 0}
                  onClick={() => actions.onOpenInNewTab(thread.title, names)}
                >
                  Open its sounds in new tab
                </MenuItem>
                <MenuSeparator />
                <MenuItem onClick={() => setNaming(thread.key)}>
                  Rename
                </MenuItem>
              </ContextMenuContent>
            </ContextMenu>
            {open &&
              sounds.map(({ id, name }) => (
                <AudioRow
                  key={id}
                  id={id}
                  name={name}
                  stop={keys.isStop(id)}
                  inTab={marked.has(name)}
                  isNew={fresh.has(name)}
                  playing={playing === name}
                  onPress={() => act(id)}
                  onRename={(typed) => onRename(name, typed)}
                  actions={actions}
                />
              ))}
          </div>
        );
      })}
      {chats.length === 0 && (
        <p className="px-1.5 py-1 text-ink-muted">
          {query
            ? "No matching chats."
            : "Ask for a sound in the chat, and it shows here with the sounds it made."}
        </p>
      )}
    </div>
  );
}
