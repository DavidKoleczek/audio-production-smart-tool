import { useState, type ReactNode, type RefObject } from "react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Section } from "@/components/ui/section";
import { Tooltip } from "@/components/ui/tooltip";
import type {
  AppSfxPicks,
  IntelligenceModels,
  SfxFlow,
  SfxModels,
} from "@/connection/api";
import { useActivity } from "@/features/chat/activity";
import { AgentRows } from "@/features/chat/AgentPicker";
import type { Agent } from "@/features/chat/agents";
import type { Reference, SoundSettings } from "@/features/chat/chat";
import { PromptPicker } from "@/features/chat/PromptPicker";
import { earlierPrompts } from "@/features/chat/prompts";
import { ReferenceChips } from "@/features/chat/ReferenceChips";
import { SoundRows } from "@/features/chat/SoundPicks";
import { useThreads } from "@/features/chat/thread";
import { pastedFiles } from "@/features/files/drops";
import { cn } from "@/lib/utils";

/**
 * What a chat is started with, in place of the conversation it does not have yet: the agent, what its sounds are made
 * with, the prompt, and the files for the agent to work from. Ctrl+Enter generates from anywhere in it.
 */
export function NewChatForm({
  field,
  agent,
  models,
  picks,
  onPick,
  sfx,
  newFlow,
  flow,
  prompt,
  onPrompt,
  references,
  over,
  onAttach,
  onFiles,
  onRemoveReference,
  onFocus,
  onGenerate,
  starting,
  blocked,
  notes,
}: {
  field: RefObject<HTMLTextAreaElement | null>;
  /** Null when none can be asked, as before the models are read. */
  agent: Agent | null;
  models: IntelligenceModels | null;
  picks: AppSfxPicks;
  onPick: (change: Partial<SoundSettings>) => void;
  /** The models sounds are made with; null until read. */
  sfx: SfxModels | null;
  newFlow: boolean;
  /** The workspace's flow, which a new one would take the place of; null when it has none. */
  flow: SfxFlow | null;
  prompt: string;
  onPrompt: (prompt: string) => void;
  references: Reference[];
  /** Whether files are being dragged over where a drop attaches them. */
  over: boolean;
  /** Show the files there are to attach. */
  onAttach: () => void;
  /** Files pasted into the prompt. */
  onFiles: (files: File[]) => void;
  onRemoveReference: (id: string) => void;
  onFocus: () => void;
  onGenerate: () => void;
  starting: boolean;
  /** Why it cannot be sent now, empty when that needs no saying; null when it can. */
  blocked: string | null;
  /** What the person should know before they generate, over the button. */
  notes: ReactNode;
}) {
  const { calls } = useActivity();
  const threads = useThreads();
  const [open, setOpen] = useState({ prompt: true, references: true });
  const ready = blocked === null && !starting;
  return (
    <div
      className="flex min-h-0 flex-1 flex-col"
      onKeyDown={(event) => {
        if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
          event.preventDefault();
          if (ready) {
            onGenerate();
          }
        }
      }}
    >
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="flex flex-col gap-1.5 border-b border-line p-3">
          <AgentRows agent={agent} models={models} />
          <SoundRows
            picks={picks}
            onPick={onPick}
            sfx={sfx}
            newFlow={newFlow}
            flow={flow}
          />
        </div>
        <Section
          title="Prompt"
          open={open.prompt}
          onOpenChange={(prompt) => setOpen({ ...open, prompt })}
          aside={
            <PromptPicker
              prompts={earlierPrompts(threads, calls)}
              current={prompt}
              onPick={(picked) => {
                setOpen({ ...open, prompt: true });
                onPrompt(picked);
              }}
            />
          }
        >
          <Textarea
            ref={field}
            aria-label="Prompt"
            value={prompt}
            onChange={(event) => onPrompt(event.target.value)}
            onFocus={onFocus}
            onPaste={(event) => {
              const files = pastedFiles(event.clipboardData);
              if (files.length > 0) {
                event.preventDefault();
                onFiles(files);
              }
            }}
            placeholder="Describe the sounds: what makes them, how they feel, and anything they must not have"
            className="block field-sizing-content max-h-80 min-h-19 resize-none"
          />
        </Section>
        <Section
          title="References"
          open={open.references}
          onOpenChange={(references) => setOpen({ ...open, references })}
          aside={
            <Button size="sm" aria-label="Attach files" onClick={onAttach}>
              <Icon name="add" />
              Add
            </Button>
          }
        >
          <div
            className={cn(
              "rounded-md",
              over &&
                "outline-1 outline-offset-4 outline-accent-ink outline-dashed",
            )}
          >
            {references.length === 0 ? (
              <p className="rounded-md border border-dashed border-line-control p-3 text-center text-caption text-ink-muted">
                Drop files here, or add them.
              </p>
            ) : (
              <ReferenceChips
                references={references}
                onRemove={onRemoveReference}
              />
            )}
          </div>
        </Section>
      </div>
      <footer className="flex shrink-0 flex-col gap-2 border-t border-line p-3 pt-2.5">
        {notes}
        <Tooltip
          content={blocked || "Start the agent"}
          keys={blocked ? undefined : "Ctrl+Enter"}
          side="top"
        >
          <span className="flex">
            <Button
              variant="primary"
              size="lg"
              className="flex-1"
              disabled={!ready}
              onClick={onGenerate}
            >
              {starting && <LoadingMark />}
              {starting ? "Starting" : "Generate"}
            </Button>
          </span>
        </Tooltip>
      </footer>
    </div>
  );
}
