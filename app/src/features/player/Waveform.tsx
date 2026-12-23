import {
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";

import { timecode } from "@/features/player/timecode";
import { blankContext, useSize } from "@/lib/canvas";
import { cn } from "@/lib/utils";
import { useTheme } from "@/styles/theme";

const BAR = 2;
const GAP = 1;
const STRIDE = BAR + GAP;
// Horizontal padding drawn inside the canvas so clicks in the left margin snap cleanly to 0.
const PAD_X = 12;
// Extra leeway past the first bar so clicking near the start easily resets to 0.
const START_SNAP = 4;
// Vertical breathing room inside the lane so peak bars never touch the card border while the playhead spans full height.
const PAD_Y = 8;
// Quiet floor below which a slice renders as a subtle baseline rather than audible signal (~-46 dB relative to peak).
const SILENCE = 0.005;
// Perceptual compression exponent so quieter audible detail stands out beside loud transients.
const GAMMA = 0.45;
// Minimum pixel height for an audible bar, distinct from the 2px silent baseline.
const MIN_AUDIBLE = 4;
// How far an arrow key moves through a file, in seconds. A short file moves by a tenth of its length instead.
const STEP = 5;

type WaveformPalette = {
  ahead: string;
  behind: string;
  silentAhead: string;
  silentBehind: string;
  hoverInk: string;
  ink: string;
};

/**
 * A file's waveform as bars that fill the positioned box it is in, with perceptual scaling so quieter audible passages
 * remain legible alongside loud transients. It acts as a position slider via click, drag, or arrow keys.
 */
export function Waveform({
  peaks,
  duration,
  position,
  playing,
  heard = true,
  label,
  onSeek,
  onHover,
}: {
  /** From 0 to 1, the loudest sample of each slice of the file, in order. */
  peaks: number[];
  /** In seconds, as `position` is. */
  duration: number;
  position: number;
  playing: boolean;
  /** Whether it is of what plays, and not of another part of the same recording, which has only the playhead. */
  heard?: boolean;
  /** Names the file, for a screen reader. */
  label: string;
  onSeek: (position: number) => void;
  /** Position in seconds under the pointer, or null when the pointer leaves. */
  onHover?: (position: number | null) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const size = useSize(canvas);
  const [hoverX, setHoverX] = useState<number | null>(null);
  const [scrubbing, setScrubbing] = useState(false);
  const theme = useTheme();
  const paletteRef = useRef<WaveformPalette | null>(null);
  const loudest = useMemo(() => {
    let max = 0;
    for (let index = 0; index < peaks.length; index += 1) {
      if (peaks[index] > max) {
        max = peaks[index];
      }
    }
    return max;
  }, [peaks]);
  const innerWidth = Math.max(0, size.width - PAD_X * 2);
  const bars = Math.max(0, Math.floor((innerWidth + GAP) / STRIDE));
  const showPlayhead = duration > 0 && (playing || position > 0);
  const playheadX =
    duration > 0
      ? PAD_X + Math.min(1, Math.max(0, position / duration)) * innerWidth
      : PAD_X;

  // Read theme colors only when the theme changes, not on every playback or hover frame.
  useLayoutEffect(() => {
    const colors = getComputedStyle(canvas.current!);
    paletteRef.current = {
      ahead: colors.getPropertyValue("--line-control"),
      behind: colors.getPropertyValue("--accent-ink"),
      silentAhead: colors.getPropertyValue("--line"),
      silentBehind: colors.getPropertyValue("--accent"),
      hoverInk: colors.getPropertyValue("--ink-muted"),
      ink: colors.getPropertyValue("--ink"),
    };
  }, [theme]);

  // Drawn again as the theme changes, since the colors are read from it.
  useLayoutEffect(() => {
    const element = canvas.current!;
    const context = blankContext(element, size);
    const palette = paletteRef.current;
    if (size.width === 0 || size.height === 0 || bars === 0 || !palette) {
      return;
    }
    const { ahead, behind, silentAhead, silentBehind, hoverInk, ink } = palette;
    const maxBarHeight = Math.max(MIN_AUDIBLE, size.height - PAD_Y * 2);
    const hoveredBar =
      hoverX !== null && !scrubbing
        ? Math.floor((hoverX - PAD_X) / STRIDE)
        : -1;

    for (let bar = 0; bar < bars; bar += 1) {
      const from = Math.floor((bar * peaks.length) / bars);
      const to = Math.max(
        from + 1,
        Math.floor(((bar + 1) * peaks.length) / bars),
      );
      let slicePeak = 0;
      for (let index = from; index < to; index += 1) {
        if (peaks[index] > slicePeak) {
          slicePeak = peaks[index];
        }
      }
      // Against the file's loudest slice, so a quiet file shows its shape as well. A silent file stays on the baseline.
      const peak = loudest > 0 ? slicePeak / loudest : 0;
      const audible = peak >= SILENCE;
      const height = audible
        ? Math.min(
            maxBarHeight,
            Math.max(
              MIN_AUDIBLE,
              Math.round(Math.pow(peak, GAMMA) * maxBarHeight),
            ),
          )
        : BAR;
      const x = PAD_X + bar * STRIDE;
      const isPlayed = heard && showPlayhead && x + BAR / 2 <= playheadX;
      if (bar === hoveredBar) {
        context.fillStyle = ink;
      } else if (isPlayed) {
        context.fillStyle = audible ? behind : silentBehind;
      } else {
        context.fillStyle = audible ? ahead : silentAhead;
      }
      context.fillRect(x, (size.height - height) / 2, BAR, height);
    }

    if (hoverX !== null && !scrubbing) {
      context.fillStyle = hoverInk;
      context.fillRect(
        Math.min(PAD_X + innerWidth - 1, Math.max(PAD_X, Math.round(hoverX))),
        0,
        1,
        size.height,
      );
    }

    if (showPlayhead) {
      context.fillStyle = heard ? behind : hoverInk;
      context.fillRect(
        Math.min(
          PAD_X + innerWidth - 2,
          Math.max(PAD_X, Math.round(playheadX)),
        ),
        0,
        2,
        size.height,
      );
    }
  }, [
    peaks,
    loudest,
    bars,
    innerWidth,
    playheadX,
    showPlayhead,
    heard,
    hoverX,
    scrubbing,
    size,
    theme,
  ]);

  const positionAt = (event: PointerEvent) => {
    const box = event.currentTarget.getBoundingClientRect();
    const usable = Math.max(0, box.width - PAD_X * 2);
    const relX = event.clientX - box.left - PAD_X;
    if (relX <= START_SNAP || usable === 0) {
      return { x: PAD_X, seconds: 0 };
    }
    const clamped = Math.min(usable, relX);
    return { x: PAD_X + clamped, seconds: (clamped / usable) * duration };
  };

  const keys = (event: KeyboardEvent) => {
    const step = Math.min(STEP, duration / 10);
    if (event.key === "ArrowRight") {
      onSeek(Math.min(duration, position + step));
    } else if (event.key === "ArrowLeft") {
      onSeek(Math.max(0, position - step));
    } else if (event.key === "Home") {
      onSeek(0);
    } else if (event.key === "End") {
      onSeek(duration);
    } else {
      return;
    }
    event.preventDefault();
  };

  return (
    <canvas
      ref={canvas}
      role="slider"
      tabIndex={0}
      aria-label={`Position in ${label}`}
      aria-valuemin={0}
      aria-valuemax={duration}
      aria-valuenow={position}
      aria-valuetext={`${timecode(position, duration)} of ${timecode(duration)}`}
      onPointerDown={(event) => {
        if (event.button === 0) {
          event.currentTarget.setPointerCapture(event.pointerId);
          setScrubbing(true);
          const { x, seconds } = positionAt(event);
          setHoverX(x);
          onHover?.(seconds);
          onSeek(seconds);
        }
      }}
      onPointerMove={(event) => {
        const { x, seconds } = positionAt(event);
        setHoverX(x);
        onHover?.(seconds);
        if (event.currentTarget.hasPointerCapture(event.pointerId)) {
          onSeek(seconds);
        }
      }}
      onPointerUp={() => setScrubbing(false)}
      onPointerCancel={() => {
        setScrubbing(false);
        setHoverX(null);
        onHover?.(null);
      }}
      onPointerLeave={() => {
        if (!scrubbing) {
          setHoverX(null);
          onHover?.(null);
        }
      }}
      onKeyDown={keys}
      className={cn(
        // Out of the flow, or the box takes its height from the canvas's own proportions, which are 2:1 at first.
        "absolute inset-0 block size-full rounded-sm outline-none focus-visible:focus-ring",
        scrubbing ? "cursor-grabbing" : "cursor-pointer",
      )}
    />
  );
}
