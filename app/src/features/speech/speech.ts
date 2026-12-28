import type {
  AppSpeechPicks,
  SoundKind,
  Speech,
  SpeechBackground,
  SpeechFilter,
  SpeechFormat,
  SpeechRoom,
  Voice,
} from "@/connection/api";
import { languageLabel } from "@/features/speech/languages";

export const SPEECH_MODEL = "eleven_v4";
export const MAX_SPEECH_CHARACTERS = 100_000;
// Approximate Eleven v4 character billing rate, used for form estimates.
export const CREDITS_PER_CHARACTER = 0.45;
export const MY_VOICES_URL = "https://elevenlabs.io/app/voice-lab";

export const SPEECH_DEFAULTS = {
  stability: 0.5,
  similarity: 0.75,
  output_format: "mp3_44100_192" as SpeechFormat,
  echo: 1,
  distance: 0,
  position: 0,
};

export const SPEECH_FORMATS: readonly {
  value: SpeechFormat;
  label: string;
  aside: string;
}[] = [
  { value: "mp3_44100_192", label: "MP3", aside: "192 kbps" },
  { value: "wav_48000", label: "WAV", aside: "48 kHz" },
  { value: "opus_48000_192", label: "Opus", aside: "192 kbps" },
  { value: "mp3_44100_128", label: "MP3 (128)", aside: "128 kbps" },
];

export const SPEECH_FILTERS: readonly {
  value: SpeechFilter;
  label: string;
}[] = [
  { value: "none", label: "Nothing" },
  { value: "phone", label: "Phone" },
  { value: "low_quality_phone", label: "Low quality phone" },
  { value: "bright_phone", label: "Bright phone" },
  { value: "old_radio", label: "Old radio" },
  { value: "cheap_microphone", label: "Cheap microphone" },
  { value: "robot", label: "Robot" },
];

export const SPEECH_ROOMS: readonly { value: SpeechRoom; label: string }[] = [
  { value: "none", label: "None" },
  { value: "small_room", label: "Small room" },
  { value: "big_room", label: "Big room" },
  { value: "hall", label: "Hall" },
  { value: "tunnel", label: "Tunnel" },
  { value: "street", label: "Street" },
  { value: "valley", label: "Valley" },
  { value: "forest", label: "Forest" },
];

export const SPEECH_BACKGROUNDS: readonly {
  value: SpeechBackground;
  label: string;
}[] = [
  { value: "none", label: "None" },
  { value: "cafe", label: "Cafe" },
  { value: "call_center", label: "Call center" },
  { value: "city", label: "City" },
  { value: "keyboard", label: "Keyboard" },
];

/** The unified speech settings shape edited in chat, tab forms, and call editors. */
export type SpeechSettingsValue = {
  voice_id: string | null;
  voice: string | null;
  stability: number | null;
  similarity: number | null;
  clone_strength: number | null;
  language: string | null;
  output_format: SpeechFormat | null;
  filter: SpeechFilter | null;
  room: SpeechRoom | null;
  echo: number | null;
  background: SpeechBackground | null;
  distance: number | null;
  position: number | null;
  takes: number;
};

const FORMAT_LABELS = new Map<string, string>(
  SPEECH_FORMATS.map(({ value, label }) => [value, label]),
);
const FILTER_LABELS = new Map<string, string>(
  SPEECH_FILTERS.map(({ value, label }) => [value, label]),
);
const ROOM_LABELS = new Map<string, string>(
  SPEECH_ROOMS.map(({ value, label }) => [value, label]),
);
const BACKGROUND_LABELS = new Map<string, string>(
  SPEECH_BACKGROUNDS.map(({ value, label }) => [value, label]),
);

export function speechFormatLabel(format: string | null | undefined): string {
  if (!format) {
    return "MP3";
  }
  return FORMAT_LABELS.get(format) ?? format;
}

export function speechFormatValue(
  format: string | null | undefined,
): SpeechFormat {
  if (format && FORMAT_LABELS.has(format)) {
    return format as SpeechFormat;
  }
  return SPEECH_DEFAULTS.output_format;
}

export function normalizeEffect<T extends string>(
  value: T | null | undefined,
): Exclude<T, "none"> | null {
  if (!value || value === "none") {
    return null;
  }
  return value as Exclude<T, "none">;
}

/** Short display name of a library voice, keeping the part before " - ". */
export function voiceShortName(name: string): string {
  const dash = name.indexOf(" - ");
  return dash > 0 ? name.slice(0, dash) : name;
}

export function filterLabel(filter: string | null | undefined): string | null {
  const clean = normalizeEffect(filter);
  return clean ? (FILTER_LABELS.get(clean) ?? clean) : null;
}

export function roomLabel(room: string | null | undefined): string | null {
  const clean = normalizeEffect(room);
  return clean ? (ROOM_LABELS.get(clean) ?? clean) : null;
}

