import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import type {
  AppSfxPicks,
  SfxFlow,
  SfxModels,
  SoundKind,
} from "@/connection/api";
import { DEFAULT_APP_STATE } from "@/connection/api.gen";
import { durationFor, MAX_TAKES, soundModelLabel } from "@/features/chat/calls";
import { setNewFlow, type SoundSettings } from "@/features/chat/chat";
import { ElevenLabsLink } from "@/features/chat/ElevenLabsLink";
import { ParameterRow, SoundParameters } from "@/features/chat/SoundParameters";
import {
  speechPicksSummary,
  type SpeechSettingsValue,
} from "@/features/speech/speech";
import { SpeechRows } from "@/features/speech/SpeechSettings";
import { useVoices } from "@/features/speech/voices";
import { secondsLabel } from "@/lib/format";

import { cn } from "@/lib/utils";

const TAKES = Array.from({ length: MAX_TAKES }, (_, index) => ({
  value: `${index + 1}`,
  label: `${index + 1}`,
}));
const {
  audio_provider,
  sfx_model,
  duration_seconds,
  prompt_influence,
  loop,
  takes,
} = DEFAULT_APP_STATE.sfx;
const DEFAULT_PICKS: SoundSettings = {
  audio_provider,
  sfx_model,
  duration_seconds,
  prompt_influence,
  loop,
  takes,
};

/** What was picked for the sound effects, in a few words. */
function sfxSummary(picks: AppSfxPicks, newFlow: boolean): string {
  const parts = [
    picks.audio_provider === "chatgpt" ? "ChatGPT" : "ElevenLabs",
    picks.takes === 1 ? "1 take" : `${picks.takes} takes`,
  ];
  if (picks.duration_seconds !== null) {
    parts.push(secondsLabel(picks.duration_seconds));
  }
  if (picks.prompt_influence !== null) {
    parts.push(`influence ${picks.prompt_influence}`);
  }
  if (picks.loop !== null) {
    parts.push(picks.loop ? "loop" : "no loop");
  }
  if (newFlow) {
    parts.push("new flow");
  }
  return parts.join(", ");
}

type SfxPicked = {
  picks: AppSfxPicks;
  onPick: (change: Partial<SoundSettings>) => void;
  /** The models sounds are made with; null until read. */
  sfx: SfxModels | null;
  newFlow: boolean;
  /** The workspace's flow, which a new one would take the place of; null when it has none. */
  flow: SfxFlow | null;
};

/**
 * What the sound effects of a request are made with, which the agent is told as the person's picks: the ElevenLabs
 * model, the parameters, how many takes, and whether to make a new flow. A parameter left on Auto is the agent's
 * choice.
 */
export function SoundRows({ picks, onPick, sfx, newFlow, flow }: SfxPicked) {
  const eleven = picks.audio_provider === "elevenlabs";
  const model =
    sfx?.models.find((each) => each === picks.sfx_model) ?? sfx?.default;
  return (
    <>
      <ParameterRow label="Provider">
        <Segmented<AppSfxPicks["audio_provider"]>
          label="Audio provider"
          size="sm"
          value={picks.audio_provider}
          onChange={(provider) => {
            setNewFlow(false);
            onPick({
              audio_provider: provider,
              sfx_model: null,
              prompt_influence: null,
              duration_seconds: durationFor(provider, picks.duration_seconds),
            });
          }}
          options={[
            { value: "elevenlabs", label: "ElevenLabs" },
            { value: "chatgpt", label: "ChatGPT" },
          ]}
        />
      </ParameterRow>
      {eleven && sfx && model && (
        <ParameterRow label="Sound model">
          <Select
            label="ElevenLabs model"
            value={model}
            onChange={(sfx_model) => onPick({ sfx_model })}
            items={sfx.models.map((each) => ({
              value: each,
              label: soundModelLabel(each),
            }))}
          />
        </ParameterRow>
      )}
      <SoundParameters
        provider={picks.audio_provider}
        value={picks}
        onChange={onPick}
      />
      <ParameterRow label="Takes">
        <Segmented
          label="Takes"
          size="sm"
          value={`${picks.takes}`}
          onChange={(count) => onPick({ takes: Number(count) })}
          options={TAKES}
        />
      </ParameterRow>
      {eleven && flow && (
        <ParameterRow label="Flow">
          <Segmented
            label="Flow"
            size="sm"
            value={newFlow ? "new" : "current"}
            onChange={(next) => setNewFlow(next === "new")}
            options={[
              { value: "current", label: "Current" },
              { value: "new", label: "New" },
            ]}
          />
          <ElevenLabsLink
            url={flow.url}
            label="Open"
            size="sm"
            title={`Open ${flow.name} in ElevenLabs`}
          />
        </ParameterRow>
      )}
    </>
  );
}

/** `SoundRows` or `SpeechRows` for the next message of a chat, behind a button summarizing what is picked. */
export function SoundPicks({
  kind,
  picks,
  onPick,
  speechPicks,
  onPickSpeech,
  sfx,
  newFlow,
  flow,
  disabled = false,
}: SfxPicked & {
  kind: SoundKind;
  speechPicks: SpeechSettingsValue;
  onPickSpeech: (change: Partial<SpeechSettingsValue>) => void;
  disabled?: boolean;
}) {
  const { voices } = useVoices();
  const picked =
    kind === "speech"
      ? speechPicksSummary(speechPicks, voices)
      : sfxSummary(picks, newFlow);
  return (
    <Popover key={disabled ? "disabled" : "enabled"}>
      <PopoverTrigger
        render={
          <Button
            size="sm"
            disabled={disabled}
            aria-label={`${kind === "speech" ? "Speech" : "Sound"} settings: ${picked}`}
            className="min-w-0 shrink"
          />
        }
      >
        <Icon name="sliders" />
        <span
          className={cn(
            "truncate",
            disabled ? "text-ink-faint" : "text-ink-muted",
          )}
        >
          {picked}
        </span>
      </PopoverTrigger>
      <PopoverContent
        side="top"
        align="end"
        label={kind === "speech" ? "Speech settings" : "Sound settings"}
        className="flex max-h-[min(500px,var(--available-height))] w-80 flex-col gap-1.5 overflow-y-auto p-3"
      >
        {kind === "speech" ? (
          <>
            <SpeechRows
              value={speechPicks}
              onChange={onPickSpeech}
              allowAutoVoice
              popupSide="top"
            />
            <Button
              size="sm"
              className="-ml-2 self-start"
              onClick={() => onPickSpeech(DEFAULT_APP_STATE.speech)}
            >
              Reset
            </Button>
          </>
        ) : (
          <>
            <SoundRows
              picks={picks}
              onPick={onPick}
              sfx={sfx}
              newFlow={newFlow}
              flow={flow}
            />
            <Button
              size="sm"
              className="-ml-2 self-start"
              onClick={() => {
                onPick(DEFAULT_PICKS);
                setNewFlow(false);
              }}
            >
              Reset
            </Button>
          </>
        )}
      </PopoverContent>
    </Popover>
  );
}
