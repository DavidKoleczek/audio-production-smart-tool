import { useSyncExternalStore } from "react";

import {
  createChatGPTSfx,
  createElevenlabsSfx,
  type SfxCall,
} from "@/connection/api";
import { describe } from "@/connection/errors";
import { readSfxActivityOn } from "@/features/chat/activity";
import { pickedProvider } from "@/features/chat/agents";
import { editOf, soundName, type CallEdit } from "@/features/chat/calls";
import { refreshAudio } from "@/features/files/listing";
import { appStateNow, flushAppState } from "@/features/workspaces/app-state";
import { baseName } from "@/lib/paths";

// How long to leave between looking for the sound in its tab, where the server puts it as it begins.
const FOLLOW_MS = 100;

// What is changed of each call and not closed, by its id, so it is there again after another tab was in view.
const edits = new Map<string, CallEdit>();

/** A call as it was last changed here, or as it is. */
export function keptEdit(call: SfxCall): CallEdit {
  return edits.get(call.id) ?? editOf(call);
}

export function keepEdit(call: SfxCall, edit: CallEdit) {
  edits.set(call.id, edit);
}

export function dropEdit(call: SfxCall) {
  edits.delete(call.id);
}

const listeners = new Set<() => void>();
// Why the last sound asked for here was not made.
let error: string | null = null;
// Counts the workspaces shown, so what was asked for in one says nothing in the next.
let generation = 0;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function setError(next: string | null) {
  error = next;
  for (const listener of listeners) {
    listener();
  }
}

/** Why the last sound made with Generate was not, until it is dismissed or another is asked for. */
export function useGenerateError(): string | null {
  return useSyncExternalStore(subscribe, () => error);
}

export function dismissGenerateError() {
  setError(null);
}

/** Forget what was changed and asked for, for a workspace shown next. */
export function forgetGenerating() {
  generation += 1;
  edits.clear();
  setError(null);
}

/**
 * Make the sound of a call again with the edited model and settings, without an agent, for the tab named `tab`. Resolves once
 * the tab shows that it is being made, or it is known that it cannot be. Its files then take that place, or it goes.
 */
export async function generate(
  call: SfxCall,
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
  const sound = {
    prompt: edit.prompt.trim(),
    name,
    tab,
    takes: edit.takes,
    duration_seconds: edit.duration_seconds,
    loop: edit.loop,
  };
  const making =
    edit.audio_provider === "chatgpt"
      ? createChatGPTSfx(sound)
      : createElevenlabsSfx({
          ...sound,
          sfx_model: edit.sfx_model,
          prompt_influence: edit.prompt_influence,
          agent_provider: pickedProvider(appStateNow().sfx),
        });
  void making
    .catch((cause: unknown) => {
      if (askedIn === generation) {
        setError(`${baseName(name)} was not made. ${describe(cause)}`);
      }
    })
    .then(() => {
      over = true;
      void readSfxActivityOn();
      return refreshAudio();
    });
  const shows = () => appStateNow().making.some(({ id }) => !before.has(id));
  while (!over && !shows() && askedIn === generation) {
    await new Promise((resolve) => setTimeout(resolve, FOLLOW_MS));
    await refreshAudio();
  }
}
