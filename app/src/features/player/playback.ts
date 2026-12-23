import { useSyncExternalStore } from "react";

import { readAudio, type AudioSummary } from "@/connection/api";
import { describe } from "@/connection/errors";
import { rekey } from "@/features/files/renames";

/** How a file's audio stands. */
export type Playback = {
  /** Whether its audio is being read, to play once it is here. */
  loading: boolean;
  playing: boolean;
  /** Whether the file starts over when it reaches the end. */
  loop: boolean;
  /** Where it plays from, in seconds. */
  position: number;
  /** What of it is heard: one of a recording's tracks, or null for all of it. */
  track: string | null;
  /** Why it could not be played. */
  error: string | null;
};

type Held = {
  /** The name the file has now. */
  name: string;
  /** When the file was last written as its audio was read, so a file written since is read again. */
  modified: string;
  /** What was read of it, by track, and by null for all of it. */
  elements: Map<string | null, HTMLAudioElement>;
  /** What is being read, by the same. */
  reading: Set<string | null>;
  state: Playback;
};

const SILENT: Playback = {
  loading: false,
  playing: false,
  loop: false,
  position: 0,
  track: null,
  error: null,
};

const listeners = new Set<() => void>();
// The files whose audio was asked for, by their names. Each plays from its own element, so each keeps its place.
const held = new Map<string, Held>();
// Files set to loop before their audio is loaded keep that preference across reloads.
const looped = new Set<string>();
// The file last played or scrubbed, so Space can resume it when focus is elsewhere.
let lastActive: string | null = null;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function notify() {
  for (const listener of listeners) {
    listener();
  }
}

function show(file: Held, state: Partial<Playback>) {
  file.state = { ...file.state, ...state };
  notify();
}

/** What a file's audio plays from; undefined until it is read. */
function heard(file: Held): HTMLAudioElement | undefined {
  return file.elements.get(file.state.track);
}

/** Stop a file and let go of its audio, which the browser keeps in memory until its URL is revoked. */
function release(name: string) {
  const file = held.get(name);
  if (!file) {
    return;
  }
  held.delete(name);
  for (const element of file.elements.values()) {
    element.pause();
    URL.revokeObjectURL(element.src);
  }
  show(file, { ...SILENT, loop: looped.has(name) });
}

/** Play a file from where it is, stopping whichever other one plays and resetting it to the start. */
function start(file: Held, element: HTMLAudioElement) {
  lastActive = file.name;
  for (const other of held.values()) {
    const playing = heard(other);
    if (other !== file && playing && !playing.paused) {
      playing.pause();
      playing.currentTime = 0;
      show(other, { playing: false, position: 0 });
    }
  }
  // A play the browser refuses, or one a pause cuts short, leaves the file paused, and the next press plays it.
  element.play().catch(() => {});
}

/** Make what plays a file's audio, or one of its tracks, which shows how it stands while it is what is heard. */
function player(
  file: Held,
  track: string | null,
  audio: Blob,
): HTMLAudioElement {
  const element = new Audio(URL.createObjectURL(audio));
  const isHeard = () =>
    held.get(file.name) === file && file.state.track === track;
  let frame = 0;
  const follow = () => {
    cancelAnimationFrame(frame);
    if (!isHeard()) {
      return;
    }
    show(file, { playing: !element.paused, position: element.currentTime });
    // More often than `timeupdate` comes, so the waveform fills evenly.
    if (!element.paused) {
      frame = requestAnimationFrame(follow);
    }
  };
  element.loop = looped.has(file.name);
  element.addEventListener("play", follow);
  element.addEventListener("pause", follow);
  element.addEventListener("seeked", follow);
  element.addEventListener("ended", () => {
    element.currentTime = 0;
  });
  element.addEventListener("error", () => {
    if (isHeard()) {
      show(file, {
        playing: false,
        error:
          "Couldn't play this file. Check that it plays in another program.",
      });
    }
  });
  return element;
}

/** Read what is heard of a file, and play it from where the file is. */
async function load(file: Held) {
  const { track } = file.state;
  const { name } = file;
  lastActive = name;
  show(file, { loading: true, playing: false, error: null });
  if (file.reading.has(track)) {
    return;
  }
  file.reading.add(track);
  // Whether it is still what is to be heard, and not let go of or changed for another track, once it is here.
  const isWanted = () =>
    held.get(file.name) === file && file.state.track === track;
  let renamed = false;
  try {
    const audio = await readAudio(name, track);
    if (held.get(file.name) !== file) {
      return;
    }
    const element = player(file, track, audio);
    file.elements.set(track, element);
    if (isWanted()) {
      // Where it was moved to since it was asked for.
      element.currentTime = file.state.position;
      show(file, { loading: false });
      start(file, element);
    }
  } catch (cause) {
    renamed = file.name !== name;
    if (isWanted() && !renamed) {
      show(file, { loading: false, error: describe(cause) });
    }
  } finally {
    file.reading.delete(track);
  }
  // Renamed while it was being read, which the server then has nothing of by that name for.
  if (renamed && isWanted()) {
    void load(file);
  }
}

/** What is held for the file as it is now, with nothing of it read yet when it was written since. */
function holding(name: string, modified: string): Held {
  const known = held.get(name);
  if (known?.modified === modified) {
    return known;
  }
  release(name);
  const file: Held = {
    name,
    modified,
    elements: new Map(),
    reading: new Set(),
    state: { ...SILENT, loop: looped.has(name) },
  };
  held.set(name, file);
  return file;
}

