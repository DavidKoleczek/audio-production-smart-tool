import { useSyncExternalStore } from "react";

import {
  createChatGPTSfx,
  createElevenlabsSfx,
  createElevenlabsSpeech,
  type AppDraft,
  type AudioCall,
  type SpeechBackground,
  type SpeechFilter,
  type SpeechRoom,
} from "@/connection/api";
import { describe } from "@/connection/errors";
import { readAudioActivityOn } from "@/features/chat/activity";
import { pickedProvider } from "@/features/chat/agents";
import { editOf, soundName, type CallEdit } from "@/features/chat/calls";
import { refreshAudio } from "@/features/files/listing";
import {
  normalizeEffect,
  SPEECH_DEFAULTS,
  speechFormatValue,
} from "@/features/speech/speech";
import { removeDraft, restoreDraft } from "@/features/tabs/tabs";
import { appStateNow, flushAppState } from "@/features/workspaces/app-state";
import { baseName } from "@/lib/paths";

// How long to leave between looking for the sound in its tab, where the server puts it as it begins.
const FOLLOW_MS = 100;

// What is changed of each call and not closed, by its id, so it is there again after another tab was in view.
const edits = new Map<string, CallEdit>();

/** A call as it was last changed here, or as it is. */
export function keptEdit(call: AudioCall): CallEdit {
  return edits.get(call.id) ?? editOf(call);
}

export function keepEdit(call: AudioCall, edit: CallEdit) {
  edits.set(call.id, edit);
}

export function dropEdit(call: AudioCall) {
  edits.delete(call.id);
}

export type DraftStatus = {
  starting: boolean;
  error: string | null;
};

const IDLE_DRAFT: DraftStatus = { starting: false, error: null };

const listeners = new Set<() => void>();
// Why the last sound asked for here was not made.
let error: string | null = null;
// Per-draft generation progress and errors, keyed by `draft.call.id`.
const draftStatuses = new Map<string, DraftStatus>();
// Counts the workspaces shown, so what was asked for in one says nothing in the next.
let generation = 0;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function notify() {
  for (const listener of listeners) {
    listener();
  }
}

function setError(next: string | null) {
  error = next;
  notify();
}

function setDraftStatus(draftId: string, next: DraftStatus | null) {
  if (next === null) {
    draftStatuses.delete(draftId);
  } else {
    draftStatuses.set(draftId, next);
  }
  notify();
}

/** Why the last sound made with Generate was not, until it is dismissed or another is asked for. */
export function useGenerateError(): string | null {
  return useSyncExternalStore(subscribe, () => error);
}

export function dismissGenerateError() {
  setError(null);
}

export function useDraftStatus(draftId: string): DraftStatus {
  return useSyncExternalStore(
    subscribe,
    () => draftStatuses.get(draftId) ?? IDLE_DRAFT,
  );
}

export function clearDraftError(draftId: string) {
  const current = draftStatuses.get(draftId);
  if (current) {
    setDraftStatus(draftId, { ...current, error: null });
  }
}

/** Forget what was changed and asked for, for a workspace shown next. */
export function forgetGenerating() {
  generation += 1;
  edits.clear();
  draftStatuses.clear();
  setError(null);
}

