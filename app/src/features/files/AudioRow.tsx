import { useState, type ReactNode } from "react";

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
import type { Thread } from "@/features/chat/thread";
import { FileNameField } from "@/features/files/explorer/FileNameField";
import type { Entry } from "@/features/files/tree";
import { RecordingDot } from "@/features/recording/RecordingDot";
import { baseName, folderOf, splitName } from "@/lib/paths";
import { cn } from "@/lib/utils";

export const INDENT = 16;

/** What can be done with audio files from a list of them, by their names. */
export type AudioActions = {
  /** Toggle a file in or out of the tab in view. */
  onPick: (name: string) => void;
  /** Remove a file from the tab in view. */
  onRemove: (name: string) => void;
  /** Add multiple files to the tab in view. */
  onAddAll: (names: string[]) => void;
  /** Open one or more files in a new tab. */
  onOpenInNewTab: (title: string, names: string[]) => void;
  /** Show a chat, at the sound named when it is opened from one. */
  onShowChat: (thread: Thread, sound?: string) => void;
  /** Ask whether to delete these files and folders, none of them inside another. */
  onDelete: (entries: Entry[]) => void;
};

/**
 * What a line says of an audio file: its name, how it stands, and whether it is picked, as one in the tab in view is.
 * What else there is to do with it, as children, shows at the end.
 */
export function AudioLine({
  name,
  picked,
  pickable = true,
  isNew,
  playing,
  recording = false,
  arriving = false,
  showFolder = false,
  start,
  naming,
  children,
}: {
  name: string;
  picked: boolean;
  /** Whether a click picks it now. */
  pickable?: boolean;
  isNew: boolean;
  playing: boolean;
  /** Whether it is being recorded. */
  recording?: boolean;
  /** Whether it is still on its way in from outside. */
  arriving?: boolean;
  /** Whether its folder shows after its name, in a list that is not by folder. */
  showFolder?: boolean;
  /** What comes before the name, in place of the icon of an audio file. */
  start?: ReactNode;
  /** The field its name is being typed in, in place of the name. */
  naming?: ReactNode;
  children?: ReactNode;
}) {
  const folder = folderOf(name);
  return (
    <>
      {picked && (
        <span className="absolute inset-y-1 left-0 w-0.5 rounded-sm bg-accent" />
      )}
      {/* As wide as the chevron of what it is under, so the icons line up. */}
      <span className="w-4 shrink-0" />
      <span
        data-handle
        className={cn("flex min-w-0 items-center", naming && "flex-1")}
      >
        {start ?? (
          <Icon
            name="waveform"
            className={cn(
              "mr-2",
              playing ? "text-accent-ink" : "text-ink-muted",
            )}
          />
        )}
        {naming ?? (
          <span
            title={name}
            className={cn("min-w-0 truncate", picked && "font-medium")}
          >
            {baseName(name)}
          </span>
        )}
      </span>
      {recording && (
        <span className="ml-1 flex shrink-0">
          <RecordingDot />
        </span>
      )}
      {arriving && (
        <span className="ml-1 flex shrink-0">
          <LoadingMark />
        </span>
      )}
      {isNew && (
        <span className="ml-1 flex shrink-0">
          <NewDot />
        </span>
      )}
      {!naming && (
        <>
          {showFolder && folder && (
            // Gives way before the name does.
            <span className="ml-1 min-w-0 shrink-9999 truncate text-caption text-ink-muted">
              {folder}
            </span>
          )}
          <span className="flex-1" />
          {children}
          {picked ? (
            <>
              <Icon
                name="check"
                className="shrink-0 text-accent-ink group-hover:hidden"
              />
              <Icon
                name="close"
                className="hidden shrink-0 text-ink-muted group-hover:block"
              />
            </>
          ) : (
            <Icon
              name="add"
              className={cn(
                "shrink-0 text-ink-muted opacity-0",
                pickable && "group-hover:opacity-100",
              )}
            />
          )}
        </>
      )}
    </>
  );
}

/** The ways an audio file goes into the tabs, for a menu about the file. */
export function TabItems({
  name,
  inTab,
  actions,
}: {
  name: string;
  inTab: boolean;
  actions: AudioActions;
}) {
  return (
    <>
      <MenuItem
        onClick={() => (inTab ? actions.onRemove : actions.onPick)(name)}
      >
        <Icon name={inTab ? "close" : "add"} />
        {inTab ? "Remove from tab" : "Add to tab"}
      </MenuItem>
      <MenuItem
        onClick={() =>
          actions.onOpenInNewTab(splitName(baseName(name))[0], [name])
        }
      >
        <Icon name="link-out" />
        Open in new tab
      </MenuItem>
    </>
  );
}

/**
 * A sound as a line under the chat that made it. A click puts it in the tab in view or takes it out, and a right click
 * offers what else there is to do with it.
 */
export function AudioRow({
  id,
  name,
  stop,
  inTab,
  isNew,
  playing,
  onPress,
  onRename,
  actions,
}: {
  /** The line's id in the tree. */
  id: string;
  name: string;
  /** Whether it is the line the Tab key stops at. */
  stop: boolean;
  inTab: boolean;
  isNew: boolean;
  playing: boolean;
  onPress: () => void;
  /** It was given another name in its folder, without the extension. */
  onRename: (typed: string) => void;
  actions: AudioActions;
}) {
  const [naming, setNaming] = useState(false);
  const [stem, extension] = splitName(baseName(name));
  return (
    <ContextMenu>
      <ContextMenuTrigger
        role="treeitem"
        aria-level={2}
        aria-selected={inTab}
        data-row={id}
        tabIndex={stop ? 0 : -1}
        onClick={() => !naming && onPress()}
        onKeyDown={(event) => {
          if (naming) {
            // A key in the field is not for the tree.
            event.stopPropagation();
          } else if (event.key === "F2") {
            event.preventDefault();
            setNaming(true);
          } else if (event.key === "Delete" && !event.shiftKey) {
            event.preventDefault();
            actions.onDelete([{ path: name, folder: false }]);
          }
        }}
        style={{ paddingLeft: 8 + INDENT }}
        className="group relative flex h-6.5 items-center gap-1 rounded-sm pr-1.5 whitespace-nowrap outline-none hover:bg-hover focus-visible:focus-ring"
      >
        <AudioLine
          name={name}
          picked={inTab}
          isNew={isNew}
          playing={playing}
          showFolder
          naming={
            naming ? (
              <FileNameField
                name={stem}
                extension={extension}
                onKeep={(typed) => {
                  setNaming(false);
                  onRename(typed);
                }}
                onDrop={() => setNaming(false)}
              />
            ) : undefined
          }
        />
      </ContextMenuTrigger>
      <ContextMenuContent>
        <TabItems name={name} inTab={inTab} actions={actions} />
        <MenuSeparator />
        <MenuItem onClick={() => setNaming(true)}>
          <Icon name="rename" />
          Rename
        </MenuItem>
        <MenuItem
          onClick={() => actions.onDelete([{ path: name, folder: false }])}
          className="text-danger"
        >
          <Icon name="delete" />
          Delete
        </MenuItem>
      </ContextMenuContent>
    </ContextMenu>
  );
}
