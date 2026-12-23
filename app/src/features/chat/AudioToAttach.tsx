import { useEffect, useState, type ReactNode } from "react";

import { Icon } from "@/components/ui/icon";
import { MenuItem } from "@/components/ui/menu";
import type { ReferenceEntry } from "@/connection/api";
import { attachEntries, toggleEntry } from "@/features/chat/chat";
import {
  stopPreview,
  togglePreview,
  usePreview,
} from "@/features/chat/preview";
import {
  ListFrame,
  PinButton,
  PreviewButton,
} from "@/features/chat/ReferenceRows";
import { AudioMenu } from "@/features/files/AudioMenu";
import { AudioLine } from "@/features/files/AudioRow";
import { DeleteDialog } from "@/features/files/DeleteDialog";
import { Explorer } from "@/features/files/Explorer";
import { Failures } from "@/features/files/Failures";
import { AudioControls, ImportMenu } from "@/features/files/FileControls";
import {
  pathIn,
  useArrivingAudio,
  useListedAudio,
} from "@/features/files/listing";
import { onRenamed } from "@/features/files/renames";
import type { Entry } from "@/features/files/tree";
import { useAudioTree } from "@/features/files/useAudioTree";
import { useRecordingNames } from "@/features/recording/recordings";
import { updateSettings, useSettings } from "@/features/settings/settings";
import { updateAppState, useAppState } from "@/features/workspaces/app-state";
import { baseName } from "@/lib/paths";

/**
 * The workspace's audio, to attach with a click, in the tree and with the controls that the pane on the left has, in
 * an order and with folders closed of its own. Files dropped on it are attached, as anywhere on the chat.
 */
export function AudioToAttach({
  title,
  chatKey,
  attached,
  pinned,
  onPin,
  query,
  onQuery,
  notice,
}: {
  title: string;
  /** The conversation the message is for, by its key. */
  chatKey: string;
  /** The files attached to it, and those pinned, by their paths. */
  attached: ReadonlySet<string>;
  pinned: ReadonlySet<string>;
  onPin: (path: string) => void;
  query: string;
  onQuery: (query: string) => void;
  notice: ReactNode;
}) {
  const listing = useListedAudio();
  const arriving = useArrivingAudio();
  const recording = useRecordingNames(listing?.workspace);
  const { state } = useAppState();
  const { settings } = useSettings();
  const preview = usePreview();
  const [deleting, setDeleting] = useState<Entry[] | null>(null);
  const directory = listing?.directory ?? "";
  // What can be attached now, which one being recorded or still on its way in cannot.
  const entries = new Map<string, ReferenceEntry>(
    (listing?.audio ?? [])
      .filter((file) => file.modified && !recording.has(file.name))
      .map(({ name }) => [
        name,
        { name, path: pathIn(directory, name), audio: true },
      ]),
  );
  const marked = new Set(
    [...entries.values()]
      .filter(({ path }) => attached.has(path))
      .map(({ name }) => name),
  );
  const fresh = new Set(state.new_audio);

  const toggle = (name: string) => {
    const entry = entries.get(name);
    if (entry) {
      toggleEntry(chatKey, entry);
    }
  };
  const play = (name: string) => {
    const entry = entries.get(name);
    if (entry) {
      void togglePreview(entry.path);
    }
  };

  const tree = useAudioTree({
    listing,
    arriving,
    recording,
    query,
    arrangement: {
      sort: settings.reference_sorts.audio,
      onSort: (audio) =>
        updateSettings((current) => ({
          ...current,
          reference_sorts: { ...current.reference_sorts, audio },
        })),
      closed: state.closed_reference_folders,
      onClosed: (change) =>
        updateAppState((before) => ({
          ...before,
          closed_reference_folders: change(before.closed_reference_folders),
        })),
    },
    onPick: toggle,
    onDelete: (picked) => {
      stopPreview();
      setDeleting(picked);
    },
  });
  // What is heard is by its path, so it could not be stopped from its line under another.
  useEffect(() => onRenamed(stopPreview), []);

  const line = (name: string, naming: ReactNode) => {
    const entry = entries.get(name);
    const label = baseName(name);
    return (
      <AudioLine
        name={name}
        picked={marked.has(name)}
        pickable={entry !== undefined}
        isNew={fresh.has(name)}
        playing={false}
        recording={recording.has(name)}
        arriving={arriving.has(name)}
        start={
          entry && (
            <span className="mr-1 -ml-1">
              <PreviewButton path={entry.path} label={label} tabIndex={-1} />
            </span>
          )
        }
        naming={naming}
      >
        {entry && (
          <PinButton
            label={label}
            pinned={pinned.has(entry.path)}
            onPin={() => onPin(entry.path)}
            tabIndex={-1}
          />
        )}
      </AudioLine>
    );
  };

  const one = (name: string) => {
    const entry = entries.get(name);
    const heard = entry !== undefined && preview.path === entry.path;
    const isPinned = entry !== undefined && pinned.has(entry.path);
    return (
      <>
        <MenuItem disabled={!entry} onClick={() => toggle(name)}>
          <Icon name={marked.has(name) ? "close" : "attach"} />
          {marked.has(name) ? "Remove from message" : "Attach"}
        </MenuItem>
        <MenuItem disabled={!entry} onClick={() => play(name)}>
          <Icon name={heard ? "stop-filled" : "play"} />
          {heard ? "Stop" : "Play"}
        </MenuItem>
        <MenuItem disabled={!entry} onClick={() => entry && onPin(entry.path)}>
          <Icon name={isPinned ? "pinned" : "pin"} />
          {isPinned ? "Unpin" : "Pin"}
        </MenuItem>
      </>
    );
  };

  const several = (names: string[]) => {
    const some = names.flatMap((name) => entries.get(name) ?? []);
    return (
      <MenuItem
        disabled={some.length === 0}
        onClick={() => attachEntries(chatKey, some)}
      >
        <Icon name="attach" />
        Attach all
      </MenuItem>
    );
  };

  return (
    <ListFrame
      title={title}
      query={query}
      onQuery={onQuery}
      controls={
        <>
          <ImportMenu tree={tree} />
          <AudioControls tree={tree} />
        </>
      }
      notice={notice}
    >
      <Explorer
        explorer={tree.explorer}
        label={title}
        marked={marked}
        fresh={fresh}
        line={line}
        menu={(entry) => (
          <AudioMenu tree={tree} entry={entry} one={one} several={several} />
        )}
        onSpace={play}
        takesFiles={false}
      >
        {listing && tree.empty && (
          <p className="px-1 py-6 text-center text-caption text-ink-muted">
            No audio in this workspace yet.
          </p>
        )}
        {tree.filtering && tree.explorer.rows.length === 0 && (
          <p className="px-1 py-6 text-center text-caption text-ink-muted">
            Nothing in {title} matches {query.trim()}.
          </p>
        )}
      </Explorer>
      <Failures />
      <DeleteDialog
        entries={deleting}
        directory={directory}
        onClose={() => setDeleting(null)}
      />
    </ListFrame>
  );
}
