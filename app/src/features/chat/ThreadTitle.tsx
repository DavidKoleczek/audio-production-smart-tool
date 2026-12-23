import { useState } from "react";

import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuTrigger,
  MenuItem,
} from "@/components/ui/menu";
import { renameThread } from "@/features/chat/chat";
import type { Thread } from "@/features/chat/thread";
import { NameField } from "@/features/tabs/NameField";

/** The name of the conversation in view. A double click on it, or its menu, types another in place, as on a tab. */
export function ThreadTitle({ thread }: { thread: Thread }) {
  const [naming, setNaming] = useState(false);
  return (
    <ContextMenu>
      <ContextMenuTrigger className="flex h-full min-w-0 flex-1 items-center select-none">
        {naming ? (
          <NameField
            name={thread.title}
            onKeep={(typed) => {
              setNaming(false);
              void renameThread(thread, typed);
            }}
            onDrop={() => setNaming(false)}
          />
        ) : (
          <h2
            title={thread.title}
            onDoubleClick={() => setNaming(true)}
            className="min-w-0 truncate text-label"
          >
            {thread.title}
          </h2>
        )}
      </ContextMenuTrigger>
      <ContextMenuContent>
        <MenuItem onClick={() => setNaming(true)}>Rename</MenuItem>
      </ContextMenuContent>
    </ContextMenu>
  );
}
