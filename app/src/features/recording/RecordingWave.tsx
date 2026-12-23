import { useEffect, useLayoutEffect, useMemo, useRef } from "react";

import { preciseTimecode } from "@/features/player/timecode";
import {
  advanceRecordedSeconds,
  isAdvancing,
  secondsAt,
  type Live,
} from "@/features/recording/recordings";
import { blankContext, useSize, type Size } from "@/lib/canvas";
import { useTheme } from "@/styles/theme";

const BAR = 2;
// From the start of one bar to the next. Each is of one peak, so it is also how far a peak's time takes the drawing.
const STRIDE = 3;
// How many bars there are from one time on the ruler to the next.
const RULER_BARS = 40;
const RULER_HEIGHT = 36;
const TICK = 7;
const PAD_Y = 14;
const PLAYHEAD = 2;
// How much older what is drawn is than the recording, so it has always arrived. It is as much older while the recording
// is paused, or the drawing would go on after it.
const BEHIND_SECONDS = 0.4;
// Quiet sounds show beside loud ones, as in the waveform of a file. A recording is not over, so the most a bar can
// reach is full scale and not its loudest sample.
const GAMMA = 0.45;

type WavePalette = {
  line: string;
  inkMuted: string;
  lineControl: string;
  danger: string;
  font: string;
};

function drawWave(
  element: HTMLCanvasElement,
  size: Size,
  palette: WavePalette,
  recording: Live,
  scaledPeaks: Float32Array,
  length: number,
) {
  const context = blankContext(element, size);
  if (size.width === 0 || size.height === 0) {
    return;
  }
  const { peak_seconds } = recording;
  const seconds = Math.max(0, length - BEHIND_SECONDS);
  // The peaks are the latest of those there have been, one for each whole `peak_seconds`.
  const first =
    Math.floor(recording.seconds / peak_seconds + 1e-6) - scaledPeaks.length;
  const now = Math.round(size.width / 2);
  const barNow = seconds / peak_seconds;
  const xOf = (bar: number) => Math.round(now + (bar - barNow) * STRIDE);
  const middle = Math.round((RULER_HEIGHT + size.height) / 2);
  const tallest = size.height - RULER_HEIGHT - PAD_Y * 2;

  context.fillStyle = palette.line;
  context.fillRect(0, middle, size.width, 1);

  context.font = palette.font;
  context.textAlign = "center";
  context.textBaseline = "top";
  const barsAside = now / STRIDE;
  const firstRuler =
    Math.max(0, Math.floor((barNow - barsAside) / RULER_BARS)) * RULER_BARS;
  const lastRuler = barNow + barsAside + RULER_BARS;
  context.fillStyle = palette.inkMuted;
  for (let bar = firstRuler; bar <= lastRuler; bar += RULER_BARS) {
    context.fillText(preciseTimecode(bar * peak_seconds), xOf(bar), 8);
  }
  context.fillStyle = palette.lineControl;
  for (let bar = firstRuler; bar <= lastRuler; bar += RULER_BARS) {
    context.fillRect(xOf(bar), RULER_HEIGHT - TICK - 4, 1, TICK);
  }

  context.fillStyle = palette.inkMuted;
  const startIndex = Math.max(0, Math.floor(barNow - barsAside) - first - 1);
  const endIndex = Math.min(
    scaledPeaks.length - 1,
    Math.ceil(barNow) - first + 1,
  );
  for (let index = startIndex; index <= endIndex; index += 1) {
    const x = xOf(first + index);
    if (x > -BAR && x + BAR <= now) {
      const height = Math.max(BAR, Math.round(scaledPeaks[index] * tallest));
      context.fillRect(x, Math.round(middle - height / 2), BAR, height);
    }
  }

  context.fillStyle = palette.danger;
  context.fillRect(
    now,
    RULER_HEIGHT,
    PLAYHEAD,
    size.height - RULER_HEIGHT - PAD_Y / 2,
  );
}

/** The last seconds of a recording, moving past the line in the middle, under a ruler of its times. */
export function RecordingWave({ recording }: { recording: Live }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const size = useSize(canvas);
  const theme = useTheme();
  const { peaks } = recording;
  const scaledPeaks = useMemo(() => {
    const scaled = new Float32Array(peaks.length);
    for (let index = 0; index < peaks.length; index += 1) {
      scaled[index] = Math.pow(peaks[index], GAMMA);
    }
    return scaled;
  }, [peaks]);

  const paletteRef = useRef<WavePalette | null>(null);
  const recordingRef = useRef(recording);
  const sizeRef = useRef(size);
  const scaledPeaksRef = useRef(scaledPeaks);
  const cursorRef = useRef({
    id: recording.id,
    length: secondsAt(recording, recording.heard),
  });
  const advancing = isAdvancing(recording);
  // Only changes while paused/stopped so 10 Hz polls never tear down the active animation loop.
  const frozenTarget = advancing ? null : secondsAt(recording, recording.heard);

  // Read CSS custom properties only when the theme changes, not on every animation frame.
  useLayoutEffect(() => {
    const style = getComputedStyle(canvas.current!);
    paletteRef.current = {
      line: style.getPropertyValue("--line"),
      inkMuted: style.getPropertyValue("--ink-muted"),
      lineControl: style.getPropertyValue("--line-control"),
      danger: style.getPropertyValue("--danger"),
      font: `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`,
    };
  }, [theme]);

  // Keep refs in sync and redraw immediately on theme, size, or incoming poll updates.
  useLayoutEffect(() => {
    recordingRef.current = recording;
    sizeRef.current = size;
    scaledPeaksRef.current = scaledPeaks;
    if (cursorRef.current.id !== recording.id) {
      cursorRef.current = {
        id: recording.id,
        length: secondsAt(recording, recording.heard),
      };
    }
    const element = canvas.current;
    const palette = paletteRef.current;
    if (element && palette) {
      drawWave(
        element,
        size,
        palette,
        recording,
        scaledPeaks,
        cursorRef.current.length,
      );
    }
  }, [recording, scaledPeaks, size, theme]);

  // Animate directly on the canvas so 60-144 FPS scrolling triggers zero React re-renders.
  useEffect(() => {
    const element = canvas.current;
    if (!element) {
      return;
    }
    let frame = 0;
    let last = Date.now() / 1000;
    const step = () => {
      const now = Date.now() / 1000;
      const took = Math.max(0, now - last);
      last = now;
      const current = recordingRef.current;
      const next = advanceRecordedSeconds(
        cursorRef.current.length,
        current,
        now,
        took,
      );
      cursorRef.current = { id: current.id, length: next };
      const palette = paletteRef.current;
      if (palette) {
        drawWave(
          element,
          sizeRef.current,
          palette,
          current,
          scaledPeaksRef.current,
          next,
        );
      }
      const target = secondsAt(current, now);
      if (isAdvancing(current) || target - next > 1e-4) {
        frame = requestAnimationFrame(step);
      }
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [advancing, recording.id, frozenTarget]);

  return (
    <canvas
      ref={canvas}
      role="img"
      aria-label="Waveform of the recording"
      className="absolute inset-0 block size-full mono-annotation"
    />
  );
}
