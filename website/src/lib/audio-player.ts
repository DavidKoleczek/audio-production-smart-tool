// Interactive embedded waveform players matching the Audio Production app's canvas rendering and transport controls.

const BAR = 2;
const GAP = 1;
const STRIDE = BAR + GAP;
const PAD_X = 12;
const START_SNAP = 4;
const PAD_Y = 8;
const SILENCE = 0.005;
const GAMMA = 0.45;
const MIN_AUDIBLE = 4;
const KEY_STEP = 2;

interface Palette {
  ahead: string;
  behind: string;
  silentAhead: string;
  silentBehind: string;
  hoverInk: string;
  ink: string;
}

export interface TrackProgress {
  position: number;
  duration: number;
  playing: boolean;
}

type ProgressListener = (state: TrackProgress) => void;

interface TrackInstance {
  root: HTMLElement;
  canvas: HTMLCanvasElement;
  playBtn: HTMLButtonElement;
  loopBtn: HTMLButtonElement | null;
  timeEl: HTMLElement | null;
  src: string;
  peaks: number[];
  loudest: number;
  duration: number;
  loop: boolean;
  position: number;
  playing: boolean;
  heard: boolean;
  hoverX: number | null;
  hoverSeconds: number | null;
  scrubbing: boolean;
  syncGroup: string | null;
  pendingSeek: number | null;
  audio: HTMLAudioElement | null;
  listeners: Set<ProgressListener>;
  draw: () => void;
  updateUi: () => void;
}

const instances = new Map<HTMLElement, TrackInstance>();
const syncGroups = new Map<string, TrackInstance[]>();
let activeTrack: TrackInstance | null = null;
let rafId: number | null = null;
let sequenceQueue: TrackInstance[] = [];

function formatTimecode(seconds: number): string {
  const safe = Math.max(0, Number.isFinite(seconds) ? seconds : 0);
  const mins = Math.floor(safe / 60);
  const secs = safe - mins * 60;
  const whole = Math.floor(secs);
  const tenths = Math.floor((secs - whole) * 10 + 1e-6);
  const secStr = whole < 10 ? `0${whole}` : `${whole}`;
  return `${mins}:${secStr}.${tenths}`;
}

function readPalette(el: HTMLElement): Palette {
  const styles = getComputedStyle(el);
  return {
    ahead: styles.getPropertyValue("--line-control").trim() || "#7f8994",
    behind: styles.getPropertyValue("--accent-ink").trim() || "#a3421a",
    silentAhead: styles.getPropertyValue("--line").trim() || "#dfe5eb",
    silentBehind: styles.getPropertyValue("--accent").trim() || "#f6955f",
    hoverInk: styles.getPropertyValue("--ink-muted").trim() || "#56606b",
    ink: styles.getPropertyValue("--ink").trim() || "#12161c",
  };
}

function ensureAudio(track: TrackInstance): HTMLAudioElement {
  if (track.audio) return track.audio;
  const audio = new Audio();
  audio.preload = "none";
  audio.src = track.src;
  audio.loop = track.loop;
  audio.addEventListener("loadedmetadata", () => {
    if (Number.isFinite(audio.duration) && audio.duration > 0) {
      track.duration = audio.duration;
      track.updateUi();
      track.draw();
    }
  });
  audio.addEventListener("ended", () => {
    if (track.loop) return;
    track.playing = false;
    track.position = 0;
    if (track.syncGroup) {
      const peers = syncGroups.get(track.syncGroup) ?? [];
      for (const peer of peers) {
        peer.position = 0;
        peer.playing = false;
        peer.heard = true;
        peer.updateUi();
        peer.draw();
      }
    }
    if (activeTrack === track) {
      activeTrack = null;
      stopTicker();
    }
    track.updateUi();
    track.draw();

    const next = sequenceQueue.shift();
    if (next) {
      startTrack(next, 0);
    }
  });
  track.audio = audio;
  return audio;
}

function stopTicker(): void {
  if (rafId !== null) {
    window.cancelAnimationFrame(rafId);
    rafId = null;
  }
}

