import { useEffect, useRef, useState } from "react";
import { usePanelRef } from "react-resizable-panels";

import { ErrorBoundary } from "@/components/ErrorBoundary";
import type { AppLayout } from "@/connection/api";
import { requestDisplayMode } from "@/connection/app";
import { usePolledActivity } from "@/features/chat/activity";
import {
  newChat,
  selectThread,
  writeMessage,
  type SoundSettings,
} from "@/features/chat/chat";
import { ChatPane } from "@/features/chat/ChatPane";
import type { Thread } from "@/features/chat/thread";
import { AudioPane } from "@/features/files/AudioPane";
import { AudioSwitcher } from "@/features/files/AudioSwitcher";
import { DeleteDialog } from "@/features/files/DeleteDialog";
import { useAudio } from "@/features/files/listing";
import type { Entry } from "@/features/files/tree";
import {
  toggleSpacePlayback,
  usePlayingName,
} from "@/features/player/playback";
import {
  usePolledRecordings,
  useRecordingNames,
  useRecordings,
} from "@/features/recording/recordings";
import { updateSettings, useSettings } from "@/features/settings/settings";
import {
  activateTab,
  addAllAudio,
  addAudio,
  closeAllTabs,
  closeOtherTabs,
  closeTab,
  closeTabsAfter,
  markSeen,
  moveTab,
  newTab,
  openInNewTab,
  removeAllAudio,
  removeAudio,
  renameTab,
  showAudio,
  useTabs,
  type RevealRequest,
} from "@/features/tabs/tabs";
import { TabStrip } from "@/features/tabs/TabStrip";
import { TabView } from "@/features/tabs/TabView";
import { loadAppState, useAppState } from "@/features/workspaces/app-state";
import { useShortcuts } from "@/lib/shortcuts";
import { cn } from "@/lib/utils";
import { useBreakpoint } from "@/shell/breakpoint";
import type { NarrowPane, Pane } from "@/shell/pane-layout";
import { Panes } from "@/shell/Panes";
import { TopBar } from "@/shell/TopBar";

export type Display = { fullscreen: boolean; expandable: boolean };

