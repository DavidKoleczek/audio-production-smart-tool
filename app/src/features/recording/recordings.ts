import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import type { IconName } from "@/components/ui/icon";
import {
  pauseRecording,
  readRecordings,
  recordAudio,
  resumeRecording,
  stopRecording,
  type AppRecording,
  type AppRecordings,
} from "@/connection/api";
import { AppError, describe } from "@/connection/errors";
import { isOnline, onOnlineChange } from "@/connection/online";
import { showSaved } from "@/features/files/listing";
import { settingsNow } from "@/features/settings/settings";
import { poll } from "@/lib/poll";

export type Source = AppRecording["source"];

/** A recording as it was last heard of, in seconds by the computer's clock. */
export type Live = AppRecording & {
  heard: number;
  /** When it would have started to be as long as it is, had it never been paused. */
  began: number;
  /** Whether that is by what it said of itself since it last went on, and not by when it was asked to. */
  timed: boolean;
  /** How long it was as it was paused or stopped here, which it shows as from then on; null while it goes on. */
  held: number | null;
};

type State = {
  /** Those going in any workspace, and those that ended early, oldest first. */
  recordings: Live[];
  /** What is being started. */
  starting: ReadonlySet<Source>;
  /** Those being stopped, by their ids. */
  stopping: ReadonlySet<string>;
  /** The one to bring into view once its workspace shows. */
  wanted: { workspace: string; name: string } | null;
  error: string | null;
};

// How often the recordings are read: often enough to draw one that is in view, else to say how long each is.
const DRAWN_MS = 100;
const IDLE_MS = 1000;
// How much later a recording may seem to have begun each second, for a device whose clock is slower than the computer's.
const DRIFT = 0.001;

const listeners = new Set<() => void>();
let state: State = {
  recordings: [],
  starting: new Set(),
  stopping: new Set(),
  wanted: null,
  error: null,
};
// Counts what was asked of the recordings, so what was read before is not taken for how they are after it.
let asked = 0;
// The recordings something was asked of that is not answered yet, by their ids, each with what `asked` was then. Until
// it is, they show as they will be after it.
const unanswered = new Map<string, number>();
// How many hotkeys had failed when that was last read, null until it is, so one from before the view opened is not told.
let failures: number | null = null;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function set(next: Partial<State>) {
  state = { ...state, ...next };
  for (const listener of listeners) {
    listener();
  }
}

function live(recording: AppRecording, heard: number): Live {
  const before = state.recordings.find(({ id }) => id === recording.id);
  if (before && unanswered.has(before.id)) {
    const { paused, began, timed, held } = before;
    return { ...recording, paused, heard, began, timed, held };
  }
  // One stopped with a hotkey is held once that is heard of.
  const held =
    recording.paused || recording.stopping
      ? (before?.held ??
        (before && recording.stopping ? secondsAt(before, heard) : null))
      : null;
  const goesOn = before && !before.paused && !recording.paused;
  const { elapsed_seconds } = recording;
  if (elapsed_seconds === null) {
    return goesOn
      ? { ...recording, heard, began: before.began, timed: before.timed, held }
      : {
          ...recording,
          heard,
          began: heard - recording.seconds,
          timed: false,
          held,
        };
  }
  // The answer took more or less long to come each time, so the quickest says best when it began.
  const seems = heard - elapsed_seconds;
  const began =
    goesOn && before.timed
      ? Math.min(before.began + (heard - before.heard) * DRIFT, seems)
      : seems;
  return { ...recording, heard, began, timed: true, held };
}

/** Show a recording as `next` has it from now on. */
function update(id: string, next: Partial<Live>) {
  set({
    recordings: state.recordings.map((each) =>
      each.id === id ? { ...each, ...next } : each,
    ),
  });
}

/** Say why what a hotkey was just pressed for was not done. */
function tell(failure: AppRecordings["hotkey_failure"]) {
  const before = failures;
  failures = failure?.number ?? 0;
  if (failure && before !== null && failures > before) {
    const why = describe(new AppError(failure.message, failure.reason));
    set({ error: `That hotkey didn't work. ${why}` });
  }
}

/** Show the recordings as the server answered, unless more was asked of them since `at`. */
async function take({ recordings, hotkey_failure }: AppRecordings, at: number) {
  tell(hotkey_failure);
  const heard = Date.now() / 1000;
  const ids = new Set(recordings.map(({ id }) => id));
  const saved = state.recordings.filter(({ id }) => !ids.has(id));
  if (saved.length > 0) {
    await showSaved(saved);
  }
  if (at === asked && (recordings.length > 0 || state.recordings.length > 0)) {
    const { wanted } = state;
    const going = recordings.some(
      ({ workspace, name }) =>
        workspace === wanted?.workspace && name === wanted.name,
    );
    set({
      recordings: recordings.map((each) => live(each, heard)),
      wanted: going ? wanted : null,
    });
  }
}

