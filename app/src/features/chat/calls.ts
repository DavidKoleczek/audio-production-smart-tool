import type {
  AudioCall,
  SfxModels,
  SfxParameters,
  SpeechBackground,
  SpeechFilter,
  SpeechRoom,
} from "@/connection/api";
import { languageLabel } from "@/features/speech/languages";
import {
  effectsSummary,
  normalizeEffect,
  SPEECH_DEFAULTS,
  speechFormatLabel,
  speechFormatValue,
  voiceShortName,
  type SpeechSettingsValue,
} from "@/features/speech/speech";
import { creditsLabel, secondsLabel } from "@/lib/format";
import { splitName } from "@/lib/paths";

export const MAX_TAKES = 4;
export const MAX_PROMPT_CHARACTERS = 450;

export const DURATIONS = {
  elevenlabs: { min: 0.5, max: 30, step: 0.5, start: 2 },
  chatgpt: { min: 0.1, max: 180, step: 0.1, start: 5 },
};

export const CHATGPT_SOUND = "ChatGPT Sound";
const SOUND_MODELS: Record<SfxModels["default"], string> = {
  eleven_text_to_sound_v3: "Eleven Text to Sound v3",
};

/** What an ElevenLabs sound model is called, by its id; the id itself for one not known here. */
export function soundModelLabel(model: string): string {
  return SOUND_MODELS[model as SfxModels["default"]] ?? model;
}

/** Keep a duration across model changes when the new provider accepts it. */
export function durationFor(
  provider: AudioCall["audio_provider"],
  seconds: number | null,
): number | null {
  if (seconds === null) {
    return null;
  }
  const range = DURATIONS[provider];
  if (seconds < range.min || seconds > range.max) {
    return null;
  }
  if (provider === "chatgpt") {
    return Math.round(seconds * 10) / 10;
  }
  return seconds;
}

/** The sound a call makes, by the name it is saved under. */
export function callName(call: AudioCall): string {
  return (
    call.label ?? call.node_id ?? (call.kind === "speech" ? "Speech" : "Sound")
  );
}

/** The audio files saved from a call's takes. */
export function callFiles(call: AudioCall): string[] {
  return call.takes.flatMap((take) => take.files);
}

/** What the tool makes a call's sound again by: its name, or that of a file of it. None when it has neither. */
export function soundName(call: AudioCall): string | null {
  const [file] = callFiles(call);
  return call.label ?? (file ? splitName(file)[0] : null);
}

/** The last call that made an audio file; none for one no call of the workspace made. */
export function callThatMade(
  calls: AudioCall[],
  name: string,
): AudioCall | null {
  return calls.findLast((call) => callFiles(call).includes(name)) ?? null;
}

/** What a call cost, from its takes; none when none says. */
export function callCredits(call: AudioCall): number | null {
  const costs = call.takes.flatMap((take) =>
    take.credits === null ? [] : [take.credits],
  );
  return costs.length > 0 ? costs.reduce((sum, cost) => sum + cost, 0) : null;
}

/** What a call set and cost, as its card lists it. The length asked for is left out once the takes have their own. */
export function callFacts(call: AudioCall): string[] {
  const credits = callCredits(call);
  if (call.kind === "speech" && call.speech) {
    const facts: string[] = [voiceShortName(call.speech.voice)];
    if (call.speech.output_format !== SPEECH_DEFAULTS.output_format) {
      facts.push(speechFormatLabel(call.speech.output_format));
    }
    if (call.speech.language) {
      facts.push(languageLabel(call.speech.language));
    }
    const effects = effectsSummary(call.speech);
    if (effects) {
      facts.push(effects);
    }
    if (credits !== null) {
      facts.push(creditsLabel(credits));
    }
    return facts;
  }
  const { duration_seconds, prompt_influence, loop } = call.parameters;
  const facts: string[] = call.audio_provider === "chatgpt" ? ["ChatGPT"] : [];
  if (
    duration_seconds !== null &&
    call.takes.every((take) => take.duration_seconds === null)
  ) {
    facts.push(secondsLabel(duration_seconds));
  }
  if (prompt_influence !== null) {
    facts.push(`influence ${prompt_influence}`);
  }
  if (loop) {
    facts.push("loop");
  }
  if (credits !== null) {
    facts.push(creditsLabel(credits));
  }
  return facts;
}

