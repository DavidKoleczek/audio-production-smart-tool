import { useEffect, useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { DialogFooter } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/field";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import type { SfxCall } from "@/connection/api";
import { loadOffered, useOffered } from "@/features/chat/agents";
import type { SoundSettings } from "@/features/chat/chat";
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
  type CallEdit,
} from "@/features/chat/calls";
import { ElevenLabsLink } from "@/features/chat/ElevenLabsLink";
import { dropEdit, keepEdit, keptEdit } from "@/features/chat/generating";
import { ParameterRow, SoundParameters } from "@/features/chat/SoundParameters";
import { creditsLabel, secondsLabel } from "@/lib/format";
import { between, timeOfDay } from "@/lib/time";

const TAKES = Array.from({ length: MAX_TAKES }, (_, index) => `${index + 1}`);

/**
 * A call's prompt and parameters, to change before the sound is made again, and what is recorded of the call. Generate
 * makes it at once with no agent, and Insert into chat writes the call as changed into the message box, for the agent
 * to make.
 */
export function SfxCallEditor({
  call,
  onClose,
  onInsert,
  onGenerate,
}: {
  call: SfxCall;
  onClose: () => void;
  /** Write the message, whose sounds are made with `settings`. */
  onInsert: (message: string, settings: SoundSettings) => void;
  /** Make the sound as changed. Resolves once it shows that it is being made, or cannot be. */
  onGenerate: (edit: CallEdit) => Promise<void>;
}) {
  const field = useId();
  const { sfx } = useOffered();
  useEffect(() => {
    void loadOffered();
  }, []);
  const [draft, showEdit] = useState<CallEdit>(() => keptEdit(call));
  const eleven = draft.audio_provider === "elevenlabs";
  const original =
    call.audio_provider === "chatgpt"
      ? CHATGPT_SOUND
      : call.model && soundModelLabel(call.model);
  const model = eleven
    ? (draft.sfx_model ?? call.model ?? sfx?.default)
    : "chatgpt";
  const edit: CallEdit = {
    ...draft,
    sfx_model: eleven ? (sfx?.models.find((id) => id === model) ?? null) : null,
  };
  const setEdit = (next: CallEdit) => {
    keepEdit(call, next);
    showEdit(next);
  };
  const [starting, setStarting] = useState(false);
  const credits = callCredits(call);
  const { prompt, ...settings } = edit;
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
            <h3 className="mt-3 mb-1 text-label">Record</h3>
            <dl className="grid grid-cols-[auto_1fr] items-baseline gap-x-3 gap-y-1">
              {(
                [
                  [
                    call.audio_provider === "elevenlabs" ? "node" : "sound",
                    callName(call),
                  ],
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
                  <dt className="mono-annotation text-ink-muted">
                    take {index + 1}
                  </dt>
                  <dd className="mono-value wrap-break-word">
                    {take.files.join(", ") ||
                      (take.deleted ? "deleted" : take.status)}
                    {take.duration_seconds !== null &&
                      ` (${secondsLabel(take.duration_seconds)})`}
                  </dd>
                </div>
              ))}
            </dl>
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
          onClick={() => onInsert(callMessage(call, edit), settings)}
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
