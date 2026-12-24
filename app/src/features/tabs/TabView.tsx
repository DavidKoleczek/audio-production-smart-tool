import { useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { Menu, MenuContent, MenuTrigger } from "@/components/ui/menu";
import { Notice } from "@/components/ui/notice";
import type { AppAudio } from "@/connection/api";
import { useActivity } from "@/features/chat/activity";
import { callThatMade } from "@/features/chat/calls";
import { useShownThread, type SoundSettings } from "@/features/chat/chat";
import {
  dismissGenerateError,
  generate,
  useGenerateError,
} from "@/features/chat/generating";
import { SoundPrompt } from "@/features/chat/SoundPrompt";
import {
  threadThatMade,
  useThreads,
  type Thread,
} from "@/features/chat/thread";
import { ImportItems } from "@/features/files/FileControls";
import { MakingPlayer, MissingPlayer, Player } from "@/features/player/Player";
import { RecordingRow } from "@/features/recording/RecordingRow";
import {
  dismissRecordingError,
  useRecordings,
} from "@/features/recording/recordings";
import {
  addAllAudio,
  addAudioAfter,
  markSeen,
  moveAudio,
  removeAudio,
  tabItems,
  tabPanelId,
  type RevealRequest,
  type Tab,
} from "@/features/tabs/tabs";
import { useAppState } from "@/features/workspaces/app-state";
import { useReorder } from "@/lib/reorder";

/**
 * What one tab shows: a player for each of its files, in the order they were added or dragged into, and one on its way
 * for each sound being made for it. A file being recorded shows the recording until it is stopped, and one that is no
 * longer in the workspace keeps its row, which says so.
 */
export function TabView({
  tab,
  listing,
  error,
  reveal,
  onReveal,
  onShowChat,
  onWriteInChat,
  onNewChat,
}: {
  tab: Tab;
  listing: AppAudio | null;
  /** Why the audio could not be listed. */
  error: string | null;
  /** Scroll a file's row into view (and optionally focus it), such as when picked from Your audio. */
  reveal?: RevealRequest | null;
  /** Ask for that, for a file just put in the tab. */
  onReveal: (name: string) => void;
  /** Show the chat that made a sound, at that sound. */
  onShowChat: (thread: Thread, sound: string) => void;
  /** Write a message in a chat, or in a new one. */
  onWriteInChat: (
    thread: Thread | null,
    message: string,
    settings: SoundSettings,
  ) => void;
  onNewChat: () => void;
}) {
  const { calls } = useActivity();
  const threads = useThreads();
  const shownThread = useShownThread();
  const { state, error: unsaved } = useAppState();
  const { recordings, error: unrecorded } = useRecordings();
  const unmade = useGenerateError();
  const items = tabItems(tab, state.making);
  const making = items
    .flatMap((item) => (typeof item === "string" ? [] : [item.id]))
    .join(" ");
  // The sounds being made that were brought into view, which each is once.
  const met = useRef<string[]>([]);
  const list = useRef<HTMLOListElement>(null);
  const reorder = useReorder(
    list,
    (name, index) => moveAudio(tab.id, name, index),
    "vertical",
  );
  const files = new Map(
    (listing?.audio ?? []).map((file) => [file.name, file]),
  );

  useEffect(() => {
    if (!reveal) {
      return;
    }
    const row = list.current?.querySelector<HTMLElement>(
      `[data-audio="${CSS.escape(reveal.name)}"]`,
    );
    if (!row) {
      return;
    }
    row.scrollIntoView({ block: "nearest", behavior: "smooth" });
    if (reveal.focus) {
      row.focus({ preventScroll: true });
    }
  }, [reveal]);

  useEffect(() => {
    const ids = making.split(" ").filter(Boolean);
    const latest = ids.findLast((id) => !met.current.includes(id));
    met.current = ids;
    if (latest) {
      const rows = list.current?.querySelectorAll(`[data-making="${latest}"]`);
      [...(rows ?? [])]
        .at(-1)
        ?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [making]);

  return (
    <div
      role="tabpanel"
      id={tabPanelId(tab)}
      aria-labelledby={`tab-${tab.id}`}
      className="flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto"
    >
      {error && <Notice className="m-3 mb-0 shrink-0">{error}</Notice>}
      {unsaved && <Notice className="m-3 mb-0 shrink-0">{unsaved}</Notice>}
      {unrecorded && (
        <Notice onDismiss={dismissRecordingError} className="m-3 mb-0 shrink-0">
          {unrecorded}
        </Notice>
      )}
      {unmade && (
        <Notice onDismiss={dismissGenerateError} className="m-3 mb-0 shrink-0">
          {unmade}
        </Notice>
      )}
      {/* A file is known to be gone only once the workspace is listed, so until then there is nothing to show. */}
      {listing &&
        (items.length === 0 ? (
          <div className="grid min-h-0 flex-1 place-items-center p-6">
            <EmptyState
              tile={<Icon name="waveform" size={24} />}
              tileClassName="bg-pastel-peach"
              title="Select or create audio"
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  <Button variant="secondary" onClick={onNewChat}>
                    <Icon name="add" />
                    New chat
                  </Button>
                  <Menu>
                    <MenuTrigger render={<Button variant="secondary" />}>
                      <Icon name="import" />
                      Import
                    </MenuTrigger>
                    <MenuContent>
                      <ImportItems
                        folder=""
                        onImported={(names) => addAllAudio(names, tab.id)}
                      />
                    </MenuContent>
                  </Menu>
                </div>
              }
              className="w-full max-w-90"
            />
          </div>
        ) : (
          <ol ref={list} className="@container flex flex-col gap-2 p-3">
            {items.flatMap((item) => {
              if (typeof item !== "string") {
                return Array.from({ length: item.takes }, (_, index) => (
                  <MakingPlayer
                    key={`${item.id}:${index}`}
                    making={item}
                    take={index + 1}
                  />
                ));
              }
              const name = item;
              const file = files.get(name);
              const remove = () => removeAudio(tab.id, name);
              const chat = threadThatMade(threads, name);
              const call = callThatMade(calls, name);
              const dragging = reorder.dragging === name;
              const onDragStart = (
                event: Parameters<typeof reorder.start>[1],
              ) => reorder.start(name, event);
              const recording = recordings.find(
                (each) =>
                  each.name === name && each.workspace === listing.workspace,
              );
              if (recording) {
                return (
                  <RecordingRow
                    key={name}
                    recording={recording}
                    dragging={dragging}
                    onDragStart={onDragStart}
                  />
                );
              }
              return file ? (
                <Player
                  key={name}
                  file={file}
                  isNew={state.new_audio.includes(name)}
                  madeIn={chat?.title ?? null}
                  onPress={() => markSeen([name])}
                  onShowChat={() => chat && onShowChat(chat, name)}
                  dragging={dragging}
                  onDragStart={onDragStart}
                  onSaved={(saved) => {
                    addAudioAfter(tab.id, name, saved);
                    onReveal(saved);
                  }}
                  onRemove={remove}
                  below={
                    call?.prompt && (
                      <SoundPrompt
                        name={name}
                        call={call}
                        // The chat that made it knows what was asked of it.
                        onInsert={(message, settings) =>
                          onWriteInChat(chat ?? shownThread, message, settings)
                        }
                        onGenerate={(edit) => generate(call, edit, tab.name)}
                      />
                    )
                  }
                />
              ) : (
                <MissingPlayer
                  key={name}
                  name={name}
                  dragging={dragging}
                  onDragStart={onDragStart}
                  onRemove={remove}
                />
              );
            })}
          </ol>
        ))}
    </div>
  );
}
