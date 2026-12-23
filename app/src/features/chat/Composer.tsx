import type { ReactNode, RefObject } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Tooltip } from "@/components/ui/tooltip";
import type { Reference } from "@/features/chat/chat";
import { ReferenceChips } from "@/features/chat/ReferenceChips";
import { pastedFiles } from "@/features/files/drops";
import { cn } from "@/lib/utils";

/**
 * Where a message to an agent is written, with the files attached to it over it, and under it what the message is sent
 * with. Enter sends, Shift+Enter starts a line, and files pasted are attached.
 */
export function Composer({
  field,
  label,
  placeholder,
  value,
  onChange,
  references,
  over,
  onAttach,
  onFiles,
  onRemoveReference,
  onFocus,
  onSend,
  sending,
  blocked,
  sendLabel,
  children,
}: {
  field: RefObject<HTMLTextAreaElement | null>;
  /** What the text field is for, read out for it. */
  label: string;
  placeholder: string;
  value: string;
  onChange: (value: string) => void;
  references: Reference[];
  /** Whether files are being dragged over where a drop attaches them. */
  over: boolean;
  /** Show the files there are to attach. */
  onAttach: () => void;
  /** Files pasted into the text. */
  onFiles: (files: File[]) => void;
  onRemoveReference: (id: string) => void;
  onFocus: () => void;
  onSend: () => void;
  sending: boolean;
  /** Why the message cannot be sent now, empty when that needs no saying; null when it can. */
  blocked: string | null;
  sendLabel: string;
  /** What the message is sent with, before Send. */
  children?: ReactNode;
}) {
  const ready = blocked === null && !sending;
  return (
    <div
      className={cn(
        "flex flex-col gap-2 rounded-md border border-line-control bg-field p-2 focus-within:border-ink focus-within:bg-panel",
        over && "outline-1 outline-offset-2 outline-accent-ink outline-dashed",
      )}
    >
      {references.length > 0 && (
        <ReferenceChips references={references} onRemove={onRemoveReference} />
      )}
      <textarea
        ref={field}
        aria-label={label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onFocus={onFocus}
        onPaste={(event) => {
          const files = pastedFiles(event.clipboardData);
          if (files.length > 0) {
            event.preventDefault();
            onFiles(files);
          }
        }}
        onKeyDown={(event) => {
          if (
            event.key === "Enter" &&
            !event.shiftKey &&
            !event.nativeEvent.isComposing
          ) {
            event.preventDefault();
            if (ready) {
              onSend();
            }
          }
        }}
        placeholder={placeholder}
        className="block field-sizing-content max-h-60 min-h-12 w-full resize-none bg-transparent text-body text-ink outline-none placeholder:text-ink-muted"
      />
      <div className="flex min-w-0 items-center gap-1">
        <Tooltip content="Attach files" side="top">
          <Button size="sm" icon aria-label="Attach files" onClick={onAttach}>
            <Icon name="attach" />
          </Button>
        </Tooltip>
        {children}
        <span className="flex-1" />
        <span title={blocked || undefined}>
          <Button
            variant="primary"
            size="sm"
            icon
            aria-label={sendLabel}
            disabled={!ready}
            onClick={onSend}
          >
            {sending ? <LoadingMark /> : <Icon name="send" />}
          </Button>
        </span>
      </div>
    </div>
  );
}
