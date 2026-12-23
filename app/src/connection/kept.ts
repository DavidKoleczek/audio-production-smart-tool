import { describe } from "@/connection/errors";

const SAVE_DELAY_MS = 400;

export type Kept<Value> = { value: Value; error: string | null };

/**
 * Something the server keeps for the person: it changes here at once, is saved once they stop changing it, and is read
 * again when asked, unless a change is on its way out.
 */
export function keep<Value>(options: {
  initial: Value;
  read: () => Promise<Value>;
  save: (value: Value) => Promise<Value>;
  /** Names it in the notice when it cannot be saved, such as "the settings". */
  what: string;
  /** Called with each value as it takes effect. */
  onChange?: (value: Value) => void;
  /** What the value here is once the server kept `kept`, as when the server numbers what it keeps. */
  saved?: (current: Value, kept: Value) => Value;
  /**
   * Whether a save failed because the server kept another since this one was read. The changes made here are then made
   * again on that one.
   */
  replaced?: (cause: unknown) => boolean;
}) {
  const listeners = new Set<() => void>();
  let state: Kept<Value> = { value: options.initial, error: null };
  let timer: ReturnType<typeof setTimeout> | undefined;
  // Changed here and not yet saved, or being saved: a read meanwhile would undo the change.
  let unsaved = false;
  let saving = 0;
  // The changes made here that the server is not known to have, in order.
  let waiting: ((current: Value) => Value)[] = [];
  // Counts the saves sent, so what was read before one is not taken for what the server keeps after it.
  let sent = 0;
  let lastSave: Promise<void> = Promise.resolve();
  // Counts the times the server came to keep it somewhere else, so an answer from the place before is dropped.
  let place = 0;

  const set = (next: Kept<Value>) => {
    state = next;
    options.onChange?.(next.value);
    for (const listener of listeners) {
      listener();
    }
  };

  const load = async (ready?: (value: Value) => Promise<void>) => {
    const asked = place;
    const before = sent;
    const stands = () =>
      !unsaved && saving === 0 && asked === place && before === sent;
    try {
      const value = await options.read();
      if (ready && stands()) {
        await ready(value);
      }
      if (stands()) {
        set({ ...state, value });
      }
    } catch {
      // What shows stands in until the next read.
    }
  };

  const save = async () => {
    // A save that waited behind another finds that one sent this change too.
    if (!unsaved) {
      return;
    }
    const at = place;
    const sending = waiting;
    waiting = [];
    unsaved = false;
    saving += 1;
    sent += 1;
    try {
      const kept = await options.save(state.value);
      if (at === place) {
        const value = options.saved?.(state.value, kept) ?? state.value;
        if (value !== state.value || state.error) {
          set({ value, error: null });
        }
      }
    } catch (cause) {
      if (at !== place) {
        return;
      }
      waiting = [...sending, ...waiting];
      if (options.replaced?.(cause)) {
        try {
          const read = await options.read();
          if (at === place) {
            const value = waiting.reduce<Value>(
              (made, change) => change(made),
              read,
            );
            set({ value, error: null });
            clearTimeout(timer);
            unsaved = true;
            queueSave();
          }
        } catch {
          // What shows stands in until the next read.
        }
        return;
      }
      set({
        ...state,
        error: `Could not save ${options.what}. ${describe(cause)}`,
      });
    } finally {
      // One for the place before was forgotten with it, so it holds back no read of this one.
      if (at === place) {
        saving -= 1;
      }
    }
  };

  /** Save after the save on its way, since the server refuses one that names what it kept before another. */
  const queueSave = () => {
    const at = place;
    lastSave = lastSave.then(() => (at === place ? save() : undefined));
  };

  // A change made just before the view goes away is saved now rather than lost with the timer.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden" && unsaved) {
      clearTimeout(timer);
      queueSave();
    }
  });

  return {
    /** Read it again. What is read takes effect once `ready` is done with it. */
    load,
    /** Change it at once, and save it once the person stops changing it. */
    update(change: (current: Value) => Value) {
      set({ ...state, value: change(state.value) });
      waiting.push(change);
      unsaved = true;
      clearTimeout(timer);
      timer = setTimeout(queueSave, SAVE_DELAY_MS);
    },
    /** Change it here for something the server does to it as well, so it is not saved from here. */
    follow(change: (current: Value) => Value) {
      const value = change(state.value);
      if (value !== state.value) {
        set({ ...state, value });
      }
      // One made before it may name what it changes, as a file that is renamed, so it is made again after that one.
      if (unsaved || saving > 0) {
        waiting.push(change);
      }
    },
    /**
     * Read it again once the server changed it as asked from here. A change made here meanwhile stands, as what `onto`
     * makes of it and what was read, and is saved as that.
     */
    async reread(onto: (current: Value, read: Value) => Value) {
      const asked = place;
      try {
        const read = await options.read();
        if (asked === place) {
          const changed = unsaved || saving > 0;
          set({ ...state, value: changed ? onto(state.value, read) : read });
        }
      } catch {
        // What shows stands in until the next read.
      }
    },
    /** Save a change still waiting now, and wait until the server has it, for a call that goes by what is kept. */
    async flush() {
      if (unsaved) {
        clearTimeout(timer);
        queueSave();
      }
      await lastSave;
    },
    /**
     * Forget it, as once the server keeps it somewhere else, until it is read from there. A change not yet saved was
     * for the place before, and is dropped.
     */
    forget() {
      clearTimeout(timer);
      unsaved = false;
      waiting = [];
      saving = 0;
      place += 1;
      lastSave = Promise.resolve();
      set({ value: options.initial, error: null });
    },
    subscribe(listener: () => void): () => void {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    snapshot: () => state,
  };
}
