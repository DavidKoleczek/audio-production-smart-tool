import { useEffect, useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { DialogFooter } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/field";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import type { AudioCall } from "@/connection/api";
import { loadOffered, useOffered } from "@/features/chat/agents";
import {
  callCredits,
  callMessage,
  callName,
  CHATGPT_SOUND,
  durationFor,
  MAX_PROMPT_CHARACTERS,
  MAX_TAKES,
  soundModelLabel,
  soundName,
  speechCallMessage,
  type CallEdit,
  type SfxCallEdit,
  type SpeechCallEdit,
} from "@/features/chat/calls";
import type { InsertedSound } from "@/features/chat/chat";
import { ElevenLabsLink } from "@/features/chat/ElevenLabsLink";
import { dropEdit, keepEdit, keptEdit } from "@/features/chat/generating";
import { ParameterRow, SoundParameters } from "@/features/chat/SoundParameters";
import {
  refreshElevenLabsKey,
  useElevenLabsKey,
} from "@/features/settings/elevenlabs-key";
import { MissingKeyNotice } from "@/features/settings/KeyDialog";
import { MAX_SPEECH_CHARACTERS } from "@/features/speech/speech";
import { SpeechRows } from "@/features/speech/SpeechSettings";
import { TranscriptEditor } from "@/features/speech/TranscriptEditor";
import { useVoices } from "@/features/speech/voices";
import { creditsLabel, secondsLabel } from "@/lib/format";
import { between, timeOfDay } from "@/lib/time";

const TAKES = Array.from({ length: MAX_TAKES }, (_, index) => `${index + 1}`);

function RecordSection({ call }: { call: AudioCall }) {
  const credits = callCredits(call);
  const original =
    call.kind === "speech"
      ? call.model
      : call.audio_provider === "chatgpt"
        ? CHATGPT_SOUND
        : call.model && soundModelLabel(call.model);
  return (
    <>
      <h3 className="mt-3 mb-1 text-label">Record</h3>
      <dl className="grid grid-cols-[auto_1fr] items-baseline gap-x-3 gap-y-1">
        {(
          [
            [
              call.kind === "speech"
                ? "speech"
                : call.audio_provider === "elevenlabs"
                  ? "node"
                  : "sound",
              callName(call),
            ],
            ["voice", call.speech?.voice ?? null],
            ["model", original],
            ["run at", timeOfDay(call.time)],
            ["took", call.finished && between(call.time, call.finished)],
            ["cost", credits === null ? null : creditsLabel(credits)],
          ] as const
        ).map(
          ([name, value]) =>
            value && (
              <div key={name} className="contents">
                <dt className="mono-annotation text-ink-muted">{name}</dt>
                <dd className="mono-value wrap-break-word">{value}</dd>
              </div>
            ),
        )}
        {call.takes.map((take, index) => (
          <div key={take.generation_id} className="contents">
            <dt className="mono-annotation text-ink-muted">take {index + 1}</dt>
            <dd className="mono-value wrap-break-word">
              {take.files.join(", ") ||
                (take.deleted ? "deleted" : take.status)}
              {take.duration_seconds !== null &&
                ` (${secondsLabel(take.duration_seconds)})`}
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}

function SpeechCallBody({
  call,
  edit,
  setEdit,
  onClose,
  onInsert,
  onGenerate,
}: {
  call: AudioCall;
  edit: SpeechCallEdit;
  setEdit: (next: SpeechCallEdit) => void;
  onClose: () => void;
  onInsert: (inserted: InsertedSound) => void;
  onGenerate: (edit: CallEdit) => Promise<void>;
}) {
  const field = useId();
  const { status: keyStatus } = useElevenLabsKey();
  const { voices } = useVoices();
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    void refreshElevenLabsKey();
  }, []);

  const voice = voices?.find((each) => each.id === edit.voice_id) ?? null;
  const noKey = keyStatus?.source === null;
  const tooLong = edit.text.length > MAX_SPEECH_CHARACTERS;
  const hasVoice = Boolean(edit.voice_id || edit.voice);
  const invalid = !edit.text.trim() || tooLong || !hasVoice;
  const { kind: _, text, ...speechSettings } = edit;
  void _;

  return (
    <>
      <div className="@container min-h-0 flex-1 overflow-y-auto">
        <div className="grid @lg:grid-cols-[1fr_20rem]">
          <div className="flex min-w-0 flex-col gap-2 px-5 pt-4 pb-5">
            <TranscriptEditor
              id={field}
              label="Transcript"
              subtitle={callName(call)}
              value={edit.text}
              onChange={(next) => setEdit({ ...edit, text: next })}
              takes={edit.takes}
              voicePrice={voice?.price ?? 1}
            />
            {noKey && <MissingKeyNotice />}
            {call.error && (
              <p className="wrap-break-word text-danger">{call.error}</p>
            )}
          </div>
          <div className="flex flex-col gap-1.5 bg-canvas py-4 pr-5 pl-4">
            <h3 className="mb-1 text-label">Settings</h3>
            <SpeechRows
              value={edit}
              onChange={(change) => setEdit({ ...edit, ...change })}
            />
            <RecordSection call={call} />
          </div>
        </div>
      </div>
      <DialogFooter>
        <span className="flex-1" />
        <Button
          variant="secondary"
          onClick={() => {
            dropEdit(call);
            onClose();
          }}
        >
          Close
        </Button>
        <Button
          variant="secondary"
          disabled={!text.trim() || tooLong}
          onClick={() =>
            onInsert({
              kind: "speech",
              message: speechCallMessage(call, edit),
              transcript: text.trim(),
              settings: speechSettings,
            })
          }
        >
          Insert into chat
        </Button>
        <Button
          variant="primary"
          disabled={invalid || noKey || soundName(call) === null || starting}
          aria-busy={starting}
          onClick={() => {
            setStarting(true);
            void onGenerate(edit).finally(() => setStarting(false));
          }}
        >
          {starting && <LoadingMark />}
          Generate
        </Button>
      </DialogFooter>
    </>
  );
}

function SfxCallBody({
  call,
  draft,
  setEdit,
  onClose,
  onInsert,
  onGenerate,
}: {
  call: AudioCall;
  draft: SfxCallEdit;
  setEdit: (next: SfxCallEdit) => void;
  onClose: () => void;
  onInsert: (inserted: InsertedSound) => void;
  onGenerate: (edit: CallEdit) => Promise<void>;
}) {
  const field = useId();
  const { sfx } = useOffered();
  useEffect(() => {
    void loadOffered();
  }, []);
  const eleven = draft.audio_provider === "elevenlabs";
  const model = eleven
    ? (draft.sfx_model ?? call.model ?? sfx?.default)
    : "chatgpt";
  const edit: SfxCallEdit = {
    ...draft,
    sfx_model: eleven ? (sfx?.models.find((id) => id === model) ?? null) : null,
  };
  const [starting, setStarting] = useState(false);
  const { kind: _, prompt, ...settings } = edit;
  void _;
  const tooLong = eleven && prompt.length > MAX_PROMPT_CHARACTERS;
  const invalid =
    !prompt.trim() || tooLong || (eleven && edit.sfx_model === null);
  const chooseModel = (value: string) => {
    const next = sfx?.models.find((id) => id === value);
    const provider = next ? "elevenlabs" : "chatgpt";
    setEdit({
      ...edit,
      audio_provider: provider,
      sfx_model: next ?? null,
      duration_seconds: durationFor(provider, edit.duration_seconds),
      prompt_influence: next
        ? (edit.prompt_influence ?? call.parameters.prompt_influence)
        : null,
    });
  };
  return (
    <>
      <div className="@container min-h-0 flex-1 overflow-y-auto">
        <div className="grid @lg:grid-cols-[1fr_20rem]">
          <div className="flex min-w-0 flex-col gap-2 px-5 pt-4 pb-5">
            <label htmlFor={field} className="text-label">
              Prompt
            </label>
            <Textarea
              id={field}
              value={edit.prompt}
              maxLength={eleven ? MAX_PROMPT_CHARACTERS : undefined}
              onChange={(event) =>
                setEdit({ ...edit, prompt: event.target.value })
              }
              className="field-sizing-content max-h-80 min-h-32 resize-none"
            />
            <span
              className={`self-end mono-annotation ${tooLong ? "text-danger" : "text-ink-muted"}`}
            >
              {edit.prompt.length}
              {eleven && ` / ${MAX_PROMPT_CHARACTERS}`}
            </span>
            {call.error && (
              <p className="wrap-break-word text-danger">{call.error}</p>
            )}
          </div>
          <div className="flex flex-col gap-1.5 bg-canvas py-4 pr-5 pl-4">
            <h3 className="mb-1 text-label">Parameters</h3>
            <ParameterRow label="Model">
              <Select
                label="Sound model"
                value={model ?? ""}
                items={[
                  { value: "chatgpt", label: CHATGPT_SOUND },
                  ...(sfx?.models ?? []).map((id) => ({
                    value: id,
                    label: soundModelLabel(id),
                  })),
                  ...(eleven && model && !edit.sfx_model
                    ? [
                        {
                          value: model,
                          label: soundModelLabel(model),
                          disabled: "Unavailable",
                        },
                      ]
                    : []),
                ]}
                onChange={chooseModel}
              />
            </ParameterRow>
            <SoundParameters
              provider={edit.audio_provider}
              value={edit}
              onChange={(change) => setEdit({ ...edit, ...change })}
            />
            <ParameterRow label="Takes">
              <Segmented
                label="Takes"
                size="sm"
                value={`${edit.takes}`}
                onChange={(takes) => setEdit({ ...edit, takes: Number(takes) })}
                options={TAKES.map((takes) => ({ value: takes, label: takes }))}
              />
            </ParameterRow>
            <RecordSection call={call} />
          </div>
        </div>
      </div>
      <DialogFooter>
        {call.node_url && <ElevenLabsLink url={call.node_url} />}
        <span className="flex-1" />
        <Button
          variant="secondary"
          onClick={() => {
            dropEdit(call);
            onClose();
          }}
        >
          Close
        </Button>
        <Button
          variant="secondary"
          disabled={invalid}
          onClick={() =>
            onInsert({
              kind: "sfx",
              message: callMessage(call, edit),
              settings,
            })
          }
        >
          Insert into chat
        </Button>
        <Button
          variant="primary"
          disabled={invalid || soundName(call) === null || starting}
          aria-busy={starting}
          onClick={() => {
            setStarting(true);
            void onGenerate(edit).finally(() => setStarting(false));
          }}
        >
          {starting && <LoadingMark />}
          Generate
        </Button>
      </DialogFooter>
    </>
  );
}

/**
 * A call's prompt or transcript and parameters, to change before the sound is made again, and what is recorded of the
 * call. Generate makes it at once with no agent, and Insert into chat writes the call as changed into the chat.
 */
export function AudioCallEditor({
  call,
  onClose,
  onInsert,
  onGenerate,
}: {
  call: AudioCall;
  onClose: () => void;
  onInsert: (inserted: InsertedSound) => void;
  /** Make the sound as changed. Resolves once it shows that it is being made, or cannot be. */
  onGenerate: (edit: CallEdit) => Promise<void>;
}) {
  const [draft, showEdit] = useState<CallEdit>(() => keptEdit(call));
  const setEdit = (next: CallEdit) => {
    keepEdit(call, next);
    showEdit(next);
  };
  if (draft.kind === "speech") {
    return (
      <SpeechCallBody
        call={call}
        edit={draft}
        setEdit={setEdit}
        onClose={onClose}
        onInsert={onInsert}
        onGenerate={onGenerate}
      />
    );
  }
  return (
    <SfxCallBody
      call={call}
      draft={draft}
      setEdit={setEdit}
      onClose={onClose}
      onInsert={onInsert}
      onGenerate={onGenerate}
    />
  );
}
