import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { ValueField } from "@/components/ui/value-field";
import type { SpeechFormat } from "@/connection/api";
import { MAX_TAKES } from "@/features/chat/calls";
import { ParameterRow } from "@/features/chat/SoundParameters";
import { LanguagePicker } from "@/features/speech/LanguagePicker";
import {
  SPEECH_DEFAULTS,
  SPEECH_FORMATS,
  speechFormatValue,
  type SpeechSettingsValue,
} from "@/features/speech/speech";
import { SpeechEffects } from "@/features/speech/SpeechEffects";
import { VoicePicker } from "@/features/speech/VoicePicker";
import { useVoices } from "@/features/speech/voices";

const TAKES = Array.from({ length: MAX_TAKES }, (_, index) => ({
  value: `${index + 1}`,
  label: `${index + 1}`,
}));

/**
 * Speech parameter rows shared by chat settings, tab forms, and the speech call editor.
 */
export function SpeechRows({
  value,
  onChange,
  allowAutoVoice = false,
  popupSide = "bottom",
}: {
  value: SpeechSettingsValue;
  onChange: (change: Partial<SpeechSettingsValue>) => void;
  /** True in chat so the agent can pick from the user's voices when left on Auto. */
  allowAutoVoice?: boolean;
  popupSide?: "top" | "bottom";
}) {
  const { voices } = useVoices();
  const pickedVoice =
    voices?.find((each) => each.id === value.voice_id) ?? null;
  const showsCloneStrength =
    pickedVoice?.takes_clone_strength === true || value.clone_strength !== null;
  const stability = value.stability ?? SPEECH_DEFAULTS.stability;
  const similarity = value.similarity ?? SPEECH_DEFAULTS.similarity;
  const format = speechFormatValue(value.output_format);

  return (
    <>
      <ParameterRow label="Voice">
        <VoicePicker
          voiceId={value.voice_id}
          voiceName={value.voice}
          allowAuto={allowAutoVoice}
          side={popupSide}
          onChange={(voice) =>
            onChange({
              voice_id: voice?.id ?? null,
              voice: voice?.name ?? null,
              clone_strength:
                voice && !voice.takes_clone_strength
                  ? null
                  : value.clone_strength,
            })
          }
        />
      </ParameterRow>
      <ParameterRow label="Stability">
        <ValueField
          label="Creative - robust"
          value={stability}
          onChange={(next) => onChange({ stability: next })}
          min={0}
          max={1}
          step={0.05}
          className="flex-1"
        />
      </ParameterRow>
      <ParameterRow label="Similarity">
        <ValueField
          label="Low - high"
          value={similarity}
          onChange={(next) => onChange({ similarity: next })}
          min={0}
          max={1}
          step={0.05}
          className="flex-1"
        />
      </ParameterRow>
      {showsCloneStrength && (
        <ParameterRow label="Clone">
          {value.clone_strength === null ? (
            <Button
              variant="secondary"
              aria-label="Clone strength: Auto"
              onClick={() => onChange({ clone_strength: 0.5 })}
              className="flex-1 justify-start px-2 text-ink-muted"
            >
              Auto
            </Button>
          ) : (
            <>
              <ValueField
                label="Low - high"
                value={value.clone_strength}
                onChange={(next) => onChange({ clone_strength: next })}
                min={0}
                max={1}
                step={0.05}
                className="flex-1"
              />
              <Button
                size="sm"
                icon
                aria-label="Reset clone strength to Auto"
                title="Back to Auto"
                onClick={() => onChange({ clone_strength: null })}
              >
                <Icon name="close" />
              </Button>
            </>
          )}
        </ParameterRow>
      )}
      <ParameterRow label="Language">
        <LanguagePicker
          value={value.language}
          side={popupSide}
          onChange={(language) => onChange({ language })}
        />
      </ParameterRow>
      <ParameterRow label="Format">
        <Select<SpeechFormat>
          label="Output format"
          value={format}
          onChange={(output_format) => onChange({ output_format })}
          items={SPEECH_FORMATS.map((each) => ({
            value: each.value,
            label: each.label,
            aside: each.aside,
          }))}
        />
      </ParameterRow>
      <ParameterRow label="Takes">
        <Segmented
          label="Takes"
          size="sm"
          value={`${value.takes}`}
          onChange={(count) => onChange({ takes: Number(count) })}
          options={TAKES}
        />
      </ParameterRow>
      <SpeechEffects value={value} onChange={onChange} />
    </>
  );
}
