import { useState, type ReactNode, type RefObject } from "react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Section } from "@/components/ui/section";
import { Segmented } from "@/components/ui/segmented";
import { Switch } from "@/components/ui/switch";
import { Tooltip } from "@/components/ui/tooltip";
import type {
  AppSfxPicks,
  IntelligenceModels,
  RequestKind,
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
import type { SpeechSettingsValue } from "@/features/speech/speech";
import { SpeechRows } from "@/features/speech/SpeechSettings";
import { TranscriptEditor } from "@/features/speech/TranscriptEditor";
import { useVoices } from "@/features/speech/voices";
import { cn } from "@/lib/utils";

/**
 * What a chat is started with, in place of the conversation it does not have yet: Sound effect, Speech, or Just Chat
 * mode, the agent, its settings, transcript/prompt, references, and the Draft toggle. Just Chat has only the agent, a
 * message, and references. Ctrl+Enter sends from anywhere.
 */
export function NewChatForm({
  field,
  kind,
  onKind,
  agent,
  models,
  picks,
  onPick,
  speechPicks,
  onPickSpeech,
  sfx,
  newFlow,
  flow,
  transcript,
  onTranscript,
  prompt,
  onPrompt,
  draftMode,
  onDraftMode,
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
  kind: RequestKind;
  onKind: (kind: RequestKind) => void;
  /** Null when none can be asked, as before the models are read. */
  agent: Agent | null;
  models: IntelligenceModels | null;
  picks: AppSfxPicks;
  onPick: (change: Partial<SoundSettings>) => void;
  speechPicks: SpeechSettingsValue;
  onPickSpeech: (change: Partial<SpeechSettingsValue>) => void;
  /** The models sounds are made with; null until read. */
  sfx: SfxModels | null;
  newFlow: boolean;
  /** The workspace's flow, which a new one would take the place of; null when it has none. */
  flow: SfxFlow | null;
  transcript: string;
  onTranscript: (transcript: string) => void;
  prompt: string;
  onPrompt: (prompt: string) => void;
  draftMode: boolean;
  onDraftMode: (draftMode: boolean) => void;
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
  const { voices } = useVoices();
  const [open, setOpen] = useState({
    transcript: true,
    prompt: true,
    references: true,
  });
  const pickedVoice =
    speechPicks.voice_id && voices
      ? (voices.find((each) => each.id === speechPicks.voice_id) ?? null)
      : null;
  const ready = blocked === null && !starting;
  const chatting = kind === "chat";
  const drafting = draftMode && !chatting;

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
          <Segmented<RequestKind>
            label="Chat mode"
            size="sm"
            full
            value={kind}
            onChange={onKind}
            options={[
              { value: "sfx", label: "Sound effect", icon: "waveform" },
              { value: "speech", label: "Speech", icon: "microphone" },
              { value: "chat", label: "Just Chat", icon: "chat" },
            ]}
            className="mb-1"
          />
          <AgentRows agent={agent} models={models} />
          {kind === "speech" && (
            <SpeechRows
              value={speechPicks}
              onChange={onPickSpeech}
              allowAutoVoice
            />
          )}
          {kind === "sfx" && (
            <SoundRows
              picks={picks}
              onPick={onPick}
              sfx={sfx}
              newFlow={newFlow}
              flow={flow}
            />
          )}
        </div>
        {kind === "speech" && (
          <TranscriptEditor
            variant="section"
            open={open.transcript}
            onOpenChange={(next) => setOpen({ ...open, transcript: next })}
            label="Transcript"
            subtitle={pickedVoice?.name ?? "Speech"}
            value={transcript}
            onChange={onTranscript}
            onFocus={onFocus}
            placeholder="Exact words to speak. Type [ for delivery tags."
            takes={speechPicks.takes}
            voicePrice={pickedVoice?.price ?? 1}
            compact
          />
        )}
        <Section
          title={kind === "sfx" ? "Prompt" : "Message"}
          open={open.prompt}
          onOpenChange={(next) => setOpen({ ...open, prompt: next })}
          aside={
            kind === "sfx" && (
              <PromptPicker
                prompts={earlierPrompts(threads, calls)}
                current={prompt}
                onPick={(picked) => {
                  setOpen({ ...open, prompt: true });
                  onPrompt(picked);
                }}
              />
            )
          }
        >
          <Textarea
            ref={field}
            aria-label={kind === "sfx" ? "Prompt" : "Message"}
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
            placeholder={
              kind === "speech"
                ? "How to deliver it, split into lines, or what to write (optional with a transcript)"
                : chatting
                  ? "Ask about your audio, or say what to do with it"
                  : "Describe the sounds: what makes them, how they feel, and anything they must not have"
            }
            className="block field-sizing-content max-h-80 min-h-19 resize-none"
          />
        </Section>
        <Section
          title="References"
          open={open.references}
          onOpenChange={(next) => setOpen({ ...open, references: next })}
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
        <div className="flex flex-wrap items-center gap-3">
          {!chatting && (
            <Tooltip
              content="Prepare forms in tabs without generating audio"
              side="top"
            >
              <span>
                <Switch checked={draftMode} onChange={onDraftMode}>
                  Draft
                </Switch>
              </span>
            </Tooltip>
          )}
          <Tooltip
            content={
              blocked ||
              (drafting
                ? "Have the agent prepare forms without generating"
                : "Start the agent")
            }
            keys={blocked ? undefined : "Ctrl+Enter"}
            side="top"
          >
            <span className="flex flex-1">
              <Button
                variant="primary"
                size="lg"
                className="flex-1"
                disabled={!ready}
                onClick={onGenerate}
              >
                {starting && <LoadingMark />}
                {starting
                  ? "Starting"
                  : chatting
                    ? "Send"
                    : drafting
                      ? "Draft"
                      : "Generate"}
              </Button>
            </span>
          </Tooltip>
        </div>
      </footer>
    </div>
  );
}