/** Have a file heard by `track` from now on, from where it is, and return whether it was playing. */
function change(file: Held, track: string | null): boolean {
  const before = heard(file);
  const playing = file.state.loading || (before ? !before.paused : false);
  const position = before?.currentTime ?? file.state.position;
  show(file, { track, position, playing: false, loading: false, error: null });
  // Once it is no longer what is heard, so its pause does not show as the file's.
  before?.pause();
  const after = heard(file);
  if (after) {
    after.currentTime = position;
  }
  return playing;
}

/** Play what is heard of a file, once it is read. */
function play(file: Held) {
  const element = heard(file);
  if (element) {
    start(file, element);
  } else {
    void load(file);
  }
}

/**
 * Play a file, or pause it while it plays: all of it, or one of a recording's tracks, which goes on from where the
 * recording was. One file plays at a time, so playing one pauses the others. Its audio is read the first time, and
 * again once the file was written since.
 */
export function togglePlayback(
  name: string,
  modified: string,
  track: string | null = null,
) {
  const file = holding(name, modified);
  if (file.state.track !== track) {
    change(file, track);
    play(file);
    return;
  }
  const element = heard(file);
  if (element && !element.paused) {
    element.pause();
  } else if (!file.state.loading) {
    play(file);
  }
}

/** Hear all of a file again, from where it is, when one of its tracks was. */
export function hearAll(name: string) {
  const file = held.get(name);
  if (file && file.state.track !== null && change(file, null)) {
    play(file);
  }
}

/**
 * Move a file to `position`, in seconds, and hear it by `track`. One whose audio is not read yet is read and plays from
 * there.
 */
export function seekPlayback(
  name: string,
  modified: string,
  position: number,
  track: string | null = null,
) {
  lastActive = name;
  const file = holding(name, modified);
  const goesOn = file.state.track !== track && change(file, track);
  const element = heard(file);
  show(file, { position });
  if (element) {
    element.currentTime = position;
    if (goesOn) {
      start(file, element);
    }
  } else if (!file.state.loading) {
    void load(file);
  }
}

/** Toggle whether a file loops when it finishes playing. */
export function toggleLoop(name: string) {
  const next = !looped.has(name);
  if (next) {
    looped.add(name);
  } else {
    looped.delete(name);
  }
  const file = held.get(name);
  if (file) {
    for (const element of file.elements.values()) {
      element.loop = next;
    }
    show(file, { loop: next });
  } else {
    notify();
  }
}

/** Pause a file if it is currently playing, without releasing its audio if another tab keeps it. */
export function pauseIfPlaying(name: string) {
  const file = held.get(name);
  if (file) {
    heard(file)?.pause();
  }
}

/** Pause whatever plays, for something else to be heard. */
export function pausePlayback() {
  for (const file of held.values()) {
    heard(file)?.pause();
  }
}

/**
 * Global Space transport: pause whatever is playing, else resume the last active clip in the current tab, else play
 * the first available clip in the current tab.
 */
export function toggleSpacePlayback(
  tabAudio: string[],
  files: ReadonlyMap<string, AudioSummary>,
) {
  for (const file of held.values()) {
    const element = heard(file);
    if (element && !element.paused) {
      element.pause();
      return;
    }
  }
  const candidate =
    lastActive && tabAudio.includes(lastActive) && files.has(lastActive)
      ? lastActive
      : tabAudio.find((name) => files.has(name));
  if (!candidate) {
    return;
  }
  const summary = files.get(candidate);
  if (summary) {
    const track = held.get(summary.name)?.state.track ?? null;
    togglePlayback(summary.name, summary.modified, track);
  }
}

/** Keep the audio of each file, and how it stands, under the name `after` gives it, so one that plays goes on. */
export function renamePlayback(after: (name: string) => string) {
  rekey(held, after);
  for (const [name, file] of held) {
    file.name = name;
  }
  const loops = [...looped].map(after);
  looped.clear();
  for (const name of loops) {
    looped.add(name);
  }
  lastActive = lastActive && after(lastActive);
  notify();
}

/** Let go of the audio of every file but those named. */
export function holdOnly(names: ReadonlySet<string>) {
  for (const name of [...held.keys()]) {
    if (!names.has(name)) {
      release(name);
    }
  }
  for (const name of [...looped]) {
    if (!names.has(name)) {
      looped.delete(name);
    }
  }
  if (lastActive && !names.has(lastActive)) {
    lastActive = null;
  }
}

/** Let go of all audio, for a workspace shown next. */
export function forgetPlayback() {
  holdOnly(new Set());
}

/** The name of the file currently playing, or null when nothing plays. */
function playingNameNow(): string | null {
  for (const [name, file] of held) {
    if (file.state.playing) {
      return name;
    }
  }
  return null;
}

/** The name of the file currently playing, or null. */
export function usePlayingName(): string | null {
  return useSyncExternalStore(subscribe, playingNameNow);
}

// Cached idle states per loop flag so useSyncExternalStore gets a stable reference when a file is not yet loaded.
const SILENT_LOOP: Playback = { ...SILENT, loop: true };

/** How a file's audio stands, rerendering as it plays. */
export function usePlayback(name: string): Playback {
  return useSyncExternalStore(
    subscribe,
    () => held.get(name)?.state ?? (looped.has(name) ? SILENT_LOOP : SILENT),
  );
}
