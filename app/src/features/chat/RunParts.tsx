import { Button } from "@/components/ui/button";
import { Dimension } from "@/components/ui/dimension";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import { ProgressBar } from "@/components/ui/progress-bar";
import { effortLabel } from "@/features/chat/agents";
import type { Block, Turn, Work } from "@/features/chat/thread";
import { creditsLabel, usageLabel } from "@/lib/format";
import { between, timeOfDay, useElapsed } from "@/lib/time";

/** Where a run starts: its number in the conversation, when, the agent's model and effort, and whether that agent was
 * new to the conversation. */
export function RunDivider({
  turn,
  label,
}: {
  turn: Turn;
  /** What a model is called, by its id. */
  label: (model: string) => string;
}) {
  const { model, reasoning_effort: effort, draft } = turn.request;
  const parts = [`Run ${turn.number}`, timeOfDay(turn.started)];
  if (typeof model === "string") {
    parts.push(label(model));
  }
  if (typeof effort === "string") {
    parts.push(effortLabel(effort).toLowerCase());
  }
  if (draft === true) {
    parts.push("draft");
  }
  if (turn.newSession) {
    parts.push("new session");
  }
  return (
    <li className="shrink-0">
      <Dimension tone="control">
        <span className="flex flex-wrap justify-center gap-x-2">
          {parts.map((part, index) => (
            <span key={index}>{part}</span>
          ))}
        </span>
      </Dimension>
    </li>
  );
}

/** Where the next message starts a new session, before it is sent. */
export function SessionDivider({ model }: { model: string }) {
  return (
    <li className="shrink-0">
      <Dimension tone="control">New session with {model}</Dimension>
    </li>
  );
}

/** How a run ended and what it used, then what to do about it; its last words are already in what the agent said. */
export function RunResult({
  block,
  started,
}: {
  block: Extract<Block, { kind: "ended" }>;
  started: string;
}) {
  const { status, ended, error } = block;
  const took = ended ? between(started, ended) : null;
  const used = [
    usageLabel(block.usage),
    block.credits === null ? null : creditsLabel(block.credits),
  ].filter((each) => each !== null);
  if (status === "done") {
    return (
      <li className="flex shrink-0 flex-wrap items-center gap-1.5">
        <Icon name="check" />
        <span className="text-label">Done in {took}</span>
        {used.map((each) => (
          <span key={each} className="mono-annotation text-ink-muted">
            {each}
          </span>
        ))}
      </li>
    );
  }
  const next = "Send a message to go on in the same conversation.";
  if (status === "cancelled") {
    return (
      <li className="shrink-0">
        <Notice
          tone="neutral"
          title={took ? `Stopped after ${took}.` : "Stopped."}
        >
          {next}
        </Notice>
      </li>
    );
  }
  const title = ended
    ? status === "timed-out"
      ? `Timed out after ${took}.`
      : `Failed after ${took}.`
    : "The run stopped unexpectedly.";
  return (
    <li className="shrink-0">
      <Notice title={title}>{error ? `${error} ${next}` : next}</Notice>
    </li>
  );
}

/** Always in view while a run works, above the message box: how long it has been at it, what it does now, and Stop. */
export function LiveStrip({
  since,
  current,
  stopping,
  onStop,
}: {
  since: string;
  current: Work | null;
  stopping: boolean;
  onStop: () => void;
}) {
  const elapsed = useElapsed(since);
  return (
    <div className="relative flex min-h-11 shrink-0 items-center gap-2.5 border-t border-line bg-accent-soft py-1.5 pr-2 pl-3">
      <ProgressBar className="-top-px" />
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="flex items-center gap-2 text-label">
          <LoadingMark size={12} />
          {stopping ? "Stopping" : "Working"}
          <span className="mono-annotation text-ink">{elapsed}</span>
        </span>
        {current && (
          <span
            title={current.target}
            className="truncate mono-annotation text-ink-muted"
          >
            {current.step === null
              ? current.doing
              : `Step ${current.step}, ${current.doing.toLowerCase()}`}{" "}
            {current.target}
          </span>
        )}
      </div>
      <Button
        variant="secondary"
        size="sm"
        disabled={stopping}
        onClick={onStop}
      >
        <Icon name="stop" />
        Stop
      </Button>
    </div>
  );
}
