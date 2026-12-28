import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
} from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Notice } from "@/components/ui/notice";
import { Segmented } from "@/components/ui/segmented";
import { Switch } from "@/components/ui/switch";
import { Tooltip } from "@/components/ui/tooltip";
import type { RequestKind } from "@/connection/api";
import { useActivity } from "@/features/chat/activity";
import { AgentPicker } from "@/features/chat/AgentPicker";
import {
  agentOf,
  checkProviders,
  elevenLabsSignIn,
  loadOffered,
  modelLabel,
  providerLabel,
  soundSignIn,
  useOffered,
  useStanding,
} from "@/features/chat/agents";
import { callFiles } from "@/features/chat/calls";
import {
  attachDropped,
  attachFiles,
  dismissChatError,
  NEW_CHAT,
  newChat,
  pickAgent,
  removeReference,
  sendMessage,
  setDraft,
  setDraftMode,
  setKind,
  setTranscript,
  setTranscriptOpen,
  stopRun,
  updateSoundSettings,
  updateSpeechSettings,
  useChat,
  useShownThread,
  writeMessage,
  wroteMessage,
} from "@/features/chat/chat";
import { Composer } from "@/features/chat/Composer";
import { generate } from "@/features/chat/generating";
import { NewChatForm } from "@/features/chat/NewChatForm";
import { ReferenceLibrary } from "@/features/chat/ReferenceLibrary";
import { LiveStrip } from "@/features/chat/RunParts";
import { SignIn } from "@/features/chat/Setup";
import { AudioCallDialog } from "@/features/chat/AudioCallDialog";
import { SoundPicks } from "@/features/chat/SoundPicks";
import { currentWork } from "@/features/chat/thread";
import { ThreadTitle } from "@/features/chat/ThreadTitle";
import { ThreadView } from "@/features/chat/ThreadView";
import { hasFiles } from "@/features/files/drops";
import {
  refreshElevenLabsKey,
  useElevenLabsKey,
} from "@/features/settings/elevenlabs-key";
import { MissingKeyNotice } from "@/features/settings/KeyDialog";
import { updateSettings, useSettings } from "@/features/settings/settings";
import { MAX_SPEECH_CHARACTERS } from "@/features/speech/speech";
import { TranscriptEditor } from "@/features/speech/TranscriptEditor";
import { refreshVoices, useVoices, voicesNow } from "@/features/speech/voices";
import { tabHaving } from "@/features/tabs/tabs";
import { useAppState } from "@/features/workspaces/app-state";
import { cn } from "@/lib/utils";

const MIN_COMPOSER_HEIGHT = 160;
const RESIZE_STEP = 24;

function ComposerResizeHandle({
  paneRef,
  composerRef,
  height,
  onDrag,
  onKeep,
}: {
  paneRef: RefObject<HTMLElement | null>;
  composerRef: RefObject<HTMLDivElement | null>;
  height: number | null;
  onDrag: (height: number | null) => void;
  onKeep: (height: number | null) => void;
}) {
  const [active, setActive] = useState(false);

  const clamp = (wanted: number) => {
    const paneHeight = paneRef.current?.clientHeight ?? window.innerHeight;
    const max = Math.max(240, Math.round(paneHeight * 0.72));
    return Math.round(Math.min(max, Math.max(MIN_COMPOSER_HEIGHT, wanted)));
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    const box = composerRef.current;
    if (event.button !== 0 || !box) {
      return;
    }
    event.preventDefault();
    const handle = event.currentTarget;
    handle.setPointerCapture(event.pointerId);
    const startY = event.clientY;
    const startHeight = box.offsetHeight;
    let latest: number | null = null;
    setActive(true);
    document.body.style.cursor = "ns-resize";

    const move = (moving: PointerEvent) => {
      if ((moving.buttons & 1) === 0) {
        end();
        return;
      }
      latest = clamp(startHeight + (startY - moving.clientY));
      onDrag(latest);
    };

    const end = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
      setActive(false);
      document.body.style.cursor = "";
      if (latest !== null) {
        onKeep(latest);
      }
      onDrag(null);
    };

    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  };

  const onKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const current =
      height ?? composerRef.current?.offsetHeight ?? MIN_COMPOSER_HEIGHT;
    if (event.key === "ArrowUp") {
      event.preventDefault();
      onKeep(clamp(current + RESIZE_STEP));
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      onKeep(clamp(current - RESIZE_STEP));
    } else if (event.key === "Home") {
      event.preventDefault();
      onKeep(null);
    }
  };

  return (
    <div
      role="separator"
      aria-orientation="horizontal"
      aria-label="Resize chat input"
      title="Drag up to resize (double-click to reset)"
      tabIndex={0}
      onPointerDown={onPointerDown}
      onDoubleClick={() => onKeep(null)}
      onKeyDown={onKeyDown}
      className="group/handle absolute inset-x-0 -top-1.5 z-10 flex h-3 cursor-ns-resize touch-none items-center justify-center outline-none select-none"
    >
      <span
        className={cn(
          "h-px w-full transition-colors",
          active
            ? "bg-accent-ink shadow-[0_0_0_1px_var(--accent-ink)]"
            : "bg-transparent group-hover/handle:bg-accent-ink group-focus-visible/handle:bg-accent-ink",
        )}
      />
      <span
        aria-hidden
        className={cn(
          "absolute h-1.5 w-8 rounded-sm border border-accent-ink bg-panel transition-opacity",
          active
            ? "opacity-100"
            : "opacity-0 group-hover/handle:opacity-100 group-focus-visible/handle:opacity-100",
        )}
      />
    </div>
  );
}

