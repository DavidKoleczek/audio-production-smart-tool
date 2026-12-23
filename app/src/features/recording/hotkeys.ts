import { useSyncExternalStore } from "react";

import { readHotkeys, type AppHotkeys } from "@/connection/api";
import { useSettings } from "@/features/settings/settings";

/** What a hotkey does, whatever program is in front. */
export type HotkeyAction = keyof AppHotkeys["problems"];

const listeners = new Set<() => void>();
// Null until read.
let state: AppHotkeys | null = null;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Read whether the hotkeys work. With `hold` they are let go of for a moment, so the keys of one can be typed here. */
export async function refreshHotkeys(hold = false): Promise<void> {
  try {
    state = await readHotkeys(hold);
  } catch {
    // What shows stands in until the next read.
    return;
  }
  for (const listener of listeners) {
    listener();
  }
}

/** Whether the hotkeys work, as last read. */
export function useHotkeys(): AppHotkeys | null {
  return useSyncExternalStore(subscribe, () => state);
}

/** The keys that do `action` now, to show beside its button; none when they do not work. */
export function useHotkey(action: HotkeyAction): string | undefined {
  const { settings } = useSettings();
  const hotkeys = useHotkeys();
  return hotkeys?.supported && hotkeys.problems[action] === null
    ? (settings.hotkeys[action] ?? undefined)
    : undefined;
}