async function refresh(): Promise<void> {
  const at = asked;
  try {
    await take(await readRecordings(), at);
  } catch {
    // What shows stands in until the next read.
  }
}

/**
 * Take in the recordings started since they were last read, as by a hotkey, and return the names of those in
 * `workspace`.
 */
export async function meetRecordings(
  workspace: string,
): Promise<ReadonlySet<string>> {
  const at = asked;
  try {
    const { recordings } = await readRecordings();
    const heard = Date.now() / 1000;
    const started = recordings.filter(
      ({ id }) => !state.recordings.some((each) => each.id === id),
    );
    if (at === asked && started.length > 0) {
      set({
        recordings: [
          ...state.recordings,
          ...started.map((each) => live(each, heard)),
        ],
      });
    }
  } catch {
    // What shows stands in until the next read.
  }
  return new Set(
    state.recordings
      .filter((each) => each.workspace === workspace)
      .map(({ name }) => name),
  );
}

// The recordings end with the server, so their clocks stand still until it says how they are.
onOnlineChange(() => {
  if (!isOnline()) {
    const now = Date.now() / 1000;
    set({
      recordings: state.recordings.map((each) => ({
        ...each,
        held: secondsAt(each, now),
      })),
    });
  }
});

/** Do what `ask` does to a recording, which shows as `next` until then, and show them all as it left them. */
async function change(
  id: string,
  next: Partial<Live>,
  ask: () => Promise<AppRecordings>,
) {
  asked += 1;
  const at = asked;
  unanswered.set(id, at);
  set({ error: null });
  update(id, next);
  const answered = () => {
    if (unanswered.get(id) === at) {
      unanswered.delete(id);
    }
  };
  try {
    const answer = await ask();
    answered();
    await take(answer, at);
  } catch (cause) {
    answered();
    set({ error: describe(cause) });
  }
}

/** Record `source` into the app's workspace, the microphone from the one picked in the settings. */
export async function startRecording(source: Source) {
  set({ starting: new Set([...state.starting, source]), error: null });
  const device =
    source === "microphone" ? settingsNow().recording_device : null;
  try {
    const recording = await recordAudio({ source, device: device?.id });
    asked += 1;
    const { id, workspace, name } = recording;
    set({
      recordings: [
        // It may have been read before this call returned.
        ...state.recordings.filter((each) => each.id !== id),
        live(recording, Date.now() / 1000),
      ],
      wanted: { workspace, name },
    });
  } catch (cause) {
    set({ error: `Could not start recording. ${describe(cause)}` });
  } finally {
    set({
      starting: new Set([...state.starting].filter((each) => each !== source)),
    });
  }
}

export function togglePause(recording: Live) {
  const { id, paused } = recording;
  const now = Date.now() / 1000;
  const length = secondsAt(recording, now);
  void (paused
    ? change(
        id,
        { paused: false, held: null, began: now - length, timed: false },
        () => resumeRecording(id),
      )
    : change(id, { paused: true, held: length }, () => pauseRecording(id)));
}

/** End a recording and save it, or take away one that ended early. */
export async function endRecording(recording: Live) {
  const { id } = recording;
  const held = secondsAt(recording, Date.now() / 1000);
  set({ stopping: new Set([...state.stopping, id]) });
  await change(id, { held }, () => stopRecording(id));
  set({ stopping: new Set([...state.stopping].filter((each) => each !== id)) });
}

/** Bring a recording into view, once its workspace shows. */
export function wantRecording({ workspace, name }: Live) {
  set({ wanted: { workspace, name } });
}

/** The recording wanted is in view. */
export function foundRecording() {
  set({ wanted: null });
}

export function dismissRecordingError() {
  set({ error: null });
}

export function useRecordings(): State {
  return useSyncExternalStore(subscribe, () => state);
}

/** The files being recorded in `workspace`, by their names. */
export function useRecordingNames(
  workspace: string | undefined,
): ReadonlySet<string> {
  const { recordings } = useRecordings();
  return new Set(
    recordings
      .filter((each) => each.workspace === workspace && each.error === null)
      .map(({ name }) => name),
  );
}

/** Read the recordings over and over, often while one is `drawn`. Call it in one place, since each call polls. */
export function usePolledRecordings(drawn: boolean) {
  useEffect(() => poll(refresh, drawn ? DRAWN_MS : IDLE_MS), [drawn]);
}

