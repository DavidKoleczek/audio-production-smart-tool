import { useEffect, useState, type RefObject } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Icon, type IconName } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import { GROUP_LABEL } from "@/components/ui/popup";
import { Tooltip } from "@/components/ui/tooltip";
import {
  pinReference,
  pinReferenceFolder,
  readReferenceLibrary,
  type ReferenceLibrary as Offered,
} from "@/connection/api";
import { describe } from "@/connection/errors";
import { AudioToAttach } from "@/features/chat/AudioToAttach";
import {
  attachChosen,
  removeReference,
  toggleEntry,
  type Reference,
} from "@/features/chat/chat";
import { stopPreview, usePreview } from "@/features/chat/preview";
import { ReferenceChips } from "@/features/chat/ReferenceChips";
import { ReferenceList } from "@/features/chat/ReferenceList";
import { changes } from "@/features/files/changes";
import { useDialogSize } from "@/features/settings/settings";
import { machineName } from "@/lib/paths";
import { cn } from "@/lib/utils";

const NONE: ReadonlySet<string> = new Set();

/** What the window lists: the workspace's audio, what was given before, what is pinned, or a pinned folder by its path. */
type Source = "here" | "used" | "pinned" | `folder:${string}`;

function RailItem({
  icon,
  label,
  title,
  active = false,
  busy = false,
  onClick,
  onUnpin,
}: {
  icon: IconName;
  label: string;
  title?: string;
  active?: boolean;
  /** Whether a dialog it opened is showing. */
  busy?: boolean;
  onClick: () => void;
  onUnpin?: () => void;
}) {
  return (
    <li className="group/rail relative">
      <button
        type="button"
        title={title}
        aria-current={active || undefined}
        onClick={onClick}
        className={cn(
          "flex h-7 w-full min-w-0 items-center gap-2 rounded-sm pr-1.5 pl-2 text-left text-label -outline-offset-2",
          active ? "bg-accent-soft" : "hover:bg-hover",
          onUnpin && "group-hover/rail:pr-7 group-has-focus-visible/rail:pr-7",
        )}
      >
        <Icon name={icon} className="text-ink-muted" />
        <span className="min-w-0 flex-1 truncate">{label}</span>
        {busy && <LoadingMark />}
      </button>
      {onUnpin && (
        <button
          type="button"
          aria-label={`Unpin ${label}`}
          title="Unpin"
          onClick={onUnpin}
          className="absolute top-1 right-1 grid size-5 place-items-center rounded-sm text-ink-muted opacity-0 group-hover/rail:opacity-100 group-has-focus-visible/rail:opacity-100 hover:bg-hover hover:text-ink"
        >
          <Icon name="close" />
        </button>
      )}
    </li>
  );
}