function startCall(name: string, edit: CallEdit, tab: string): Promise<void> {
  if (edit.kind === "speech") {
    const room = normalizeEffect(edit.room) as SpeechRoom | null;
    return createElevenlabsSpeech({
      name,
      text: edit.text.trim(),
      voice: edit.voice_id || edit.voice || "",
      stability: edit.stability ?? SPEECH_DEFAULTS.stability,
      similarity: edit.similarity ?? SPEECH_DEFAULTS.similarity,
      clone_strength: edit.clone_strength,
      language: edit.language,
      output_format: speechFormatValue(edit.output_format),
      filter: normalizeEffect(edit.filter) as SpeechFilter | null,
      room,
      echo: room ? (edit.echo ?? SPEECH_DEFAULTS.echo) : null,
      background: normalizeEffect(edit.background) as SpeechBackground | null,
      distance: edit.distance ?? SPEECH_DEFAULTS.distance,
      position: edit.position ?? SPEECH_DEFAULTS.position,
      takes: edit.takes,
      tab,
    });
  }
  const sound = {
    prompt: edit.prompt.trim(),
    name,
    tab,
    takes: edit.takes,
    duration_seconds: edit.duration_seconds,
    loop: edit.loop,
  };
  return edit.audio_provider === "chatgpt"
    ? createChatGPTSfx(sound)
    : createElevenlabsSfx({
        ...sound,
        sfx_model: edit.sfx_model,
        prompt_influence: edit.prompt_influence,
        agent_provider: pickedProvider(appStateNow().sfx),
      });
}

/**
 * Make the sound of a call again with the edited settings, without an agent, for the tab named `tab`. Resolves once
 * the tab shows that it is being made, or it is known that it cannot be. Its files then take that place, or it goes.
 */
export async function generate(
  call: AudioCall,
  edit: CallEdit,
  tab: string,
): Promise<void> {
  const name = soundName(call);
  if (name === null) {
    return;
  }
  const askedIn = generation;
  setError(null);
  // The server goes by the tabs it keeps.
  await flushAppState();
  const before = new Set(appStateNow().making.map(({ id }) => id));
  let over = false;
  const making = startCall(name, edit, tab);
  void making
    .catch((cause: unknown) => {
      if (askedIn === generation) {
        setError(`${baseName(name)} was not made. ${describe(cause)}`);
      }
    })
    .then(() => {
      over = true;
      void readAudioActivityOn();
      return refreshAudio();
    });
  const shows = () => appStateNow().making.some(({ id }) => !before.has(id));
  while (!over && !shows() && askedIn === generation) {
    await new Promise((resolve) => setTimeout(resolve, FOLLOW_MS));
    await refreshAudio();
  }
}

/**
 * Generate a sound directly from a tab form (`AppDraft`), with no agent. Once the server creates its `AppMaking`
 * placeholder, the form is removed so it seamlessly becomes the generating player; if generation fails, the form is
 * restored with an inline error so the user's text and settings are never lost.
 */
export async function generateDraft(
  draft: AppDraft,
  name: string,
  edit: CallEdit,
  tabName: string,
): Promise<void> {
  const draftId = draft.call.id;
  const targetName = name.trim();
  if (!targetName) {
    setDraftStatus(draftId, {
      starting: false,
      error: "Give the sound a name before generating.",
    });
    return;
  }
  const askedIn = generation;
  setDraftStatus(draftId, { starting: true, error: null });
  await flushAppState();
  const before = new Set(appStateNow().making.map(({ id }) => id));
  let over = false;
  let removed = false;
  const removeOnce = () => {
    if (!removed && askedIn === generation) {
      removed = true;
      removeDraft(draftId);
    }
  };
  const making = startCall(targetName, edit, tabName);
  void making
    .then(() => {
      over = true;
      removeOnce();
      if (askedIn === generation) {
        setDraftStatus(draftId, null);
      }
    })
    .catch((cause: unknown) => {
      over = true;
      if (askedIn === generation) {
        if (removed) {
          restoreDraft(draft);
        }
        setDraftStatus(draftId, { starting: false, error: describe(cause) });
      }
    })
    .finally(() => {
      if (askedIn === generation) {
        void readAudioActivityOn();
        void refreshAudio();
      }
    });
  const shows = () => appStateNow().making.some(({ id }) => !before.has(id));
  while (!over && !shows() && askedIn === generation) {
    await new Promise((resolve) => setTimeout(resolve, FOLLOW_MS));
    await refreshAudio();
  }
  if (!over && shows()) {
    removeOnce();
  }
}
