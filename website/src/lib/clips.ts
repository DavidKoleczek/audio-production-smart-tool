import waveforms from "../data/waveforms.json";
import { withBase } from "./site";

export type ClipKey = keyof typeof waveforms;

export interface ClipAsset {
  key: ClipKey;
  src: string;
  duration: number;
  peaks: number[];
}

export function getClip(key: ClipKey): ClipAsset {
  const entry = waveforms[key];
  return {
    key,
    src: withBase(entry.src),
    duration: entry.duration,
    peaks: entry.peaks,
  };
}

export function formatTimecode(seconds: number): string {
  const safe = Math.max(0, Number.isFinite(seconds) ? seconds : 0);
  const mins = Math.floor(safe / 60);
  const secs = safe - mins * 60;
  const whole = Math.floor(secs);
  const tenths = Math.floor((secs - whole) * 10 + 1e-6);
  const secStr = whole < 10 ? `0${whole}` : `${whole}`;
  return `${mins}:${secStr}.${tenths}`;
}
