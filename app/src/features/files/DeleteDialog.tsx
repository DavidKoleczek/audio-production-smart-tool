import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { trashName } from "@/features/files/listing";
import { remove } from "@/features/files/organize";
import type { Entry } from "@/features/files/tree";

function counted(count: number, one: string): string {
  return `${count} ${one}${count === 1 ? "" : "s"}`;
}

/** What a delete of the entries is asked as: by name for one, and by how many of each for several. */
function asked(entries: Entry[]): { title: string; subtitle: string | null } {
  const folders = entries.filter((entry) => entry.folder).length;
  const files = entries.length - folders;
  if (entries.length === 1) {
    return {
      title: folders === 1 ? "Delete this folder?" : "Delete this file?",
      subtitle: entries[0].path,
    };
  }
  const what = [
    ...(files > 0 ? [counted(files, "file")] : []),
    ...(folders > 0 ? [counted(folders, "folder")] : []),
  ].join(" and ");
  return { title: `Delete ${what}?`, subtitle: null };
}

/**
 * Asks before audio files and folders are deleted. Once confirmed they go from the view at once, and any that could not
 * be deleted come back.
 */
export function DeleteDialog({
  entries,
  directory,
  onClose,
}: {
  /** What to delete, none of it inside a folder that is also here; the dialog is closed while null. */
  entries: Entry[] | null;
  /** The directory they are in, on the machine the app runs on. */
  directory: string;
  onClose: () => void;
}) {
  // What it asked last, which it keeps showing while it closes.
  const [last, setLast] = useState<Entry[]>([]);
  if (entries !== null && entries !== last) {
    setLast(entries);
  }
  const confirm = useRef<HTMLButtonElement>(null);
  const { title, subtitle } = asked(last);
  return (
    <Dialog open={entries !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        title={title}
        subtitle={subtitle}
        initialFocus={confirm}
        className="sm:max-w-110"
      >
        <p className="px-5 py-4 text-ink-muted">
          You can put {last.length === 1 ? "it" : "them"} back from the{" "}
          {trashName(directory)}.
        </p>
        <DialogFooter>
          <span className="flex-1" />
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            ref={confirm}
            variant="danger"
            onClick={() => {
              for (const { path, folder } of entries ?? []) {
                remove(path, folder);
              }
              onClose();
            }}
          >
            Delete
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