/** The audio of the workspace the app shows, the tabs open on it, and the chat. */
export function Workspace({ display }: { display: Display }) {
  const [root, breakpoint, width] = useBreakpoint();
  const [narrowPane, setNarrowPane] = useState<NarrowPane>("audio");
  const [reveal, setReveal] = useState<RevealRequest | null>(null);
  const revealAudio = (name: string) =>
    setReveal((current) => ({
      name,
      focus: false,
      seq: (current?.seq ?? 0) + 1,
    }));
  // Whether Your audio is open where it is a popover.
  const [switching, setSwitching] = useState(false);
  // What the person is asked whether to delete.
  const [deleting, setDeleting] = useState<Entry[] | null>(null);
  const audio = useAudio();
  usePolledActivity();
  const playing = usePlayingName();
  const { tabs, active, current: tab } = useTabs();
  const { making } = useAppState().state;
  // Whether the workspace's picks are read, so its tabs and folders can show as they were left.
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let current = true;
    void loadAppState().then(() => {
      if (current) {
        setReady(true);
      }
    });
    return () => {
      current = false;
    };
  }, []);
  // Played from anywhere, as from the chat, a sound is no longer new.
  useEffect(() => {
    if (playing !== null) {
      markSeen([playing]);
    }
  }, [playing]);
  const listing = ready ? audio.listing : null;
  const { wanted } = useRecordings();
  const recording = useRecordingNames(audio.listing?.workspace);
  usePolledRecordings(tab.audio.some((name) => recording.has(name)));
  // One just started goes in the tab in view, and so does one looked for whose tab was closed.
  useEffect(() => {
    if (ready && wanted?.workspace === audio.listing?.workspace && wanted) {
      showAudio(wanted.name);
    }
  }, [ready, wanted, audio.listing?.workspace]);
  // The browser would open a file dropped where nothing takes it, in place of the app.
  useEffect(() => {
    const ignore = (event: DragEvent) => {
      if (!event.defaultPrevented && event.dataTransfer) {
        event.preventDefault();
        event.dataTransfer.dropEffect = "none";
      }
    };
    window.addEventListener("dragover", ignore);
    window.addEventListener("drop", ignore);
    return () => {
      window.removeEventListener("dragover", ignore);
      window.removeEventListener("drop", ignore);
    };
  }, []);
  const { settings } = useSettings();
  const panels = { files: usePanelRef(), chat: usePanelRef() };
  // A pane opened or closed from the top bar, which the next layout change saves like a drag.
  const toggled = useRef(false);

  const layoutKey = breakpoint === "wide" ? "wide" : "medium";
  const layout = settings[layoutKey];

  const saveLayout = (changed: AppLayout, user: boolean) => {
    if (!user && !toggled.current) {
      return;
    }
    toggled.current = false;
    updateSettings((current) => ({ ...current, [layoutKey]: changed }));
  };

  const togglePane = (pane: Pane) => {
    const panel = panels[pane].current;
    if (!panel) {
      return;
    }
    toggled.current = true;
    const size = layout[pane].size;
    if (!panel.isCollapsed()) {
      panel.collapse();
    } else if (size === null) {
      panel.expand();
    } else {
      // As wide as it was left, which only the settings know when the app started with it closed.
      panel.resize(size);
    }
  };

  const wide = breakpoint === "wide";

  const openChat = () => {
    setSwitching(false);
    setNarrowPane("chat");
    if (breakpoint !== "narrow" && !layout.chat.open) {
      togglePane("chat");
    }
  };

  const showChat = (thread: Thread, sound?: string) => {
    selectThread(thread.key, sound);
    openChat();
  };

  const writeInChat = (
    thread: Thread | null,
    message: string,
    settings: SoundSettings,
  ) => {
    openChat();
    writeMessage(thread, message, settings);
  };

  const startChat = () => {
    openChat();
    newChat();
  };

  useShortcuts({
    "[": () => breakpoint === "wide" && togglePane("files"),
    "]": () => breakpoint !== "narrow" && togglePane("chat"),
    " ": () => {
      if (listing) {
        toggleSpacePlayback(
          tab.audio.filter((name) => !recording.has(name)),
          new Map(listing.audio.map((file) => [file.name, file])),
        );
      }
    },
  });

  const files = (
    <AudioPane
      listing={listing}
      arriving={audio.arriving}
      inTab={tab.audio}
      playing={playing}
      recording={recording}
      actions={{
        onPick: (name) => {
          markSeen([name]);
          if (tab.audio.includes(name)) {
            removeAudio(tab.id, name);
            return;
          }
          addAudio(name);
          revealAudio(name);
          // Where one of the two shows at a time, the file is seen to go into the tab.
          setNarrowPane("audio");
        },
        onRemove: (name) => {
          markSeen([name]);
          removeAudio(tab.id, name);
        },
        onAddAll: (names) => {
          markSeen(names);
          addAllAudio(names);
          setNarrowPane("audio");
        },
        onOpenInNewTab: (title, names) => {
          markSeen(names);
          openInNewTab(title, names);
          setNarrowPane("audio");
        },
        onShowChat: showChat,
        onDelete: setDeleting,
      }}
      onNewChat={startChat}
    />
  );
  const work = (
    <div className="flex h-full min-h-0 min-w-0 flex-1 flex-col">
      {ready && (
        <TabStrip
          tabs={tabs}
          active={active}
          playing={playing}
          recording={recording}
          making={new Set(making.map((each) => each.tab))}
          onActivate={activateTab}
          onRename={renameTab}
          onRemoveAll={(id, names) => {
            if (id === active) {
              markSeen(names);
            }
            removeAllAudio(id, names);
          }}
          onClose={closeTab}
          onCloseOthers={closeOtherTabs}
          onCloseAfter={closeTabsAfter}
          onCloseAll={closeAllTabs}
          onMove={moveTab}
          onNew={newTab}
        />
      )}
      <TabView
        tab={tab}
        listing={listing}
        error={audio.error}
        reveal={reveal}
        onReveal={revealAudio}
        onShowChat={showChat}
        onWriteInChat={writeInChat}
        onNewChat={startChat}
      />
    </div>
  );
  const chat = <ChatPane onShowTabs={() => setNarrowPane("audio")} />;

  return (
    <div
      ref={root}
      className={cn(
        "flex flex-col overflow-hidden bg-canvas text-ink",
        display.fullscreen ? "h-dvh" : "h-140",
      )}
    >
      <TopBar
        breakpoint={breakpoint}
        files={
          <AudioSwitcher open={switching} onOpenChange={setSwitching}>
            {files}
          </AudioSwitcher>
        }
        panes={{ files: layout.files.open, chat: layout.chat.open }}
        onTogglePane={togglePane}
        narrowPane={narrowPane}
        onNarrowPane={setNarrowPane}
        onExpand={
          display.expandable
            ? () => void requestDisplayMode("fullscreen")
            : undefined
        }
      />
      <main className="flex min-h-0 flex-1">
        <ErrorBoundary what="This view" className="m-4 flex-1">
          {breakpoint === "narrow" ? (
            narrowPane === "audio" ? (
              work
            ) : (
              chat
            )
          ) : (
            <Panes
              key={breakpoint}
              layout={layout}
              width={width}
              files={wide ? files : undefined}
              tabs={work}
              chat={chat}
              panels={panels}
              onChanged={saveLayout}
            />
          )}
        </ErrorBoundary>
      </main>
      <DeleteDialog
        entries={deleting}
        directory={audio.listing?.directory ?? ""}
        onClose={() => setDeleting(null)}
      />
    </div>
  );
}