function tick(): void {
  if (!activeTrack || !activeTrack.playing || !activeTrack.audio) {
    rafId = null;
    return;
  }
  const audio = activeTrack.audio;
  let pos = audio.currentTime;
  if (activeTrack.pendingSeek !== null) {
    if (audio.readyState >= 1 && Math.abs(audio.currentTime - activeTrack.pendingSeek) < 0.35) {
      activeTrack.pendingSeek = null;
    } else {
      pos = activeTrack.pendingSeek;
    }
  }
  activeTrack.position = pos;
  activeTrack.updateUi();
  activeTrack.draw();

  if (activeTrack.syncGroup) {
    const peers = syncGroups.get(activeTrack.syncGroup) ?? [];
    for (const peer of peers) {
      if (peer === activeTrack) continue;
      peer.position = pos;
      peer.playing = true;
      peer.heard = false;
      peer.updateUi();
      peer.draw();
    }
  }

  rafId = window.requestAnimationFrame(tick);
}

function pauseActive(keepSyncPosition = false): void {
  if (!activeTrack) return;
  const prev = activeTrack;
  activeTrack = null;
  stopTicker();
  if (prev.audio) {
    prev.audio.pause();
  }
  prev.playing = false;
  prev.pendingSeek = null;
  if (prev.syncGroup) {
    const peers = syncGroups.get(prev.syncGroup) ?? [];
    for (const peer of peers) {
      peer.playing = false;
      if (!keepSyncPosition) {
        peer.heard = true;
      }
      peer.updateUi();
      peer.draw();
    }
  } else {
    prev.updateUi();
    prev.draw();
  }
}

function startTrack(track: TrackInstance, seekSeconds?: number): void {
  const sameSyncGroup =
    activeTrack !== null &&
    track.syncGroup !== null &&
    activeTrack.syncGroup === track.syncGroup;
  const inheritedPos =
    seekSeconds !== undefined
      ? seekSeconds
      : sameSyncGroup && activeTrack
        ? activeTrack.position
        : track.position;

  if (activeTrack && activeTrack !== track) {
    pauseActive(sameSyncGroup);
  }

  const audio = ensureAudio(track);
  const targetPos = Math.min(Math.max(0, inheritedPos), Math.max(0, track.duration - 0.02));
  track.position = targetPos;
  track.pendingSeek = targetPos > 0 ? targetPos : null;
  track.playing = true;
  track.heard = true;
  activeTrack = track;

  if (track.syncGroup) {
    const peers = syncGroups.get(track.syncGroup) ?? [];
    for (const peer of peers) {
      peer.position = targetPos;
      peer.playing = true;
      peer.heard = peer === track;
      peer.updateUi();
      peer.draw();
    }
  } else {
    track.updateUi();
    track.draw();
  }

  const playFromTarget = () => {
    if (!track.playing || activeTrack !== track) return;
    if (Math.abs(audio.currentTime - targetPos) > 0.04) {
      try {
        audio.currentTime = targetPos;
      } catch {
        // Metadata not ready yet; will seek once loaded.
      }
    }
    void audio.play().catch(() => {
      track.playing = false;
      track.pendingSeek = null;
      if (activeTrack === track) activeTrack = null;
      track.updateUi();
      track.draw();
    });
  };

  if (audio.readyState >= 1) {
    playFromTarget();
  } else {
    audio.addEventListener("loadedmetadata", playFromTarget, { once: true });
    audio.load();
  }

  stopTicker();
  rafId = window.requestAnimationFrame(tick);
}

