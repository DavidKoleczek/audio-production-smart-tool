import { Fragment, useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Markdown } from "@/components/ui/markdown";
import type { AudioCall } from "@/connection/api";
import { revealed, type Pending } from "@/features/chat/chat";
import { ReferenceChips } from "@/features/chat/ReferenceChips";
import {
  RunDivider,
  RunResult,
  SessionDivider,
} from "@/features/chat/RunParts";
import { AudioCallCard } from "@/features/chat/AudioCallCard";
import { StepBlock } from "@/features/chat/StepBlock";
import {
  toggleOpened,
  useOpened,
  type Block,
  type Thread,
  type Turn,
} from "@/features/chat/thread";
import { cn } from "@/lib/utils";

// How close to the bottom still counts as at it, so new entries keep it scrolled down.
const PINNED_PX = 48;
// How long after the person touched the thread a scroll still counts as theirs.
const TOUCHED_MS = 1000;
// How long a sound the thread was opened at stands out.
const REVEALED_MS = 1600;

/** What someone asked for, or told the agent while it worked. */
function Message({
  sender,
  text,
  hasTranscript = false,
  references,
  steering = false,
  failed = null,
}: {
  sender: string;
  text: string;
  hasTranscript?: boolean;
  /** The names of the files that came with it. */
  references: string[];
  steering?: boolean;
  failed?: string | null;
}) {
  return (
    <li className="flex max-w-[86%] shrink-0 flex-col items-end gap-1 self-end">
      <span className="flex items-center gap-1.5 text-caption text-ink-muted">
        {hasTranscript && (
          <span className="inline-flex items-center gap-1 rounded-sm bg-accent-soft px-1.5 py-0.5 text-accent-ink">
            <Icon name="microphone" />
            Transcript
          </span>
        )}
        <span>{sender}</span>
      </span>
      <p
        className={cn(
          "rounded-lg border bg-field px-3 py-1.5 wrap-break-word whitespace-pre-wrap",
          steering ? "border-line-control" : "border-line",
        )}
      >
        {text}
      </p>
      {references.length > 0 && (
        <ReferenceChips
          className="justify-end"
          references={references.map((name, index) => ({
            id: `${index}`,
            name,
            arriving: false,
            error: null,
          }))}
        />
      )}
      {failed && (
        <span className="text-caption text-danger">
          Not delivered. {failed}
        </span>
      )}
    </li>
  );
}

/** One part of a run as the thread shows it. */
function TurnBlock({
  turn,
  block,
  opened,
  onOpenCall,
}: {
  turn: Turn;
  block: Block;
  opened: Record<string, boolean>;
  onOpenCall: (call: AudioCall) => void;
}) {
  switch (block.kind) {
    case "message":
      return (
        <Message
          sender={block.sender}
          text={block.text}
          hasTranscript={block.hasTranscript}
          references={block.references}
          steering={block.steering}
          failed={block.failed}
        />
      );
    case "said":
      return (
        <li className="shrink-0">
          <Markdown>{block.text}</Markdown>
        </li>
      );
    case "steps": {
      const open = opened[block.key] ?? block.latest;
      return (
        <StepBlock
          steps={block.steps}
          started={block.started}
          finished={block.finished}
          state={block.state}
          open={open}
          onToggle={() => toggleOpened(block.key, !open)}
        />
      );
    }
    case "call":
      return (
        <li className="shrink-0">
          <AudioCallCard
            call={block.call}
            onOpen={block.kept ? () => onOpenCall(block.call) : undefined}
          />
        </li>
      );
    case "ended":
      return <RunResult block={block} started={turn.started} />;
  }
}

/**
 * A conversation, run by run: what was asked and by whom, what the agent said and did, the sounds it made in
 * ElevenLabs, and how each run ended. It stays at the latest entry unless the person scrolls away.
 */