export function backgroundLabel(
  background: string | null | undefined,
): string | null {
  const clean = normalizeEffect(background);
  return clean ? (BACKGROUND_LABELS.get(clean) ?? clean) : null;
}

type EffectsLike = {
  filter: string | null;
  room: string | null;
  echo: number | null;
  background: string | null;
  distance: number | null;
  position: number | null;
};

/** Short summary of active speech effects, such as "Old radio, Hall"; null when none are on. */
export function effectsSummary(effects: EffectsLike): string | null {
  const parts: string[] = [];
  const heard = filterLabel(effects.filter);
  if (heard) {
    parts.push(heard);
  }
  const room = roomLabel(effects.room);
  if (room) {
    parts.push(room);
  }
  const bg = backgroundLabel(effects.background);
  if (bg) {
    parts.push(bg);
  }
  if ((effects.distance ?? 0) > 0) {
    parts.push(`distance ${effects.distance}`);
  }
  if ((effects.position ?? 0) !== 0) {
    const pos = effects.position ?? 0;
    parts.push(pos < 0 ? `left ${Math.abs(pos)}` : `right ${pos}`);
  }
  return parts.length > 0 ? parts.join(", ") : null;
}

/** Whether any speech effect is turned on. */
export function hasEffects(effects: EffectsLike): boolean {
  return effectsSummary(effects) !== null;
}

/** Short summary of chat speech picks for the settings popover trigger. */
export function speechPicksSummary(
  picks: AppSpeechPicks,
  voices: Voice[] | null,
): string {
  const voice =
    voices?.find((each) => each.id === picks.voice_id)?.name ?? picks.voice;
  const parts = [
    voice ? voiceShortName(voice) : "Auto voice",
    picks.takes === 1 ? "1 take" : `${picks.takes} takes`,
  ];
  if (
    picks.output_format &&
    picks.output_format !== SPEECH_DEFAULTS.output_format
  ) {
    parts.push(speechFormatLabel(picks.output_format));
  }
  if (picks.language) {
    parts.push(languageLabel(picks.language));
  }
  const effects = effectsSummary(picks);
  if (effects) {
    parts.push(effects);
  }
  return parts.join(", ");
}

/** Approximate credits for a speech text, taking takes and library voice price multiplier into account. */
export function estimatedSpeechCredits(
  text: string,
  takes = 1,
  price = 1,
): number {
  const characters = text.trim().length;
  if (characters === 0) {
    return 0;
  }
  return Math.max(
    1,
    Math.round(characters * CREDITS_PER_CHARACTER * takes * price),
  );
}

/** Convert `AppSpeechPicks` into the concrete `Speech` stored on an `AppDraft` call. */
export function speechFromPicks(
  picks: AppSpeechPicks,
  voice?: Voice | null,
): Speech {
  const pickedVoice = voice ?? null;
  const voiceId = pickedVoice?.id ?? picks.voice_id ?? "";
  const voiceName = pickedVoice?.name ?? picks.voice ?? "";
  const room = normalizeEffect(picks.room);
  return {
    voice_id: voiceId,
    voice: voiceName,
    stability: picks.stability ?? SPEECH_DEFAULTS.stability,
    similarity: picks.similarity ?? SPEECH_DEFAULTS.similarity,
    clone_strength:
      pickedVoice && !pickedVoice.takes_clone_strength
        ? null
        : picks.clone_strength,
    language: picks.language,
    output_format: picks.output_format ?? SPEECH_DEFAULTS.output_format,
    filter: normalizeEffect(picks.filter),
    room,
    echo: room ? (picks.echo ?? SPEECH_DEFAULTS.echo) : null,
    background: normalizeEffect(picks.background),
    distance: picks.distance ?? SPEECH_DEFAULTS.distance,
    position: picks.position ?? SPEECH_DEFAULTS.position,
  };
}

/** Suggest a workspace-relative sound path from the first words of a transcript or prompt. */
export function suggestSoundName(kind: SoundKind, text: string): string {
  const stripped = kind === "speech" ? text.replace(/\[[^\]]*\]/g, " ") : text;
  const words = stripped
    .toLowerCase()
    .replace(/['\u2019]/g, "")
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length === 0) {
    return "";
  }
  let slug = "";
  for (const word of words.slice(0, 5)) {
    const next = slug ? `${slug}-${word}` : word;
    if (next.length > 28 && slug) {
      break;
    }
    slug = next;
  }
  return kind === "speech" ? `speech/${slug}` : slug;
}

const withdrawnDate = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  year: "numeric",
});

export function withdrawnLabel(iso: string): string {
  const parsed = Date.parse(iso);
  return Number.isNaN(parsed) ? iso : withdrawnDate.format(parsed);
}