/**
 * The pane on the right: where the person asks for sound effects or speech, or just chats, and follows the agents at
 * work on it. Each conversation has one agent at a time, and any number of them can have theirs at work. Files dropped
 * anywhere on it are attached to the message being written.
 */
export function ChatPane({
  onShowTabs,
}: {
  /** Bring the tabs into view where the chat takes their place. */
  onShowTabs: () => void;
}) {
  const activity = useActivity();
  const chat = useChat();
  const { state } = useAppState();
  const { settings } = useSettings();
  const offered = useOffered();
  const standing = useStanding();
  const { status: keyStatus } = useElevenLabsKey();
  const { voices } = useVoices();
  const paneRef = useRef<HTMLElement>(null);
  const composerRef = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  // The call open in full, by its id, so it shows the call as it stands now.
  const [openCall, setOpenCall] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [attaching, setAttaching] = useState(false);
  const [dragHeight, setDragHeight] = useState<number | null>(null);

  const kind = state.kind;

  useEffect(() => {
    void loadOffered();
  }, []);

  useEffect(() => {
    if (kind === "speech") {
      void refreshElevenLabsKey();
      if (voicesNow() === null) {
        void refreshVoices();
      }
    }
  }, [kind]);

  useEffect(() => {
    if (chat.writing) {
      field.current?.focus();
      wroteMessage();
    }
  }, [chat.writing]);

  const thread = useShownThread();
  const key = thread?.key ?? NEW_CHAT;
  const draft = chat.drafts[key] ?? "";
  const transcript = chat.transcripts[key] ?? "";
  const transcriptOpen = chat.transcriptOpen[key] ?? transcript.trim() !== "";
  const references = chat.references[key] ?? [];
  const picks = { ...state.sfx, ...chat.inserted[key] };
  const speechPicks = { ...state.speech, ...chat.insertedSpeech[key] };
  const pickedVoice =
    speechPicks.voice_id && voices
      ? (voices.find((each) => each.id === speechPicks.voice_id) ?? null)
      : null;
  const live = thread?.live ?? null;
  const pending =
    chat.pending !== null &&
    chat.pending.thread === (thread?.key ?? null) &&
    // The run is kept a moment before the request that starts it answers, and may be listed by then.
    !thread?.turns.some(
      (turn) =>
        turn.id === chat.pending?.runId ||
        Date.parse(turn.started) >= Date.parse(chat.pending?.sent ?? ""),
    )
      ? chat.pending
      : null;

  const session = chat.agents[key] ?? thread?.session ?? null;
  const agent = offered.models
    ? agentOf(state.sfx, offered.models, session)
    : null;
  // The next message starts a session when the last one runs on another agent provider than the model picked.
  const startsSession =
    agent !== null &&
    !live &&
    !!thread?.session &&
    thread.session.provider !== agent.entry.agent_provider;
  const sound =
    kind === "sfx" && picks.audio_provider === "chatgpt"
      ? soundSignIn(standing.audio)
      : null;
  // An agent that works with ElevenLabs does not start before it is signed in, whether or not it is to make a sound.
  const signIn =
    kind !== "speech" && agent && picks.audio_provider === "elevenlabs"
      ? elevenLabsSignIn(standing.audio, agent.entry.agent_provider)
      : null;
  const noKey = kind === "speech" && keyStatus?.source === null;
  const transcriptTooLong =
    kind === "speech" && transcript.length > MAX_SPEECH_CHARACTERS;
  const hasContent = live
    ? draft.trim() !== ""
    : draft.trim() !== "" || (kind === "speech" && transcript.trim() !== "");

  const blocked =
    offered.models === null
      ? (offered.error ?? "Reading the models.")
      : agent === null
        ? session
          ? `This chat runs on ${providerLabel(session.provider)}, which is not installed here. Pick a model to go on in a new session.`
          : "No agent provider is installed. Install Audio Production with its codex or claude extra."
        : references.some((reference) => reference.error)
          ? "Remove the file that was not attached."
          : references.some((reference) => reference.arriving)
            ? "The files are still being attached."
            : transcriptTooLong
              ? "The transcript is longer than ElevenLabs accepts at once."
              : !hasContent
                ? ""
                : null;
  const shownCall = activity.calls.find((call) => call.id === openCall) ?? null;
  const sending = chat.pending !== null || chat.telling;
  // Whether there is a conversation to show is known once the workspace's are read.
  const known =
    activity.read || activity.error !== null || chat.selected?.kind === "new";
  // Controls that only apply to starting a new run stay visible in place while steering, disabled to avoid layout shift.
  const locked = live !== null || pending !== null;
  const composerHeight = dragHeight ?? settings.composer_height;

  const changeKind = (next: RequestKind) => {
    if (next !== "speech" && transcript.trim() === "") {
      setTranscriptOpen(key, false);
    }
    setKind(next);
  };

  const send = () => {
    if (agent) {
      void sendMessage({
        key,
        thread,
        agent,
        kind,
        sfxPicks: picks,
        speechPicks,
        sfx: offered.sfx,
        voices,
        hasApiKey: keyStatus?.source !== null,
      });
    }
  };

  const notes = (
    <>
      {activity.error && <Notice>{activity.error}</Notice>}
      {chat.error && <Notice onDismiss={dismissChatError}>{chat.error}</Notice>}
      {agent === null && blocked && offered.models !== null && (
        <Notice>{blocked}</Notice>
      )}
      {noKey && !live && <MissingKeyNotice />}
      {sound && !sound.signed_in && !live && (
        <Notice title="ChatGPT Sound is unavailable.">{sound.problem}</Notice>
      )}
      {signIn && !signIn.signed_in && !live && (
        <SignIn signIn={signIn} then="send again" />
      )}
    </>
  );

  return (
    <aside
      ref={paneRef}
      aria-label="Chat"
      onDragOver={(event) => {
        if (hasFiles(event.dataTransfer)) {
          event.preventDefault();
          event.dataTransfer.dropEffect = "copy";
          setOver(true);
        }
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setOver(false);
        }
      }}
      onDrop={(event) => {
        if (hasFiles(event.dataTransfer)) {
          event.preventDefault();
          setOver(false);
          void attachDropped(key, event.dataTransfer);
        }
      }}
      className="flex h-full min-h-0 min-w-0 flex-1 flex-col bg-panel"
    >
      <header className="flex h-9 shrink-0 items-center gap-2 border-b border-line pr-1.5 pl-3">
        {thread ? (
          <>
            <ThreadTitle key={thread.key} thread={thread} />
            <Tooltip content="Make audio in a new chat">
              <Button variant="secondary" size="sm" onClick={newChat}>
                <Icon name="add" />
                New chat
              </Button>
            </Tooltip>
          </>
        ) : (
          <h2 className="min-w-0 flex-1 truncate text-label">New chat</h2>
        )}
      </header>
      {thread || pending ? (
        <ThreadView
          key={key}
          thread={thread}
          pending={pending}
          startsSession={startsSession ? agent.entry.label : null}
          reveal={chat.reveal}
          label={(model) => modelLabel(offered.models, model)}
          onOpenCall={(call) => setOpenCall(call.id)}
        />
      ) : (
        known && (
          <NewChatForm
            field={field}
            kind={kind}
            onKind={changeKind}
            agent={agent}
            models={offered.models}
            picks={picks}
            onPick={(change) => updateSoundSettings(key, change)}
            speechPicks={speechPicks}
            onPickSpeech={(change) => updateSpeechSettings(key, change)}
            sfx={offered.sfx}
            newFlow={chat.newFlow}
            flow={activity.flow}
            transcript={transcript}
            onTranscript={(text) => setTranscript(key, text)}
            prompt={draft}
            onPrompt={(text) => setDraft(key, text)}
            draftMode={chat.draftMode}
            onDraftMode={setDraftMode}
            references={references}
            over={over}
            onAttach={() => setAttaching(true)}
            onFiles={(files) => void attachFiles(key, files)}
            onRemoveReference={(id) => removeReference(key, id)}
            onFocus={() => void checkProviders()}
            onGenerate={send}
            starting={sending}
            blocked={blocked}
            notes={notes}
          />
        )
      )}
      {live && (
        <LiveStrip
          since={live.started}
          current={currentWork(live)}
          stopping={chat.stopping.has(live.id)}
          onStop={() => void stopRun(live.id)}
        />
      )}
      {(thread || pending) && (
        <div className="relative flex shrink-0 flex-col border-t border-line">
          <ComposerResizeHandle
            paneRef={paneRef}
            composerRef={composerRef}
            height={composerHeight}
            onDrag={setDragHeight}
            onKeep={(next) =>
              updateSettings((current) => ({
                ...current,
                composer_height: next,
              }))
            }
          />
          <div className="flex flex-col gap-2 px-3 pt-2.5 pb-3">
            {notes}
            <Composer
              boxRef={composerRef}
              field={field}
              label="Message"
              placeholder={
                live
                  ? "Tell the agent something while it works"
                  : kind === "speech"
                    ? "How to deliver it, or ask for a change"
                    : kind === "chat"
                      ? "Ask about your audio, or say what to do with it"
                      : "Ask for a change, or another sound"
              }
              value={draft}
              onChange={(text) => setDraft(key, text)}
              references={references}
              over={over}
              onAttach={() => setAttaching(true)}
              onFiles={(files) => void attachFiles(key, files)}
              onRemoveReference={(id) => removeReference(key, id)}
              // The person is about to send, so by then it is known whether their agent can make sounds.
              onFocus={() => void checkProviders()}
              onSend={send}
              sending={sending}
              blocked={blocked}
              height={composerHeight}
              sendLabel={
                live
                  ? "Send to the agent"
                  : chat.draftMode && kind !== "chat"
                    ? "Draft forms"
                    : "Send"
              }
              header={
                <>
                  <Segmented<RequestKind>
                    label="Chat mode"
                    size="sm"
                    value={kind}
                    disabled={locked}
                    onChange={changeKind}
                    options={[
                      { value: "sfx", label: "Sound effect" },
                      { value: "speech", label: "Speech" },
                      { value: "chat", label: "Just Chat" },
                    ]}
                    className="shrink-0"
                  />
                  {kind !== "chat" && (
                    <div className="ml-auto flex min-w-0">
                      <SoundPicks
                        kind={kind}
                        picks={picks}
                        onPick={(change) => updateSoundSettings(key, change)}
                        speechPicks={speechPicks}
                        onPickSpeech={(change) =>
                          updateSpeechSettings(key, change)
                        }
                        sfx={offered.sfx}
                        newFlow={chat.newFlow}
                        flow={activity.flow}
                        disabled={locked}
                      />
                    </div>
                  )}
                </>
              }
              transcript={
                kind === "speech" && (
                  <TranscriptEditor
                    variant="composer"
                    open={transcriptOpen}
                    onOpenChange={(next) => setTranscriptOpen(key, next)}
                    resized={composerHeight !== null}
                    disabled={locked}
                    label="Transcript"
                    subtitle={pickedVoice?.name ?? thread?.title ?? "Speech"}
                    value={transcript}
                    onChange={(text) => setTranscript(key, text)}
                    onFocus={() => void checkProviders()}
                    placeholder="Exact words to speak. Type [ for delivery tags."
                    takes={speechPicks.takes}
                    voicePrice={pickedVoice?.price ?? 1}
                    compact
                  />
                )
              }
              beforeSend={
                kind !== "chat" && (
                  <Tooltip
                    content={
                      locked
                        ? "Available when the agent finishes"
                        : "Prepare forms in tabs without generating audio"
                    }
                    side="top"
                  >
                    <span className="inline-flex">
                      <Switch
                        checked={chat.draftMode}
                        disabled={locked}
                        onChange={setDraftMode}
                        className="px-1"
                      >
                        Draft
                      </Switch>
                    </span>
                  </Tooltip>
                )
              }
            >
              <AgentPicker
                agent={agent}
                models={offered.models}
                runsOn={thread?.session?.provider ?? null}
                onPick={(picked) => thread && pickAgent(thread.key, picked)}
                returnFocus={field}
                disabled={locked}
              />
            </Composer>
          </div>
        </div>
      )}
      <ReferenceLibrary
        open={attaching}
        onClose={() => setAttaching(false)}
        chatKey={key}
        references={references}
        returnFocus={field}
      />
      <AudioCallDialog
        call={shownCall}
        onClose={() => setOpenCall(null)}
        onInsert={(inserted) => {
          writeMessage(thread, inserted);
          setOpenCall(null);
        }}
        onGenerate={(call, edit) => {
          setOpenCall(null);
          onShowTabs();
          return generate(call, edit, tabHaving(callFiles(call)).name);
        }}
      />
    </aside>
  );
}