function seekTrack(track: TrackInstance, seconds: number): void {
  sequenceQueue = [];
  const clamped = Math.min(Math.max(0, seconds), track.duration);
  const isPlayingThis = activeTrack === track && track.playing;
  const isPlayingSyncPeer =
    activeTrack !== null &&
    track.syncGroup !== null &&
    activeTrack.syncGroup === track.syncGroup &&
    activeTrack.playing;

  if (isPlayingThis && track.audio) {
    if (track.audio.readyState >= 1) {
      track.audio.currentTime = clamped;
      track.pendingSeek = null;
    } else {
      track.pendingSeek = clamped;
    }
    track.position = clamped;
    track.updateUi();
    track.draw();
    if (track.syncGroup) {
      for (const peer of syncGroups.get(track.syncGroup) ?? []) {
        if (peer !== track) {
          peer.position = clamped;
          peer.updateUi();
          peer.draw();
        }
      }
    }
    return;
  }

  if (isPlayingSyncPeer) {
    startTrack(track, clamped);
    return;
  }

  startTrack(track, clamped);
}

function toggleTrack(track: TrackInstance): void {
  sequenceQueue = [];
  if (activeTrack === track && track.playing) {
    pauseActive();
  } else {
    startTrack(track);
  }
}

export function initAudioPlayers(scope: ParentNode = document): void {
  const roots = Array.from(scope.querySelectorAll<HTMLElement>("[data-audio-row]"));
  if (roots.length === 0) return;

  for (const root of roots) {
    if (instances.has(root)) continue;
    const canvas = root.querySelector<HTMLCanvasElement>("[data-waveform-canvas]");
    const playBtn = root.querySelector<HTMLButtonElement>("[data-audio-play]");
    if (!canvas || !playBtn) continue;

    const src = root.dataset.audioSrc ?? "";
    const duration = Number(root.dataset.audioDuration ?? "0");
    const peaks: number[] = JSON.parse(root.dataset.audioPeaks ?? "[]");
    const syncGroup = root.dataset.syncGroup || null;
    const loopBtn = root.querySelector<HTMLButtonElement>("[data-audio-loop]");
    const timeEl = root.querySelector<HTMLElement>("[data-audio-time]");

    let loudest = 0;
    for (let i = 0; i < peaks.length; i += 1) {
      if (peaks[i] > loudest) loudest = peaks[i];
    }

    const palette = readPalette(root);

    const track: TrackInstance = {
      root,
      canvas,
      playBtn,
      loopBtn,
      timeEl,
      src,
      peaks,
      loudest,
      duration,
      loop: false,
      position: 0,
      playing: false,
      heard: true,
      hoverX: null,
      hoverSeconds: null,
      scrubbing: false,
      syncGroup,
      pendingSeek: null,
      audio: null,
      listeners: new Set(),
      draw: () => {},
      updateUi: () => {},
    };

    const draw = () => {
      const rect = canvas.getBoundingClientRect();
      const width = Math.floor(rect.width);
      const height = Math.floor(rect.height);
      if (width <= 0 || height <= 0) return;

      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const targetW = Math.round(width * dpr);
      const targetH = Math.round(height * dpr);
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }

      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      const innerWidth = Math.max(0, width - PAD_X * 2);
      const bars = Math.max(0, Math.floor((innerWidth + GAP) / STRIDE));
      if (bars === 0 || track.peaks.length === 0) return;

      const showPlayhead = track.duration > 0 && (track.playing || track.position > 0);
      const playheadX =
        track.duration > 0
          ? PAD_X + Math.min(1, Math.max(0, track.position / track.duration)) * innerWidth
          : PAD_X;

      const maxBarHeight = Math.max(MIN_AUDIBLE, height - PAD_Y * 2);
      const hoveredBar =
        track.hoverX !== null && !track.scrubbing
          ? Math.floor((track.hoverX - PAD_X) / STRIDE)
          : -1;

      for (let bar = 0; bar < bars; bar += 1) {
        const from = Math.floor((bar * track.peaks.length) / bars);
        const to = Math.max(from + 1, Math.floor(((bar + 1) * track.peaks.length) / bars));
        let slicePeak = 0;
        for (let idx = from; idx < to; idx += 1) {
          if (track.peaks[idx] > slicePeak) slicePeak = track.peaks[idx];
        }
        const peak = track.loudest > 0 ? slicePeak / track.loudest : 0;
        const audible = peak >= SILENCE;
        const barH = audible
          ? Math.min(
              maxBarHeight,
              Math.max(MIN_AUDIBLE, Math.round(Math.pow(peak, GAMMA) * maxBarHeight)),
            )
          : BAR;
        const x = PAD_X + bar * STRIDE;
        const isPlayed = track.heard && showPlayhead && x + BAR / 2 <= playheadX;
        if (bar === hoveredBar) {
          ctx.fillStyle = palette.ink;
        } else if (isPlayed) {
          ctx.fillStyle = audible ? palette.behind : palette.silentBehind;
        } else {
          ctx.fillStyle = audible ? palette.ahead : palette.silentAhead;
        }
        ctx.fillRect(x, (height - barH) / 2, BAR, barH);
      }

      if (track.hoverX !== null && !track.scrubbing) {
        ctx.fillStyle = palette.hoverInk;
        ctx.fillRect(
          Math.min(PAD_X + innerWidth - 1, Math.max(PAD_X, Math.round(track.hoverX))),
          0,
          1,
          height,
        );
      }

      if (showPlayhead) {
        ctx.fillStyle = track.heard ? palette.behind : palette.hoverInk;
        ctx.fillRect(
          Math.min(PAD_X + innerWidth - 2, Math.max(PAD_X, Math.round(playheadX))),
          0,
          2,
          height,
        );
      }
    };

    const updateUi = () => {
      const isPlayingHeard = track.playing && track.heard;
      root.dataset.playing = isPlayingHeard ? "true" : "false";
      playBtn.setAttribute("aria-pressed", isPlayingHeard ? "true" : "false");
      const label = root.dataset.audioLabel || "clip";
      playBtn.setAttribute("aria-label", `${isPlayingHeard ? "Pause" : "Play"} ${label}`);

      if (loopBtn) {
        loopBtn.setAttribute("aria-pressed", track.loop ? "true" : "false");
      }

      if (timeEl) {
        const shown =
          track.hoverSeconds !== null
            ? track.hoverSeconds
            : track.playing || track.position > 0
              ? track.position
              : null;
        if (shown !== null) {
          timeEl.innerHTML = `<span class="audio-row__time-now">${formatTimecode(shown)}</span> / ${formatTimecode(track.duration)}`;
        } else {
          timeEl.textContent = formatTimecode(track.duration);
        }
      }

      canvas.setAttribute("aria-valuenow", track.position.toFixed(2));
      canvas.setAttribute("aria-valuemax", track.duration.toFixed(2));
      canvas.setAttribute(
        "aria-valuetext",
        `${formatTimecode(track.position)} of ${formatTimecode(track.duration)}`,
      );

      if (track.listeners.size > 0) {
        const snapshot: TrackProgress = {
          position: track.position,
          duration: track.duration,
          playing: isPlayingHeard,
        };
        for (const listener of track.listeners) {
          listener(snapshot);
        }
      }
    };

    track.draw = draw;
    track.updateUi = updateUi;
    instances.set(root, track);

    if (syncGroup) {
      const list = syncGroups.get(syncGroup) ?? [];
      list.push(track);
      syncGroups.set(syncGroup, list);
    }

    playBtn.addEventListener("click", () => toggleTrack(track));

    loopBtn?.addEventListener("click", () => {
      track.loop = !track.loop;
      if (track.audio) {
        track.audio.loop = track.loop;
      }
      updateUi();
    });

    const positionAt = (event: PointerEvent) => {
      const rect = canvas.getBoundingClientRect();
      const usable = Math.max(0, rect.width - PAD_X * 2);
      const relX = event.clientX - rect.left - PAD_X;
      if (relX <= START_SNAP || usable === 0) {
        return { x: PAD_X, seconds: 0 };
      }
      const clamped = Math.min(usable, relX);
      return { x: PAD_X + clamped, seconds: (clamped / usable) * track.duration };
    };

    canvas.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      canvas.setPointerCapture(event.pointerId);
      track.scrubbing = true;
      const { x, seconds } = positionAt(event);
      track.hoverX = x;
      track.hoverSeconds = seconds;
      seekTrack(track, seconds);
    });

    canvas.addEventListener("pointermove", (event) => {
      const { x, seconds } = positionAt(event);
      track.hoverX = x;
      track.hoverSeconds = seconds;
      if (canvas.hasPointerCapture(event.pointerId)) {
        seekTrack(track, seconds);
      } else {
        updateUi();
        draw();
      }
    });

    canvas.addEventListener("pointerup", () => {
      track.scrubbing = false;
      draw();
    });

    canvas.addEventListener("pointercancel", () => {
      track.scrubbing = false;
      track.hoverX = null;
      track.hoverSeconds = null;
      updateUi();
      draw();
    });

    canvas.addEventListener("pointerleave", () => {
      if (!track.scrubbing) {
        track.hoverX = null;
        track.hoverSeconds = null;
        updateUi();
        draw();
      }
    });

    canvas.addEventListener("keydown", (event) => {
      const step = Math.min(KEY_STEP, track.duration / 10);
      if (event.key === "ArrowRight") {
        event.preventDefault();
        seekTrack(track, Math.min(track.duration, track.position + step));
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        seekTrack(track, Math.max(0, track.position - step));
      } else if (event.key === "Home") {
        event.preventDefault();
        seekTrack(track, 0);
      } else if (event.key === "End") {
        event.preventDefault();
        seekTrack(track, track.duration);
      } else if (event.key === " ") {
        event.preventDefault();
        toggleTrack(track);
      }
    });

    if ("ResizeObserver" in window) {
      const observer = new ResizeObserver(() => draw());
      observer.observe(canvas);
    }

    updateUi();
    draw();
  }

  // Wire up any "Play sequence" buttons (plays an ordered list of rows back-to-back).
  scope.querySelectorAll<HTMLButtonElement>("[data-play-sequence]").forEach((button) => {
    if (button.dataset.seqWired === "true") return;
    button.dataset.seqWired = "true";
    button.addEventListener("click", () => {
      const ids = (button.dataset.playSequence ?? "")
        .split(",")
        .map((id) => id.trim())
        .filter(Boolean);
      const targets = ids
        .map((id) => document.querySelector<HTMLElement>(`[data-audio-row][data-clip-id="${id}"]`))
        .map((el) => (el ? instances.get(el) : undefined))
        .filter((item): item is TrackInstance => Boolean(item));
      if (targets.length === 0) return;
      pauseActive();
      const [first, ...rest] = targets;
      sequenceQueue = rest;
      startTrack(first, 0);
    });
  });

  // Wire up Prompt / Transcript disclosure toggles inside audio rows.
  scope.querySelectorAll<HTMLButtonElement>("[data-disclosure-trigger]").forEach((trigger) => {
    if (trigger.dataset.disclosureWired === "true") return;
    trigger.dataset.disclosureWired = "true";
    trigger.addEventListener("click", () => {
      const expanded = trigger.getAttribute("aria-expanded") === "true";
      const next = !expanded;
      trigger.setAttribute("aria-expanded", next ? "true" : "false");
      const panelId = trigger.getAttribute("aria-controls");
      const panel = panelId ? document.getElementById(panelId) : null;
      if (panel) {
        panel.hidden = !next;
      }
    });
  });
}

export function pauseAllAudio(): void {
  sequenceQueue = [];
  pauseActive();
}

export function redrawWaveforms(scope: ParentNode = document): void {
  scope.querySelectorAll<HTMLElement>("[data-audio-row]").forEach((el) => {
    instances.get(el)?.draw();
  });
}

export function onAudioRowProgress(
  root: HTMLElement,
  listener: ProgressListener,
): () => void {
  const track = instances.get(root);
  if (!track) return () => {};
  track.listeners.add(listener);
  listener({
    position: track.position,
    duration: track.duration,
    playing: track.playing && track.heard,
  });
  return () => {
    track.listeners.delete(listener);
  };
}

export function seekAudioRow(root: HTMLElement, seconds: number): void {
  const track = instances.get(root);
  if (!track) return;
  seekTrack(track, seconds);
}
