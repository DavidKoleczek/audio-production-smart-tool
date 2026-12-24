import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Segmented } from "@/components/ui/segmented";
import { ValueField } from "@/components/ui/value-field";
import type { AppSfxPicks, SfxParameters } from "@/connection/api";
import { DURATIONS } from "@/features/chat/calls";

const INFLUENCE = { min: 0, max: 1, step: 0.05, start: 0.3 };

/** One thing a sound is made with: its name, then what picks it. */
export function ParameterRow({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="grid min-h-7 grid-cols-[5rem_minmax(0,1fr)] items-center gap-2">
      <span className="text-label text-ink-muted">{label}</span>
      <div className="flex min-w-0 items-center gap-1.5">{children}</div>
    </div>
  );
}

/** A number that is left to the agent until it is set. */
function Optional({
  label,
  measure,
  value,
  onChange,
  range,
}: {
  label: string;
  /** What the number counts, which the field says beside it. */
  measure: string;
  value: number | null;
  onChange: (value: number | null) => void;
  range: { min: number; max: number; step: number; start: number };
}) {
  return (
    <ParameterRow label={label}>
      {value === null ? (
        <Button
          variant="secondary"
          aria-label={`${label}: Auto`}
          title={`Set the ${label.toLowerCase()}`}
          onClick={() => onChange(range.start)}
          className="flex-1 justify-start px-2 text-ink-muted"
        >
          Auto
        </Button>
      ) : (
        <>
          <ValueField
            label={measure}
            value={value}
            onChange={onChange}
            min={range.min}
            max={range.max}
            step={range.step}
            className="flex-1"
          />
          <Button
            size="sm"
            icon
            aria-label={`Leave the ${label.toLowerCase()} to the agent`}
            title="Back to Auto"
            onClick={() => onChange(null)}
          >
            <Icon name="close" />
          </Button>
        </>
      )}
    </ParameterRow>
  );
}

/**
 * What a sound effect is made with besides its prompt: how long it is, how closely it follows the prompt, and whether
 * it loops. Auto leaves one to the agent.
 */
export function SoundParameters({
  provider,
  value,
  onChange,
}: {
  provider: AppSfxPicks["audio_provider"];
  value: SfxParameters;
  onChange: (change: Partial<SfxParameters>) => void;
}) {
  return (
    <>
      <Optional
        label="Duration"
        measure="Seconds"
        value={value.duration_seconds}
        onChange={(duration_seconds) => onChange({ duration_seconds })}
        range={DURATIONS[provider]}
      />
      {provider === "elevenlabs" && (
        <Optional
          label="Influence"
          measure="0 to 1"
          value={value.prompt_influence}
          onChange={(prompt_influence) => onChange({ prompt_influence })}
          range={INFLUENCE}
        />
      )}
      <ParameterRow label="Loop">
        <Segmented
          label="Loop"
          size="sm"
          value={value.loop === null ? "auto" : value.loop ? "on" : "off"}
          onChange={(next) =>
            onChange({ loop: next === "auto" ? null : next === "on" })
          }
          options={[
            { value: "auto", label: "Auto" },
            { value: "on", label: "On" },
            { value: "off", label: "Off" },
          ]}
        />
      </ParameterRow>
    </>
  );
}