function Library({
  chatKey,
  references,
  source,
  onSource,
  onClose,
}: {
  chatKey: string;
  references: Reference[];
  source: Source;
  onSource: (source: Source) => void;
  onClose: () => void;
}) {
  const preview = usePreview();
  const [offered, setOffered] = useState<Offered | null>(null);
  // The folders closed in each list, by what it is of.
  const [closedIn, setClosedIn] = useState<
    ReadonlyMap<Source, ReadonlySet<string>>
  >(new Map());
  const [query, setQuery] = useState("");
  const [asking, setAsking] = useState<"files" | "folder" | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    const read = () =>
      readReferenceLibrary().then(
        (offers) => current && setOffered(offers),
        (cause: unknown) => current && setProblem(describe(cause)),
      );
    void read();
    // What is pinned follows the audio renamed, moved, or deleted here.
    const stop = changes.onDrained(() => void read());
    return () => {
      current = false;
      stop();
      stopPreview();
    };
  }, []);

  // One unpinned since, or pinned in another workspace, shows the audio here in its place.
  const folderPath =
    offered?.folders.find((path) => source === `folder:${path}`) ?? null;
  const showing: Source =
    source.startsWith("folder:") && offered !== null && folderPath === null
      ? "here"
      : source;

  /** Do what the person asked for, and list what is pinned again. */
  const change = async (work: () => Promise<void>) => {
    setProblem(null);
    try {
      await work();
      setOffered(await readReferenceLibrary());
    } catch (cause) {
      setProblem(describe(cause));
    }
  };

  /** Ask the person in one of the machine's dialogs, one at a time. */
  const ask = async (what: "files" | "folder", work: () => Promise<void>) => {
    if (asking === null) {
      setAsking(what);
      await change(work);
      setAsking(null);
    }
  };

  const attached = new Set(references.map(({ id }) => id));
  const pinned = new Set(offered?.pinned.map(({ path }) => path));
  const pin = (path: string) =>
    void change(() => pinReference(path, !pinned.has(path)));

  const title =
    showing === "here"
      ? "Audio here"
      : showing === "used"
        ? "Used before"
        : showing === "pinned"
          ? "Pinned"
          : machineName(showing.slice("folder:".length));
  const said = problem ?? preview.error;
  const listed = {
    title,
    attached,
    pinned,
    onPin: pin,
    query,
    onQuery: setQuery,
    notice: said && (
      <Notice
        className="m-2 mb-0 shrink-0"
        onDismiss={() => {
          setProblem(null);
          if (preview.error) {
            stopPreview();
          }
        }}
      >
        {said}
      </Notice>
    ),
  };

  return (
    <>
      <div className="flex min-h-0 flex-1">
        <nav
          aria-label="Where to attach from"
          className="flex w-44 shrink-0 flex-col overflow-y-auto border-r border-line p-1"
        >
          <ul className="flex flex-col gap-px">
            <RailItem
              icon="waveform"
              label="Audio here"
              active={showing === "here"}
              onClick={() => onSource("here")}
            />
            <RailItem
              icon="clock"
              label="Used before"
              active={showing === "used"}
              onClick={() => onSource("used")}
            />
            <RailItem
              icon="pinned"
              label="Pinned"
              active={showing === "pinned"}
              onClick={() => onSource("pinned")}
            />
          </ul>
          <div className="mt-2 flex items-center justify-between">
            <span className={GROUP_LABEL}>Folders</span>
            <Tooltip content="Add a folder to attach files from">
              <Button
                size="sm"
                icon
                aria-label="Add a folder"
                onClick={() =>
                  void ask("folder", async () => {
                    const path = await pinReferenceFolder();
                    if (path !== null) {
                      onSource(`folder:${path}`);
                    }
                  })
                }
              >
                {asking === "folder" ? <LoadingMark /> : <Icon name="add" />}
              </Button>
            </Tooltip>
          </div>
          <ul className="flex flex-col gap-px">
            {offered?.folders.map((path) => (
              <RailItem
                key={path}
                icon="folder"
                label={machineName(path)}
                title={path}
                active={showing === `folder:${path}`}
                onClick={() => onSource(`folder:${path}`)}
                onUnpin={() => void change(() => pinReference(path, false))}
              />
            ))}
          </ul>
          <ul className="mt-auto border-t border-line pt-1">
            <RailItem
              icon="file"
              label="Choose files..."
              busy={asking === "files"}
              onClick={() => void ask("files", () => attachChosen(chatKey))}
            />
          </ul>
        </nav>
        {showing === "here" ? (
          <AudioToAttach chatKey={chatKey} {...listed} />
        ) : (
          <ReferenceList
            kind={
              showing === "used" || showing === "pinned" ? showing : "folders"
            }
            folder={folderPath}
            entries={
              (showing === "used"
                ? offered?.used
                : offered?.pinned.toReversed()) ?? null
            }
            empty={
              showing === "used"
                ? "Nothing used here yet. What you attach shows here once it is sent."
                : "Nothing pinned yet. Pin a file to find it here again."
            }
            onToggle={(entry) => toggleEntry(chatKey, entry)}
            closed={closedIn.get(showing) ?? NONE}
            onClosed={(closed) =>
              setClosedIn((before) => new Map(before).set(showing, closed))
            }
            onProblem={setProblem}
            {...listed}
          />
        )}
      </div>
      <DialogFooter className="flex-nowrap">
        <div className="max-h-20 min-w-0 flex-1 overflow-y-auto">
          {references.length > 0 ? (
            <ReferenceChips
              references={references}
              onRemove={(id) => removeReference(chatKey, id)}
            />
          ) : (
            <span className="text-caption text-ink-muted">
              Nothing attached yet.
            </span>
          )}
        </div>
        <Button variant="primary" onClick={onClose}>
          Done
        </Button>
      </DialogFooter>
    </>
  );
}

/**
 * Where the files for a message are picked: the workspace's audio, what was given to an agent here before, what is
 * pinned, and the files of pinned folders, each attached by a click. Any other comes from the machine's own file dialog.
 */
export function ReferenceLibrary({
  open,
  onClose,
  chatKey,
  references,
  returnFocus,
}: {
  open: boolean;
  onClose: () => void;
  /** The conversation the message is for, by its key. */
  chatKey: string;
  /** What is attached to it. */
  references: Reference[];
  /** Where focus goes once it closes. */
  returnFocus: RefObject<HTMLElement | null>;
}) {
  const [source, setSource] = useState<Source>("here");
  const resizing = useDialogSize("references");
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent
        title="Attach files"
        resizing={resizing}
        finalFocus={returnFocus}
        className="sm:h-[min(64rem,100%)] sm:max-w-408"
      >
        <Library
          chatKey={chatKey}
          references={references}
          source={source}
          onSource={setSource}
          onClose={onClose}
        />
      </DialogContent>
    </Dialog>
  );
}
