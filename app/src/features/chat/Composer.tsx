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
 * Where a message to an agent is written, with an optional mode/settings header and borderless transcript dropdown,
 * attached files, and controls beside Send. Enter sends, Shift+Enter starts a line, and files pasted are attached.
 */
export function Composer({
  boxRef,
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
  height = null,
  header,
  transcript,
  beforeSend,
  children,
}: {
  boxRef?: RefObject<HTMLDivElement | null>;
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
  /** Dragged height in pixels; null sizes automatically with a consistent body height across modes. */
  height?: number | null;
  /** Optional top strip inside the composer, such as Sound effect / Speech switch and settings. */
  header?: ReactNode;
  /** Optional borderless speech transcript dropdown directly inside the composer. */
  transcript?: ReactNode;
  /** Optional controls placed immediately before Send, such as the Draft toggle. */
  beforeSend?: ReactNode;
  /** What the message is sent with, on the left of the bottom bar. */
  children?: ReactNode;
}) {
  const ready = blocked === null && !sending;
  const resized = height !== null;
  return (
    <div
      ref={boxRef}
      style={resized ? { height } : undefined}
      className={cn(
        "flex max-h-[70dvh] flex-col rounded-md border border-line-control bg-panel focus-within:border-ink",
        over && "outline-1 outline-offset-2 outline-accent-ink outline-dashed",
      )}
    >
      {header && (
        <div className="flex h-9 shrink-0 flex-nowrap items-center gap-1.5 border-b border-line px-2">
          {header}
        </div>
      )}
      {references.length > 0 && (
        <div className="shrink-0 border-b border-line px-2 py-1.5">
          <ReferenceChips
            references={references}
            onRemove={onRemoveReference}
          />
        </div>
      )}
      <div
        className={cn(
          "flex flex-1 flex-col",
          resized
            ? "min-h-0 overflow-hidden"
            : header
              ? "min-h-22"
              : "min-h-12",
        )}
      >
        {transcript}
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
          className={cn(
            "block w-full flex-1 resize-none bg-transparent px-2.5 py-2 text-body text-ink outline-none placeholder:text-ink-muted",
            resized
              ? "min-h-12 overflow-y-auto"
              : "field-sizing-content max-h-60 min-h-12",
          )}
        />
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-1 px-2 py-1.5">
        <Tooltip content="Attach files" side="top">
          <Button size="sm" icon aria-label="Attach files" onClick={onAttach}>
            <Icon name="attach" />
          </Button>
        </Tooltip>
        {children}
        <div className="ml-auto flex items-center gap-1.5">
          {beforeSend}
          <span title={blocked || undefined} className="inline-flex">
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
    </div>
  );
}
