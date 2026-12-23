import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { MenuItem } from "@/components/ui/menu";
import { Notice } from "@/components/ui/notice";
import { Segmented } from "@/components/ui/segmented";
import { Tooltip } from "@/components/ui/tooltip";
import { relinkAudio, type AppAudio } from "@/connection/api";
import { ChatControls, ChatList } from "@/features/chat/ChatList";
import { threadThatMade, useThreads } from "@/features/chat/thread";
import { AudioMenu } from "@/features/files/AudioMenu";
import {
  AudioLine,
  TabItems,
  type AudioActions,
} from "@/features/files/AudioRow";
import { Explorer } from "@/features/files/Explorer";
import { Failures } from "@/features/files/Failures";
import { AudioControls, ImportMenu } from "@/features/files/FileControls";
import { refreshAudio, shortDirectory } from "@/features/files/listing";
import { move, report } from "@/features/files/organize";
import { useAudioTree } from "@/features/files/useAudioTree";
import { updateSettings, useSettings } from "@/features/settings/settings";
import { updateAppState, useAppState } from "@/features/workspaces/app-state";
import { baseName, folderOf, freeName, joined, splitName } from "@/lib/paths";

/**
 * The pane on the left: the audio files and folders of the app's workspace as a file manager shows them, over the
 * directory they are kept in, or the workspace's chats, each over the sounds it made.
 */