/** What a sound effect call's dialog lets the person change before the sound is made again. */
export type SfxCallEdit = SfxParameters & {
  kind: "sfx";
  prompt: string;
  takes: number;
  audio_provider: AudioCall["audio_provider"];
  sfx_model: SfxModels["default"] | null;
};

/** What a speech call's dialog lets the person change before the speech is made again. */
export type SpeechCallEdit = SpeechSettingsValue & {
  kind: "speech";
  text: string;
};

export type CallEdit = SfxCallEdit | SpeechCallEdit;

/** A call as its dialog starts from it. */
export function editOf(call: AudioCall): CallEdit {
  const takes = Math.min(MAX_TAKES, Math.max(1, call.takes.length));
  if (call.kind === "speech") {
    const speech = call.speech;
    const room = normalizeEffect(speech?.room) as SpeechRoom | null;
    return {
      kind: "speech",
      text: call.prompt ?? "",
      voice_id: speech?.voice_id ?? null,
      voice: speech?.voice ?? null,
      stability: speech?.stability ?? SPEECH_DEFAULTS.stability,
      similarity: speech?.similarity ?? SPEECH_DEFAULTS.similarity,
      clone_strength: speech?.clone_strength ?? null,
      language: speech?.language ?? null,
      output_format: speechFormatValue(speech?.output_format),
      filter: normalizeEffect(speech?.filter) as SpeechFilter | null,
      room,
      echo: room ? (speech?.echo ?? SPEECH_DEFAULTS.echo) : null,
      background: normalizeEffect(
        speech?.background,
      ) as SpeechBackground | null,
      distance: speech?.distance ?? SPEECH_DEFAULTS.distance,
      position: speech?.position ?? SPEECH_DEFAULTS.position,
      takes,
    };
  }
  return {
    kind: "sfx",
    prompt: call.prompt ?? "",
    audio_provider: call.audio_provider,
    sfx_model: null,
    ...call.parameters,
    takes,
  };
}

/**
 * An edited sound effect call as a message for the agent to make. It names the sound, so the agent makes that one
 * again and it keeps the takes it has.
 */
export function callMessage(call: AudioCall, edit: SfxCallEdit): string {
  const sound = call.label
    ? `the sound "${call.label}"`
    : `the sound of the node ${call.node_id}`;
  const { duration_seconds: duration, prompt_influence: influence } = edit;
  return [
    `Make ${sound} again with exactly this prompt and these parameters:`,
    `Sound model: ${edit.sfx_model ? soundModelLabel(edit.sfx_model) : CHATGPT_SOUND}`,
    `Prompt: ${edit.prompt.trim()}`,
    `Duration: ${duration === null ? "your choice" : duration === 1 ? "1 second" : `${duration} seconds`}`,
    ...(edit.audio_provider === "elevenlabs"
      ? [`Prompt influence: ${influence ?? "your choice"}`]
      : []),
    `Loop: ${edit.loop === null ? "your choice" : edit.loop ? "yes" : "no"}`,
    `Takes: ${edit.takes}`,
  ].join("\n");
}

/** An edited speech call as a message for the agent (its words go into the chat's Transcript box). */
export function speechCallMessage(
  call: AudioCall,
  edit: SpeechCallEdit,
): string {
  const target = call.label ? `the speech "${call.label}"` : "this speech";
  const lines = [
    `Make ${target} again using the transcript and these settings:`,
  ];
  if (edit.voice) {
    lines.push(`Voice: ${edit.voice}`);
  }
  lines.push(
    `Stability: ${edit.stability ?? SPEECH_DEFAULTS.stability}`,
    `Similarity: ${edit.similarity ?? SPEECH_DEFAULTS.similarity}`,
  );
  if (edit.clone_strength !== null) {
    lines.push(`Clone strength: ${edit.clone_strength}`);
  }
  if (edit.language) {
    lines.push(`Language: ${languageLabel(edit.language)} (${edit.language})`);
  }
  lines.push(`Format: ${speechFormatLabel(edit.output_format)}`);
  const effects = effectsSummary(edit);
  if (effects) {
    lines.push(`Effects: ${effects}`);
  }
  lines.push(`Takes: ${edit.takes}`);
  return lines.join("\n");
}
