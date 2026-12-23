import { useState } from "react";

import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { ReasoningDetail, StepDetail } from "@/features/chat/StepDetail";
import type { Step } from "@/features/chat/thread";
import { between, useElapsed } from "@/lib/time";
import { cn } from "@/lib/utils";

function Running({ since }: { since: string }) {
  return <>{useElapsed(since)}</>;
}

/**
 * One step: a plain verb, what it worked on, and how long it took; the running one counts up. A tool call opens to the
 * call in full, and reasoning to its summary.
 */
function StepRow({
  step,
  open,
  onToggle,
}: {
  step: Step;
  open: boolean;
  onToggle: () => void;
}) {
  const running = step.state === "running";
  const failed = step.state === "failed";
  const verb = running ? step.doing : step.verb;
  const expandable = step.kind === "tool" || step.summary !== null;
  return (
    <li className="border-t border-line first:border-t-0">
      <div
        className={cn(
          "relative flex min-h-7 min-w-0 items-center gap-2 px-2",
          running && "bg-accent-soft",
        )}
      >
        {/* Under the row's content, so the whole row opens the step. */}
        {expandable && (
          <button
            type="button"
            aria-expanded={open}
            aria-label={`${verb} ${step.target}`.trim()}
            title={step.target}
            onClick={onToggle}
            className="absolute inset-0 -outline-offset-2 hover:bg-hover"
          />
        )}
        <Icon
          name={failed ? "warning" : step.icon}
          className={cn(
            "pointer-events-none relative",
            failed
              ? "text-danger"
              : running
                ? "text-accent-ink"
                : "text-ink-muted",
          )}
        />
        <span
          className={cn(
            "pointer-events-none relative shrink-0 text-label",
            failed && "text-danger",
          )}
        >
          {verb}
        </span>
        <span
          className={cn(
            "pointer-events-none relative min-w-0 flex-1 truncate text-ink-muted",
            step.kind === "reasoning" ? "text-label" : "mono-value",
          )}
        >
          {step.target}
        </span>
        <span
          className={cn(
            "pointer-events-none relative flex shrink-0 items-center gap-1.5 mono-annotation",
            running ? "text-accent-ink" : "text-ink-muted",
          )}
        >
          {running && <LoadingMark />}
          {running ? (
            <Running since={step.started} />
          ) : (
            step.finished && between(step.started, step.finished)
          )}
          <Icon
            name="chevron"
            className={cn(
              "text-ink-faint transition-transform",
              !open && "-rotate-90",
              !expandable && "invisible",
            )}
          />
        </span>
      </div>
      {open && step.summary !== null ? (
        <ReasoningDetail summary={step.summary} />
      ) : open && step.kind === "tool" ? (
        <StepDetail step={step} />
      ) : (
        step.error && (
          <p className="px-2 pb-2 pl-8 mono-value font-normal wrap-break-word whitespace-pre-wrap text-danger">
            {step.error}
          </p>
        )
      )}
    </li>
  );
}

/**
 * Consecutive steps between two messages: how many, how long, and whether they are still going. A step that failed
 * shows only on its own row, since the agent often goes on past one.
 */
export function StepBlock({
  steps,
  started,
  finished,
  state,
  open,
  onToggle,
}: {
  steps: Step[];
  started: string;
  finished: string | null;
  state: "running" | "done" | "failed";
  open: boolean;
  onToggle: () => void;
}) {
  const [shown, setShown] = useState<ReadonlySet<string>>(new Set());
  const toggle = (key: string) =>
    setShown((keys) => {
      const next = new Set(keys);
      if (!next.delete(key)) {
        next.add(key);
      }
      return next;
    });
  return (
    <li className="shrink-0 overflow-hidden rounded-md border border-line bg-panel">
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex h-7 w-full items-center gap-1.5 px-2 text-left text-label -outline-offset-2 hover:bg-hover"
      >
        <Icon
          name="chevron"
          className={cn(
            "text-ink-muted transition-transform",
            !open && "-rotate-90",
          )}
        />
        {steps.length} {steps.length === 1 ? "step" : "steps"}
        <span className="mono-annotation text-ink-muted">
          {state === "running" ? (
            <Running since={started} />
          ) : (
            between(started, finished ?? started)
          )}
        </span>
        <span className="flex-1" />
        {state === "done" && !open && <Icon name="check" />}
        {state === "running" && !open && <LoadingMark />}
      </button>
      {open && (
        <ol className="border-t border-line">
          {steps.map((step) => (
            <StepRow
              key={step.key}
              step={step}
              open={shown.has(step.key)}
              onToggle={() => toggle(step.key)}
            />
          ))}
        </ol>
      )}
    </li>
  );
}
