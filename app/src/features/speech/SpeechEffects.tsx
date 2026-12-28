import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Select } from "@/components/ui/select";
import { ValueField } from "@/components/ui/value-field";
import type {
  SpeechBackground,
  SpeechFilter,
  SpeechRoom,
} from "@/connection/api";
import { ParameterRow } from "@/features/chat/SoundParameters";
import {
  effectsSummary,
  normalizeEffect,
  SPEECH_BACKGROUNDS,
  SPEECH_DEFAULTS,
  SPEECH_FILTERS,
  SPEECH_ROOMS,
  type SpeechSettingsValue,
} from "@/features/speech/speech";
import { cn } from "@/lib/utils";

type EffectFields = Pick<
  SpeechSettingsValue,
  "filter" | "room" | "echo" | "background" | "distance" | "position"
>;

/**
 * Collapsible speech audio effects section (filter, room + echo, background, distance, stereo position), closed until
 * opened and summarizing active effects in its header row.
 */
export function SpeechEffects({
  value,
  onChange,
  defaultOpen = false,
}: {
  value: EffectFields;
  onChange: (change: Partial<EffectFields>) => void;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const summary = effectsSummary(value);
  const filter = (normalizeEffect(value.filter) ?? "none") as SpeechFilter;
  const room = (normalizeEffect(value.room) ?? "none") as SpeechRoom;
  const background = (normalizeEffect(value.background) ??
    "none") as SpeechBackground;
  const distance = value.distance ?? SPEECH_DEFAULTS.distance;
  const position = value.position ?? SPEECH_DEFAULTS.position;
  const echo = value.echo ?? SPEECH_DEFAULTS.echo;

  return (
    <div className="flex flex-col gap-1.5 pt-0.5">
      <div className="flex h-7 items-center gap-1">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="-ml-1 flex h-full min-w-0 flex-1 cursor-default items-center gap-1 rounded-sm px-1 text-left text-label text-ink-muted hover:bg-hover hover:text-ink focus-visible:focus-ring focus-visible:outline-none"
        >
          <Icon
            name="chevron"
            className={cn(
              "shrink-0 transition-transform",
              !open && "-rotate-90",
            )}
          />
          <span className="shrink-0 text-ink">Effects</span>
          {summary && (
            <span className="min-w-0 truncate pl-1 font-normal text-accent-ink">
              {summary}
            </span>
          )}
        </button>
        {open && summary && (
          <Button
            size="sm"
            onClick={() =>
              onChange({
                filter: null,
                room: null,
                echo: null,
                background: null,
                distance: null,
                position: null,
              })
            }
          >
            Clear
          </Button>
        )}
      </div>
      {open && (
        <div className="flex flex-col gap-1.5 border-l border-line pl-2.5">
          <ParameterRow label="Heard via">
            <Select<SpeechFilter>
              label="Heard through"
              value={filter}
              onChange={(next) =>
                onChange({ filter: next === "none" ? null : next })
              }
              items={SPEECH_FILTERS.map((each) => ({
                value: each.value,
                label: each.label,
              }))}
            />
          </ParameterRow>
          <ParameterRow label="Room">
            <Select<SpeechRoom>
              label="Room"
              value={room}
              onChange={(next) =>
                onChange(
                  next === "none"
                    ? { room: null, echo: null }
                    : { room: next, echo: value.echo ?? SPEECH_DEFAULTS.echo },
                )
              }
              items={SPEECH_ROOMS.map((each) => ({
                value: each.value,
                label: each.label,
              }))}
            />
          </ParameterRow>
          {room !== "none" && (
            <ParameterRow label="Echo">
              <ValueField
                label="0 to 1"
                value={echo}
                onChange={(next) => onChange({ echo: next })}
                min={0}
                max={1}
                step={0.05}
                className="flex-1"
              />
            </ParameterRow>
          )}
          <ParameterRow label="Background">
            <Select<SpeechBackground>
              label="Background"
              value={background}
              onChange={(next) =>
                onChange({ background: next === "none" ? null : next })
              }
              items={SPEECH_BACKGROUNDS.map((each) => ({
                value: each.value,
                label: each.label,
              }))}
            />
          </ParameterRow>
          <ParameterRow label="Distance">
            <ValueField
              label="Close - far"
              value={distance}
              onChange={(next) =>
                onChange({ distance: next === 0 ? null : next })
              }
              min={0}
              max={1}
              step={0.05}
              className="flex-1"
            />
          </ParameterRow>
          <ParameterRow label="Position">
            <ValueField
              label="Left - right"
              value={position}
              onChange={(next) =>
                onChange({ position: next === 0 ? null : next })
              }
              min={-1}
              max={1}
              step={0.05}
              className="flex-1"
            />
          </ParameterRow>
        </div>
      )}
    </div>
  );
}