export function AudioPane({
  listing,
  arriving,
  inTab,
  playing,
  recording,
  actions,
  onNewChat,
}: {
  listing: AppAudio | null;
  /** The files still on their way in from outside. */
  arriving: ReadonlyMap<string, string>;
  /** The files of the tab in view, by their names. */
  inTab: string[];
  /** The file currently playing, if any. */
  playing: string | null;
  /** The files being recorded. */
  recording: ReadonlySet<string>;
  actions: AudioActions;
  onNewChat: () => void;
}) {
  const { state } = useAppState();
  const { settings } = useSettings();
  const threads = useThreads();
  const [filtering, setFiltering] = useState(false);
  const [query, setQuery] = useState("");
  const trimmed = query.trim().toLowerCase();

  const chats = settings.left_pane === "chats";
  const tree = useAudioTree({
    listing,
    arriving,
    recording,
    query,
    arrangement: {
      sort: settings.audio_sort,
      onSort: (audio_sort) =>
        updateSettings((current) => ({ ...current, audio_sort })),
      closed: state.closed_folders,
      onClosed: (change) =>
        updateAppState((before) => ({
          ...before,
          closed_folders: change(before.closed_folders),
        })),
    },
    onPick: actions.onPick,
    onDelete: actions.onDelete,
  });
  const { explorer, files, isTaken } = tree;
  const listed = new Set(files.keys());
  const filterable = chats ? threads.length > 0 : files.size > 0;
  const filterLabel = chats ? "Filter chats" : "Filter audio";
  const marked = new Set(inTab);
  const fresh = new Set(state.new_audio);

  /** Give a sound another name in its folder, as typed where the chats are listed. */
  const rename = (name: string, typed: string) => {
    const [stem, extension] = splitName(baseName(name));
    if (typed.trim() !== "" && typed.trim() !== stem) {
      const to = joined(folderOf(name), typed.trim() + extension);
      const others = (path: string) =>
        isTaken(path) && path.toLowerCase() !== name.toLowerCase();
      move(name, freeName(to, false, others), false);
    }
  };

  return (
    <nav
      aria-label="Your audio and chats"
      className="flex h-full min-w-0 flex-col bg-panel"
    >
      <header className="flex h-9 shrink-0 items-center gap-1 border-b border-line px-1.5">
        <Segmented
          label="List"
          size="sm"
          value={settings.left_pane}
          onChange={(left_pane) =>
            updateSettings((current) => ({ ...current, left_pane }))
          }
          options={[
            { value: "audio", label: "Your audio" },
            {
              value: "chats",
              label: "Chats",
              mark: threads.some((thread) => thread.live !== null) && (
                <LoadingMark />
              ),
            },
          ]}
        />
        <span className="flex-1" />
        {filterable && (
          <Tooltip content={filterLabel}>
            <Button
              size="sm"
              icon
              aria-label={filterLabel}
              aria-pressed={filtering}
              onClick={() => {
                if (filtering) {
                  setFiltering(false);
                  setQuery("");
                } else {
                  setFiltering(true);
                }
              }}
            >
              <Icon name="search" />
            </Button>
          </Tooltip>
        )}
      </header>
      <div
        role="toolbar"
        aria-label={chats ? "Chats" : "Files"}
        className="@container/files flex h-8 shrink-0 items-center gap-0.5 border-b border-line px-1.5"
      >
        <Tooltip content="Make a sound in a new chat">
          <Button
            variant="secondary"
            size="sm"
            aria-label="New chat"
            onClick={onNewChat}
          >
            <Icon name="add" />
            {/* The pane can be dragged narrower than the labels need. */}
            <span className="@max-[17rem]/files:hidden">New chat</span>
          </Button>
        </Tooltip>
        {!chats && <ImportMenu tree={tree} />}
        <span className="flex-1" />
        {chats ? (
          <ChatControls listed={listed} />
        ) : (
          <AudioControls tree={tree} />
        )}
      </div>
      {filtering && filterable && (
        <div className="flex shrink-0 items-center gap-1 border-b border-line px-2 py-1.5">
          <Input
            autoFocus
            value={query}
            aria-label={filterLabel}
            placeholder={`${filterLabel}...`}
            spellCheck={false}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.preventDefault();
                setQuery("");
                setFiltering(false);
              }
            }}
            className="h-6 text-label"
          />
          {query && (
            <Button
              size="sm"
              icon
              aria-label="Clear filter"
              onClick={() => setQuery("")}
              className="text-ink-muted hover:text-ink"
            >
              <Icon name="close" />
            </Button>
          )}
        </div>
      )}
      {chats ? (
        <ChatList
          query={trimmed}
          listed={listed}
          onRename={rename}
          marked={marked}
          fresh={fresh}
          playing={playing}
          actions={actions}
        />
      ) : (
        <Explorer
          explorer={explorer}
          label="Your audio"
          marked={marked}
          fresh={fresh}
          line={(name, naming) => {
            const chat = threadThatMade(threads, name);
            return (
              <AudioLine
                name={name}
                picked={marked.has(name)}
                isNew={fresh.has(name)}
                playing={playing === name}
                recording={recording.has(name)}
                arriving={arriving.has(name)}
                naming={naming}
              >
                {chat && (
                  <Button
                    size="sm"
                    icon
                    tabIndex={-1}
                    title={`Open the chat that made it: ${chat.title}`}
                    aria-label={`Open the chat that made ${baseName(name)}`}
                    onClick={(event) => {
                      event.stopPropagation();
                      actions.onShowChat(chat, name);
                    }}
                    className="size-5 text-ink-faint group-hover:text-ink-muted hover:text-accent-ink"
                  >
                    <Icon name="chat" />
                  </Button>
                )}
              </AudioLine>
            );
          }}
          menu={(entry) => (
            <AudioMenu
              tree={tree}
              entry={entry}
              one={(name) => {
                const chat = threadThatMade(threads, name);
                return (
                  <>
                    <TabItems
                      name={name}
                      inTab={marked.has(name)}
                      actions={actions}
                    />
                    {chat && (
                      <MenuItem onClick={() => actions.onShowChat(chat, name)}>
                        <Icon name="chat" />
                        Open the chat that made it
                      </MenuItem>
                    )}
                  </>
                );
              }}
              several={(names, folder) => (
                <>
                  <MenuItem
                    disabled={names.length === 0}
                    onClick={() => actions.onAddAll(names)}
                  >
                    <Icon name="add" />
                    Add all to tab
                  </MenuItem>
                  <MenuItem
                    disabled={names.length === 0}
                    onClick={() => actions.onOpenInNewTab(folder, names)}
                  >
                    <Icon name="link-out" />
                    Open in new tab
                  </MenuItem>
                </>
              )}
            />
          )}
          onOpenApart={(name) =>
            actions.onOpenInNewTab(splitName(baseName(name))[0], [name])
          }
        >
          {listing && tree.empty && (
            <p className="px-1.5 py-1 text-ink-muted">
              Record, or drop audio files here, to list them.
            </p>
          )}
          {tree.filtering && explorer.rows.length === 0 && (
            <p className="px-1.5 py-1 text-ink-muted">No matching audio.</p>
          )}
        </Explorer>
      )}
      <Failures />
      {listing?.likely
        // Not one the person has moved or deleted since.
        .filter((move) => files.has(move.new_name))
        .map(({ name, new_name: likely }) => (
          <Notice
            key={name}
            tone="neutral"
            icon="warning"
            className="m-2 shrink-0"
          >
            <p>
              <b className="font-medium">{name} is gone.</b> {likely} may be it,
              changed outside the app.
            </p>
            <Button
              size="sm"
              variant="secondary"
              className="mt-1.5"
              onClick={() =>
                void relinkAudio(name)
                  .catch((cause: unknown) =>
                    report(`${baseName(name)} was not linked.`, cause),
                  )
                  .then(refreshAudio)
              }
            >
              Link it to its chat
            </Button>
          </Notice>
        ))}
      {listing && !chats && (
        <footer
          title={listing.directory}
          className="shrink-0 truncate border-t border-line px-3 py-2 mono-annotation text-ink-muted"
        >
          {shortDirectory(listing.directory)}
        </footer>
      )}
    </nav>
  );
}