export function ThreadView({
  thread,
  pending,
  startsSession,
  reveal,
  label,
  onOpenCall,
}: {
  /** Null for a conversation not started yet. */
  thread: Thread | null;
  /** A request sent here whose run is not listed yet. */
  pending: Pending | null;
  /** What the model is called that the next message starts a new session with; null when it starts none. */
  startsSession: string | null;
  /** The sound to scroll to, by its name, instead of to the latest entry. */
  reveal: string | null;
  /** What a model is called, by its id. */
  label: (model: string) => string;
  onOpenCall: (call: AudioCall) => void;
}) {
  const opened = useOpened();
  const list = useRef<HTMLOListElement>(null);
  const pinned = useRef(true);
  // When the person last scrolled, clicked, or pressed a key in the thread.
  const touched = useRef(0);
  const [behind, setBehind] = useState(false);
  const turns = thread?.turns ?? [];
  const size = turns.reduce(
    (total, turn) => total + turn.blocks.length + turn.steps.length,
    (pending ? 1 : 0) + (startsSession ? 1 : 0),
  );

  useEffect(() => {
    if (pinned.current && list.current) {
      list.current.scrollTop = list.current.scrollHeight;
    }
  }, [size, thread?.key]);

  useEffect(() => {
    if (reveal === null) {
      return;
    }
    const row = list.current?.querySelector(
      `[data-audio="${CSS.escape(reveal)}"]`,
    );
    if (row) {
      pinned.current = false;
      row.scrollIntoView({ block: "center" });
      row.animate(
        { backgroundColor: ["var(--accent-soft)", "transparent"] },
        { duration: REVEALED_MS, easing: "ease-in" },
      );
    }
    revealed();
  }, [reveal]);

  // The thread also grows without a new entry, as when a step opens, and gets shorter when what is under it gets
  // taller, as when a run starts. Neither may leave the latest entry out of view.
  useEffect(() => {
    const element = list.current;
    if (!element) {
      return;
    }
    const follow = () => {
      if (pinned.current) {
        element.scrollTop = element.scrollHeight;
      }
    };
    const resized = new ResizeObserver(follow);
    resized.observe(element);
    const grown = new MutationObserver(follow);
    grown.observe(element, { childList: true, subtree: true });
    return () => {
      resized.disconnect();
      grown.disconnect();
    };
  }, []);

  const touch = () => {
    touched.current = Date.now();
  };

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <ol
        ref={list}
        onWheel={touch}
        onPointerDown={touch}
        onTouchMove={touch}
        onKeyDown={touch}
        onScroll={(event) => {
          const element = event.currentTarget;
          const at =
            element.scrollHeight - element.scrollTop - element.clientHeight <
            PINNED_PX;
          // Only the person scrolling away lets go of the bottom. The thread growing under a scroll made here would
          // otherwise read as having left it.
          if (at || Date.now() - touched.current < TOUCHED_MS) {
            pinned.current = at;
            setBehind(!at);
          }
        }}
        className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto p-3"
      >
        {turns.map((turn) => (
          <Fragment key={turn.id}>
            <RunDivider turn={turn} label={label} />
            {turn.blocks.map((block) => (
              <TurnBlock
                key={block.key}
                turn={turn}
                block={block}
                opened={opened}
                onOpenCall={onOpenCall}
              />
            ))}
          </Fragment>
        ))}
        {startsSession && <SessionDivider model={startsSession} />}
        {pending && (
          <>
            <Message
              sender="You"
              text={pending.text}
              hasTranscript={pending.hasTranscript}
              references={pending.references.map(({ name }) => name)}
            />
            <li className="flex shrink-0 items-center gap-2 text-label text-ink-muted">
              <LoadingMark />
              Starting the agent
            </li>
          </>
        )}
      </ol>
      {behind && (
        <Button
          variant="secondary"
          size="sm"
          onClick={() =>
            list.current?.scrollTo({
              top: list.current.scrollHeight,
              behavior: "smooth",
            })
          }
          className="absolute bottom-2.5 left-1/2 -translate-x-1/2 shadow-popover"
        >
          <Icon name="arrow-down" />
          Jump to latest
        </Button>
      )}
    </div>
  );
}