/** How long a recording is at `now`, in seconds by the computer's clock. */
export function secondsAt(recording: Live, now: number): number {
  const { seconds, paused, error, began, held } = recording;
  if (error !== null) {
    return seconds;
  }
  return held ?? (paused ? seconds : Math.max(0, now - began));
}

/** Whether a recording's clock is currently advancing. */
export function isAdvancing(recording: Live): boolean {
  return (
    recording.error === null && recording.held === null && !recording.paused
  );
}

/** Advance a displayed length smoothly toward `secondsAt(recording, now)` without stepping backwards. */
export function advanceRecordedSeconds(
  before: number,
  recording: Live,
  now: number,
  took: number,
): number {
  const target = secondsAt(recording, now);
  return target - before > 1
    ? target
    : Math.max(before, Math.min(target, before + took * 2));
}

/** How long a recording is, updating only when the displayed tenth of a second changes. */
export function useTenthSeconds(recording: Live): number {
  const latest = useRef(recording);
  const smooth = useRef({
    id: recording.id,
    seconds: secondsAt(recording, recording.heard),
  });
  const [shown, setShown] = useState(() => ({
    id: recording.id,
    seconds: secondsAt(recording, recording.heard),
  }));
  const advancing = isAdvancing(recording);
  // Only changes while paused/stopped so 10 Hz polls never tear down the active timer.
  const frozenTarget = advancing ? null : secondsAt(recording, recording.heard);

  useLayoutEffect(() => {
    latest.current = recording;
    if (smooth.current.id !== recording.id) {
      smooth.current = {
        id: recording.id,
        seconds: secondsAt(recording, recording.heard),
      };
    }
  }, [recording]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let last = Date.now() / 1000;
    const step = () => {
      const now = Date.now() / 1000;
      const took = Math.max(0, now - last);
      last = now;
      const current = latest.current;
      const next = advanceRecordedSeconds(
        smooth.current.seconds,
        current,
        now,
        took,
      );
      smooth.current = { id: current.id, seconds: next };
      setShown((before) =>
        before.id === current.id &&
        Math.floor(before.seconds * 10) === Math.floor(next * 10)
          ? before
          : { id: current.id, seconds: next },
      );
      if (isAdvancing(current)) {
        const untilNextTenth = (Math.floor(next * 10) + 1) / 10 - next;
        timer = setTimeout(
          step,
          Math.max(16, Math.min(100, Math.ceil(untilNextTenth * 1000))),
        );
      } else if (secondsAt(current, now) - next > 0.005) {
        timer = setTimeout(step, 16);
      }
    };
    timer = setTimeout(step, 0);
    return () => clearTimeout(timer);
  }, [advancing, recording.id, frozenTarget]);

  return shown.id === recording.id
    ? shown.seconds
    : secondsAt(recording, recording.heard);
}

/** How long a recording is in whole seconds, ticking once per second rather than every animation frame. */
export function useWholeSeconds(recording: Live): number {
  const latest = useRef(recording);
  const [ticked, setTicked] = useState(() => ({
    id: recording.id,
    whole: Math.floor(secondsAt(recording, recording.heard)),
  }));
  const advancing = isAdvancing(recording);

  useLayoutEffect(() => {
    latest.current = recording;
  }, [recording]);

  useEffect(() => {
    if (!advancing) {
      return;
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = () => {
      const current = latest.current;
      const elapsed = secondsAt(current, Date.now() / 1000);
      const whole = Math.floor(elapsed);
      setTicked({ id: current.id, whole });
      const delayMs = Math.max(16, Math.ceil((whole + 1 - elapsed) * 1000));
      timer = setTimeout(tick, delayMs);
    };
    const elapsed = secondsAt(latest.current, Date.now() / 1000);
    const delayMs = Math.max(
      0,
      Math.ceil((Math.floor(elapsed) + 1 - elapsed) * 1000),
    );
    timer = setTimeout(tick, delayMs);
    return () => clearTimeout(timer);
  }, [advancing, recording.id]);

  const heardWhole = Math.floor(secondsAt(recording, recording.heard));
  return advancing && ticked.id === recording.id
    ? Math.max(ticked.whole, heardWhole)
    : heardWhole;
}

/** The icon of what is recorded. */
export const SOURCE_ICONS: Record<Source, IconName> = {
  computer: "computer-audio",
  microphone: "microphone",
};

/** What a recording is of, for the person: the microphone by its name. */
export function sourceLabel({ source, device }: AppRecording): string {
  return source === "computer" ? "PC audio" : (device ?? "Microphone");
}
