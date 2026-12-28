import { Icon } from "@/components/ui/icon";
import type { AudioCall } from "@/connection/api";
import type { CallEdit } from "@/features/chat/calls";
import type { InsertedSound } from "@/features/chat/chat";
import { AudioCallEditor } from "@/features/chat/AudioCallEditor";
import { promptKey, toggleOpened, useOpened } from "@/features/chat/thread";
import { baseName } from "@/lib/paths";
import { cn } from "@/lib/utils";

/**
 * The prompt or transcript a sound was last made from, along the bottom of its row in a tab. It opens to the call that
 * made it, with its text and settings open to change.
 */
export function SoundPrompt({
  name,
  call,
  onInsert,
  onGenerate,
}: {
  /** The audio file's. */
  name: string;
  call: AudioCall;
  onInsert: (inserted: InsertedSound) => void;
  onGenerate: (edit: CallEdit) => Promise<void>;
}) {
  const key = promptKey(name);
  const open = useOpened()[key] ?? false;
  const label = call.kind === "speech" ? "Transcript" : "Prompt";
  return (
    <>
      <button
        type="button"
        aria-expanded={open}
        aria-label={`The ${label.toLowerCase()} that made ${baseName(name)}`}
        onClick={() => toggleOpened(key, !open)}
        className="flex h-7 w-full shrink-0 items-center gap-1.5 border-t border-line px-2.5 text-left text-label -outline-offset-2 hover:bg-hover"
      >
        <Icon
          name="chevron"
          className={cn(
            "text-ink-muted transition-transform",
            !open && "-rotate-90",
          )}
        />
        <span className="shrink-0">{label}</span>
        {!open && (
          <span className="min-w-0 truncate font-normal text-ink-muted">
            {call.prompt}
          </span>
        )}
      </button>
      {open && (
        // The row is dragged by what it has, and plays on Space, which here are for the fields.
        <div
          onPointerDown={(event) => event.stopPropagation()}
          onKeyDown={(event) => event.stopPropagation()}
          className="cursor-auto border-t border-line select-text"
        >
          <AudioCallEditor
            key={call.id}
            call={call}
            onClose={() => toggleOpened(key, false)}
            onInsert={onInsert}
            onGenerate={onGenerate}
          />
        </div>
      )}
    </>
  );
}
