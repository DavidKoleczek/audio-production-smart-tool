import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Notice } from "@/components/ui/notice";
import { Tooltip } from "@/components/ui/tooltip";
import { useActivity } from "@/features/chat/activity";
import { AgentPicker } from "@/features/chat/AgentPicker";
import {
  agentOf,
  checkProviders,
  elevenLabsSignIn,
  soundSignIn,
  loadOffered,
  modelLabel,
  providerLabel,
  useOffered,
  useStanding,
} from "@/features/chat/agents";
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
  stopRun,
  useChat,
  useShownThread,
  updateSoundSettings,
  writeMessage,
  wroteMessage,
} from "@/features/chat/chat";
import { callFiles } from "@/features/chat/calls";
import { Composer } from "@/features/chat/Composer";
import { ReferenceLibrary } from "@/features/chat/ReferenceLibrary";
import { generate } from "@/features/chat/generating";
import { NewChatForm } from "@/features/chat/NewChatForm";
import { LiveStrip } from "@/features/chat/RunParts";
import { SignIn } from "@/features/chat/Setup";
import { SfxCallDialog } from "@/features/chat/SfxCallDialog";
import { SoundPicks } from "@/features/chat/SoundPicks";
import { currentWork } from "@/features/chat/thread";
import { ThreadTitle } from "@/features/chat/ThreadTitle";
import { ThreadView } from "@/features/chat/ThreadView";
import { hasFiles } from "@/features/files/drops";
import { tabHaving } from "@/features/tabs/tabs";
import { useAppState } from "@/features/workspaces/app-state";

/**
 * The pane on the right: where the person asks for sound effects and follows the agents that make them. Each
 * conversation has one agent at a time, and any number of them can have theirs at work. Files dropped anywhere on it are
 * attached to the message being written.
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
  const offered = useOffered();
  const standing = useStanding();
  const field = useRef<HTMLTextAreaElement>(null);
  // The call open in full, by its id, so it shows the call as it stands now.
  const [openCall, setOpenCall] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [attaching, setAttaching] = useState(false);

  useEffect(() => {
    void loadOffered();
  }, []);

  useEffect(() => {
    if (chat.writing) {
      field.current?.focus();
      wroteMessage();
    }
  }, [chat.writing]);

  const thread = useShownThread();
  const key = thread?.key ?? NEW_CHAT;
  const draft = chat.drafts[key] ?? "";
  const references = chat.references[key] ?? [];
  const picks = { ...state.sfx, ...chat.inserted[key] };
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
    picks.audio_provider === "chatgpt" ? soundSignIn(standing.audio) : null;
  const signIn =
    agent && picks.audio_provider === "elevenlabs"
      ? elevenLabsSignIn(standing.audio, agent.entry.agent_provider)
      : null;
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
            : draft.trim() === ""
              ? ""
              : null;
  const shownCall = activity.calls.find((call) => call.id === openCall) ?? null;
  const sending = chat.pending !== null || chat.telling;
  // Whether there is a conversation to show is known once the workspace's are read.
  const known =
    activity.read || activity.error !== null || chat.selected?.kind === "new";

  const send = () => {
    if (agent) {
      void sendMessage(key, thread, agent, picks, offered.sfx);
    }
  };

  const notes = (
    <>
      {activity.error && <Notice>{activity.error}</Notice>}
      {chat.error && <Notice onDismiss={dismissChatError}>{chat.error}</Notice>}
      {agent === null && blocked && offered.models !== null && (
        <Notice>{blocked}</Notice>
      )}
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
            <Tooltip content="Make a sound in a new chat">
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
            agent={agent}
            models={offered.models}
            picks={picks}
            onPick={(change) => updateSoundSettings(key, change)}
            sfx={offered.sfx}
            newFlow={chat.newFlow}
            flow={activity.flow}
            prompt={draft}
            onPrompt={(text) => setDraft(key, text)}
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
        <div className="flex shrink-0 flex-col gap-2 p-3 pt-2">
          {notes}
          <Composer
            field={field}
            label="Message"
            placeholder={
              live
                ? "Tell the agent something while it works"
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
            sendLabel={live ? "Send to the agent" : "Send"}
          >
            <AgentPicker
              agent={agent}
              models={offered.models}
              runsOn={thread?.session?.provider ?? null}
              onPick={(picked) => thread && pickAgent(thread.key, picked)}
              returnFocus={field}
            />
            <SoundPicks
              picks={picks}
              onPick={(change) => updateSoundSettings(key, change)}
              sfx={offered.sfx}
              newFlow={chat.newFlow}
              flow={activity.flow}
            />
          </Composer>
        </div>
      )}
      <ReferenceLibrary
        open={attaching}
        onClose={() => setAttaching(false)}
        chatKey={key}
        references={references}
        returnFocus={field}
      />
      <SfxCallDialog
        call={shownCall}
        onClose={() => setOpenCall(null)}
        onInsert={(message, settings) => {
          writeMessage(thread, message, settings);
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
