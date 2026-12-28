import { useSyncExternalStore } from "react";

import { listVoices, readVoicePreview, type Voice } from "@/connection/api";
import { AppError, describe } from "@/connection/errors";
import { stopPreview } from "@/features/chat/preview";
import { pausePlayback } from "@/features/player/playback";
import { onKeyChanged } from "@/features/settings/elevenlabs-key";

export type VoiceListState = {
  /** Null until read. */
  voices: Voice[] | null;
  loading: boolean;
  /** True when the last listing failed because no ElevenLabs API key is configured. */
  noKey: boolean;
  error: string | null;
};

export type VoicePreviewState = {
  voiceId: string | null;
  loading: boolean;
  playing: boolean;
  error: string | null;
};

const listListeners = new Set<() => void>();
let listState: VoiceListState = {
  voices: null,
  loading: false,
  noKey: false,
  error: null,
};
let listToken = 0;

function setList(change: Partial<VoiceListState>) {
  listState = { ...listState, ...change };
  for (const listener of listListeners) {
    listener();
  }
}

function subscribeList(listener: () => void): () => void {
  listListeners.add(listener);
  return () => {
    listListeners.delete(listener);
  };
}

/** Read the user's voices from ElevenLabs again so newly made or saved voices appear immediately. */
export async function refreshVoices(): Promise<Voice[] | null> {
  const token = ++listToken;
  setList({ loading: true, error: null });
  try {
    const { voices } = await listVoices();
    if (token !== listToken) {
      return voices;
    }
    setList({ voices, loading: false, noKey: false, error: null });
    return voices;
  } catch (cause) {
    if (token !== listToken) {
      return null;
    }
    const noKey = cause instanceof AppError && cause.reason === "no-api-key";
    setList({
      voices: noKey ? [] : listState.voices,
      loading: false,
      noKey,
      error: noKey ? null : describe(cause),
    });
    return null;
  }
}

export function voicesNow(): Voice[] | null {
  return listState.voices;
}

export function useVoices(): VoiceListState {
  return useSyncExternalStore(subscribeList, () => listState);
}

// Keep voice list fresh whenever the ElevenLabs API key is saved or removed.
onKeyChanged((status) => {
  if (status.source === null) {
    setList({ voices: [], loading: false, noKey: true, error: null });
  } else {
    void refreshVoices();
  }
});

// --- Voice preview playback ---

const SILENT_PREVIEW: VoicePreviewState = {
  voiceId: null,
  loading: false,
  playing: false,
  error: null,
};

const previewListeners = new Set<() => void>();
let previewState = SILENT_PREVIEW;
let previewElement: HTMLAudioElement | null = null;

function setPreview(next: VoicePreviewState) {
  previewState = next;
  for (const listener of previewListeners) {
    listener();
  }
}

function subscribePreview(listener: () => void): () => void {
  previewListeners.add(listener);
  return () => {
    previewListeners.delete(listener);
  };
}

/** Stop any playing voice preview and release its Blob URL. */
export function stopVoicePreview() {
  if (previewElement) {
    previewElement.pause();
    URL.revokeObjectURL(previewElement.src);
    previewElement = null;
  }
  if (previewState !== SILENT_PREVIEW) {
    setPreview(SILENT_PREVIEW);
  }
}

/** Play a voice's free preview clip from the start, or stop it if already playing. */
export async function toggleVoicePreview(voiceId: string): Promise<void> {
  const active =
    previewState.voiceId === voiceId &&
    (previewState.loading || previewState.playing);
  stopVoicePreview();
  if (active) {
    return;
  }
  pausePlayback();
  stopPreview();
  const asked: VoicePreviewState = {
    voiceId,
    loading: true,
    playing: false,
    error: null,
  };
  setPreview(asked);
  try {
    const audio = await readVoicePreview(voiceId);
    if (previewState !== asked) {
      return;
    }
    const element = new Audio(URL.createObjectURL(audio));
    previewElement = element;
    element.addEventListener("pause", () => {
      if (previewElement === element) {
        stopVoicePreview();
      }
    });
    setPreview({ voiceId, loading: false, playing: true, error: null });
    await element.play();
  } catch (cause) {
    if (
      previewState === asked ||
      (previewState.voiceId === voiceId && previewState.playing)
    ) {
      stopVoicePreview();
      setPreview({ ...SILENT_PREVIEW, error: describe(cause) });
    }
  }
}

export function useVoicePreview(): VoicePreviewState {
  return useSyncExternalStore(subscribePreview, () => previewState);
}
