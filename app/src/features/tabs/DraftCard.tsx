import { useEffect, useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { Tooltip } from "@/components/ui/tooltip";
import type {
  AppDraft,
  Speech,
  SpeechBackground,
  SpeechFilter,
  SpeechRoom,
} from "@/connection/api";
import { loadOffered, useOffered } from "@/features/chat/agents";
import {
  CHATGPT_SOUND,
  durationFor,
  MAX_PROMPT_CHARACTERS,
  MAX_TAKES,
  soundModelLabel,
  type SfxCallEdit,
  type SpeechCallEdit,
} from "@/features/chat/calls";
import {
  clearDraftError,
  generateDraft,
  useDraftStatus,
} from "@/features/chat/generating";
import { ParameterRow, SoundParameters } from "@/features/chat/SoundParameters";
import {
  refreshElevenLabsKey,
  useElevenLabsKey,
} from "@/features/settings/elevenlabs-key";
import { MissingKeyNotice } from "@/features/settings/KeyDialog";
import {
  MAX_SPEECH_CHARACTERS,
  normalizeEffect,
  SPEECH_DEFAULTS,
  speechFormatValue,
  suggestSoundName,
  type SpeechSettingsValue,
} from "@/features/speech/speech";
import { SpeechRows } from "@/features/speech/SpeechSettings";
import { TranscriptEditor } from "@/features/speech/TranscriptEditor";
import { refreshVoices, useVoices, voicesNow } from "@/features/speech/voices";
import { removeDraft, updateDraft } from "@/features/tabs/tabs";
import { updateAppState } from "@/features/workspaces/app-state";

const TAKES = Array.from({ length: MAX_TAKES }, (_, index) => `${index + 1}`);

function speechValueOf(draft: AppDraft): SpeechSettingsValue {
  const speech = draft.call.speech;
  const room = normalizeEffect(speech?.room) as SpeechRoom | null;
  return {
    voice_id: speech?.voice_id || null,
    voice: speech?.voice || null,
    stability: speech?.stability ?? SPEECH_DEFAULTS.stability,
    similarity: speech?.similarity ?? SPEECH_DEFAULTS.similarity,
    clone_strength: speech?.clone_strength ?? null,
    language: speech?.language ?? null,
    output_format: speechFormatValue(speech?.output_format),
    filter: normalizeEffect(speech?.filter) as SpeechFilter | null,
    room,
    echo: room ? (speech?.echo ?? SPEECH_DEFAULTS.echo) : null,
    background: normalizeEffect(speech?.background) as SpeechBackground | null,
    distance: speech?.distance ?? SPEECH_DEFAULTS.distance,
    position: speech?.position ?? SPEECH_DEFAULTS.position,
    takes: Math.min(MAX_TAKES, Math.max(1, draft.takes)),
  };
}

function applySpeechChange(
  draft: AppDraft,
  change: Partial<SpeechSettingsValue>,
): AppDraft {
  const current = speechValueOf(draft);
  const next = { ...current, ...change };
  const room = normalizeEffect(next.room);
  const speech: Speech = {
    voice_id: next.voice_id ?? "",
    voice: next.voice ?? "",
    stability: next.stability ?? SPEECH_DEFAULTS.stability,
    similarity: next.similarity ?? SPEECH_DEFAULTS.similarity,
    clone_strength: next.clone_strength,
    language: next.language,
    output_format: speechFormatValue(next.output_format),
    filter: normalizeEffect(next.filter),
    room,
    echo: room ? (next.echo ?? SPEECH_DEFAULTS.echo) : null,
    background: normalizeEffect(next.background),
    distance: next.distance ?? SPEECH_DEFAULTS.distance,
    position: next.position ?? SPEECH_DEFAULTS.position,
  };
  return {
    ...draft,
    takes: next.takes,
    call: { ...draft.call, speech },
  };
}

function rememberSpeechPicks(change: Partial<SpeechSettingsValue>) {
  updateAppState((current) => ({
    ...current,
    speech: { ...current.speech, ...change },
  }));
}

/**
 * An unsent Sound effect or Speech form inside a tab, created via Add or by an agent in Fill in only mode. Persists in
 * `app.json` across reloads and becomes a generating player when Generate is pressed.
 */
export function DraftCard({
  draft,
  tabName,
}: {
  draft: AppDraft;
  tabName: string;
}) {
  const draftId = draft.call.id;
  const isSpeech = draft.call.kind === "speech";
  const textFieldId = useId();
  const nameFieldId = useId();
  const [customName, setCustomName] = useState(() =>
    Boolean(draft.call.label?.trim()),
  );
  const status = useDraftStatus(draftId);
  const { status: keyStatus } = useElevenLabsKey();
  const { voices } = useVoices();
  const { sfx } = useOffered();

  useEffect(() => {
    if (isSpeech) {
      void refreshElevenLabsKey();
      if (voicesNow() === null) {
        void refreshVoices();
      }
    } else {
      void loadOffered();
    }
  }, [isSpeech]);

  // For a freshly added Speech form with no voice picked yet, fill in the first available voice once loaded.
  useEffect(() => {
    if (
      isSpeech &&
      !draft.call.speech?.voice_id &&
      !draft.call.speech?.voice &&
      voices &&
      voices.length > 0
    ) {
      const first = voices[0];
      updateDraft(draftId, (current) =>
        applySpeechChange(current, {
          voice_id: first.id,
          voice: first.name,
          clone_strength: first.takes_clone_strength
            ? (current.call.speech?.clone_strength ?? null)
            : null,
        }),
      );
    }
  }, [
    isSpeech,
    draftId,
    draft.call.speech?.voice_id,
    draft.call.speech?.voice,
    voices,
  ]);

  const text = draft.call.prompt ?? "";
  const name = draft.call.label ?? "";
  const speechValue = isSpeech ? speechValueOf(draft) : null;
  const pickedVoice =
    isSpeech && speechValue?.voice_id
      ? (voices?.find((each) => each.id === speechValue.voice_id) ?? null)
      : null;

  const elevenSfx = !isSpeech && draft.call.audio_provider === "elevenlabs";
  const sfxModel = elevenSfx
    ? (draft.call.model ?? sfx?.default ?? "eleven_text_to_sound_v3")
    : "chatgpt";
  const resolvedSfxModel = elevenSfx
    ? (sfx?.models.find((id) => id === sfxModel) ??
      (sfx === null ? (sfxModel as "eleven_text_to_sound_v3") : null))
    : null;

  const noKey = isSpeech && keyStatus?.source === null;
  const tooLong = isSpeech
    ? text.length > MAX_SPEECH_CHARACTERS
    : elevenSfx && text.length > MAX_PROMPT_CHARACTERS;
  const missingVoice =
    isSpeech && !speechValue?.voice_id && !speechValue?.voice;
  const invalid =
    !text.trim() ||
    !name.trim() ||
    tooLong ||
    noKey ||
    missingVoice ||
    (elevenSfx && resolvedSfxModel === null);

  const changeText = (next: string) => {
    updateDraft(draftId, (current) => ({
      ...current,
      call: {
        ...current.call,
        prompt: next,
        label: customName
          ? current.call.label
          : suggestSoundName(current.call.kind, next),
      },
    }));
  };

  const changeName = (next: string) => {
    setCustomName(next.trim() !== "");
    updateDraft(draftId, (current) => ({
      ...current,
      call: { ...current.call, label: next },
    }));
  };

  const submit = () => {
    if (invalid || status.starting) {
      return;
    }
    if (isSpeech && speechValue) {
      const edit: SpeechCallEdit = {
        kind: "speech",
        text,
        ...speechValue,
      };
      void generateDraft(draft, name, edit, tabName);
      return;
    }
    const edit: SfxCallEdit = {
      kind: "sfx",
      prompt: text,
      audio_provider: draft.call.audio_provider,
      sfx_model: resolvedSfxModel,
      ...draft.call.parameters,
      takes: Math.min(MAX_TAKES, Math.max(1, draft.takes)),
    };
    void generateDraft(draft, name, edit, tabName);
  };

  return (
    <li
      data-draft={draftId}
      data-fixed=""
      onKeyDown={(event) => {
        if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
          event.preventDefault();
          submit();
        }
      }}
      className="flex flex-col overflow-hidden rounded-lg border border-line-control bg-panel"
    >
      <header className="flex h-8 shrink-0 items-center gap-2 border-b border-line bg-field/60 pr-1.5 pl-3">
        <Icon
          name={isSpeech ? "microphone" : "waveform"}
          className="text-accent-ink"
        />
        <span className="min-w-0 flex-1 truncate text-label text-ink">
          {isSpeech ? "Speech" : "Sound effect"}
        </span>
        <Tooltip content="Discard form">
          <Button
            size="sm"
            icon
            aria-label={`Close ${isSpeech ? "speech" : "sound effect"} form`}
            disabled={status.starting}
            onClick={() => removeDraft(draftId)}
            className="text-ink-muted hover:text-ink"
          >
            <Icon name="close" />
          </Button>
        </Tooltip>
      </header>
      <div className="grid @lg:grid-cols-[1fr_19rem]">
        <div className="flex min-w-0 flex-col gap-2.5 p-3">
          {isSpeech && speechValue ? (
            <TranscriptEditor
              id={textFieldId}
              label="Transcript"
              subtitle={name || "New speech"}
              value={text}
              onChange={changeText}
              takes={speechValue.takes}
              voicePrice={pickedVoice?.price ?? 1}
            />
          ) : (
            <div className="flex flex-col gap-1">
              <label htmlFor={textFieldId} className="text-label text-ink">
                Prompt
              </label>
              <Textarea
                id={textFieldId}
                value={text}
                maxLength={elevenSfx ? MAX_PROMPT_CHARACTERS : undefined}
                placeholder="Describe the sound effect"
                onChange={(event) => changeText(event.target.value)}
                className="field-sizing-content max-h-60 min-h-24 resize-none"
              />
              <span
                className={`self-end mono-annotation ${tooLong ? "text-danger" : "text-ink-muted"}`}
              >
                {text.length}
                {elevenSfx && ` / ${MAX_PROMPT_CHARACTERS}`}
              </span>
            </div>
          )}
          <div className="grid grid-cols-[3.5rem_minmax(0,1fr)] items-center gap-2">
            <label htmlFor={nameFieldId} className="text-label text-ink-muted">
              Name
            </label>
            <Input
              id={nameFieldId}
              value={name}
              onChange={(event) => changeName(event.target.value)}
              placeholder={isSpeech ? "speech/line" : "sound-name"}
              className="mono-value"
            />
          </div>
          {noKey && <MissingKeyNotice />}
          {status.error && (
            <Notice onDismiss={() => clearDraftError(draftId)}>
              {status.error}
            </Notice>
          )}
        </div>
        <div className="flex flex-col gap-1.5 border-t border-line bg-canvas p-3 @lg:border-t-0 @lg:border-l">
          {isSpeech && speechValue ? (
            <SpeechRows
              value={speechValue}
              onChange={(change) => {
                updateDraft(draftId, (current) =>
                  applySpeechChange(current, change),
                );
                rememberSpeechPicks(change);
              }}
            />
          ) : (
            <>
              <ParameterRow label="Model">
                <Select
                  label="Sound model"
                  value={sfxModel}
                  items={[
                    { value: "chatgpt", label: CHATGPT_SOUND },
                    ...(sfx?.models ?? ["eleven_text_to_sound_v3"]).map(
                      (id) => ({
                        value: id,
                        label: soundModelLabel(id),
                      }),
                    ),
                  ]}
                  onChange={(value) => {
                    const nextModel = sfx?.models.find((id) => id === value);
                    const provider =
                      value === "chatgpt" ? "chatgpt" : "elevenlabs";
                    updateDraft(draftId, (current) => ({
                      ...current,
                      call: {
                        ...current.call,
                        audio_provider: provider,
                        model:
                          provider === "elevenlabs"
                            ? (nextModel ?? value)
                            : null,
                        parameters: {
                          ...current.call.parameters,
                          duration_seconds: durationFor(
                            provider,
                            current.call.parameters.duration_seconds,
                          ),
                          prompt_influence:
                            provider === "elevenlabs"
                              ? current.call.parameters.prompt_influence
                              : null,
                        },
                      },
                    }));
                  }}
                />
              </ParameterRow>
              <SoundParameters
                provider={draft.call.audio_provider}
                value={draft.call.parameters}
                onChange={(change) =>
                  updateDraft(draftId, (current) => ({
                    ...current,
                    call: {
                      ...current.call,
                      parameters: { ...current.call.parameters, ...change },
                    },
                  }))
                }
              />
              <ParameterRow label="Takes">
                <Segmented
                  label="Takes"
                  size="sm"
                  value={`${Math.min(MAX_TAKES, Math.max(1, draft.takes))}`}
                  onChange={(takes) =>
                    updateDraft(draftId, (current) => ({
                      ...current,
                      takes: Number(takes),
                    }))
                  }
                  options={TAKES.map((takes) => ({
                    value: takes,
                    label: takes,
                  }))}
                />
              </ParameterRow>
            </>
          )}
        </div>
      </div>
      <footer className="flex items-center justify-end gap-2 border-t border-line bg-panel px-3 py-2">
        <Tooltip
          content={
            noKey
              ? "Add an ElevenLabs API key first"
              : missingVoice
                ? "Pick a voice first"
                : !text.trim()
                  ? isSpeech
                    ? "Enter a transcript"
                    : "Enter a prompt"
                  : !name.trim()
                    ? "Enter a name"
                    : "Generate directly without an agent"
          }
          keys={invalid ? undefined : "Ctrl+Enter"}
          side="top"
        >
          <span>
            <Button
              variant="primary"
              disabled={invalid || status.starting}
              aria-busy={status.starting}
              onClick={submit}
            >
              {status.starting && <LoadingMark />}
              {status.starting ? "Starting" : "Generate"}
            </Button>
          </span>
        </Tooltip>
      </footer>
    </li>
  );
}
