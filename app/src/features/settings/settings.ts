import { useSyncExternalStore } from "react";

import {
  readAppSettings,
  saveAppSettings,
  type AppSettings,
} from "@/connection/api";
import type { Resizing } from "@/components/ui/dialog";
import { DEFAULT_APP_SETTINGS } from "@/connection/api.gen";
import { keep } from "@/connection/kept";
import { setThemePreference } from "@/styles/theme";

const store = keep<AppSettings>({
  // What shows until they are read, and when they cannot be.
  initial: DEFAULT_APP_SETTINGS,
  read: readAppSettings,
  save: saveAppSettings,
  what: "the settings",
  onChange: (settings) => setThemePreference(settings.theme),
});

/** Read the person's settings, before the view first paints so it opens in their theme and layout. */
export const loadSettings = store.load;

/** Change the settings at once, and save them once the person stops changing them. */
export const updateSettings = store.update;

/** The settings now, for what is done with them outside a component. */
export const settingsNow = (): AppSettings => store.snapshot().value;

// Another app open on this machine may have changed them, which shows here once this one gets focus.
window.addEventListener("focus", () => void store.load());

/** The size the person left the dialog named `name` at, for it to open at next. */
export function useDialogSize(name: string): Resizing {
  const { settings } = useSettings();
  return {
    kept: settings.dialogs[name],
    onKeep: (size) =>
      updateSettings((current) => {
        const dialogs = { ...current.dialogs };
        if (size === null) {
          delete dialogs[name];
        } else {
          dialogs[name] = size;
        }
        return { ...current, dialogs };
      }),
  };
}

export function useSettings(): { settings: AppSettings; error: string | null } {
  const { value, error } = useSyncExternalStore(
    store.subscribe,
    store.snapshot,
  );
  return { settings: value, error };
}
