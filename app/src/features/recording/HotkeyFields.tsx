import { useEffect, useState, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import {
  refreshHotkeys,
  useHotkeys,
  type HotkeyAction,
} from "@/features/recording/hotkeys";
import { updateSettings, useSettings } from "@/features/settings/settings";
import { poll } from "@/lib/poll";
import { cn } from "@/lib/utils";

const ACTIONS: { action: HotkeyAction; label: string }[] = [
  { action: "record_computer", label: "Record PC" },
  { action: "record_microphone", label: "Record mic" },
  { action: "stop_recording", label: "Stop recording" },
];
const PROBLEMS = {
  taken: "Another program, or another Audio Production app, uses these keys.",
  "used-twice": "These keys are used above.",
  "not-a-hotkey":
    "Use a function key other than F12, or two of Ctrl, Alt, and Shift with a letter or a number.",
};
// The keys are let go of for 2 seconds each time it is asked, so asking more often holds them.
const HOLD_MS = 500;
const MODIFIER_KEYS = ["Control", "Alt", "Shift", "Meta", "AltGraph"];

function modifiers({ ctrlKey, altKey, shiftKey }: KeyboardEvent): string[] {
  return [
    ...(ctrlKey ? ["Ctrl"] : []),
    ...(altKey ? ["Alt"] : []),
    ...(shiftKey ? ["Shift"] : []),
  ];
}

/** The key as the server names it. Letters and numbers are what they are with no modifiers, which `key` is not. */
function keyName({ key, nativeEvent }: KeyboardEvent): string {
  const letter = /^(?:Key|Digit)(.)$/.exec(nativeEvent.code)?.[1];
  if (letter === undefined) {
    return key === " " ? "Space" : key;
  }
  return /^[a-z0-9]$/i.test(key) ? key.toUpperCase() : letter;
}

/** Sets the keys that record and stop while the app runs, whatever program is in front, by pressing them. */
export function HotkeyFields() {
  const { settings } = useSettings();
  const hotkeys = useHotkeys();
  const [typing, setTyping] = useState<HotkeyAction | null>(null);
  const [held, setHeld] = useState<string[]>([]);

  useEffect(
    () =>
      poll(
        () => refreshHotkeys(typing !== null),
        typing === null ? undefined : HOLD_MS,
      ),
    [typing],
  );

  if (!hotkeys?.supported) {
    return null;
  }

  const stop = () => {
    setTyping(null);
    setHeld([]);
  };
  const keep = (action: HotkeyAction, keys: string | null) => {
    updateSettings((current) => ({
      ...current,
      hotkeys: { ...current.hotkeys, [action]: keys },
    }));
    stop();
  };
  const press = (action: HotkeyAction, event: KeyboardEvent) => {
    if (typing !== action || event.key === "Tab") {
      return;
    }
    // Every key is for the field: Escape does not close the settings, nor F5 load the app again.
    event.preventDefault();
    event.stopPropagation();
    if (MODIFIER_KEYS.includes(event.key)) {
      setHeld(modifiers(event));
    } else if (event.key === "Escape") {
      stop();
    } else if (event.key === "Backspace" || event.key === "Delete") {
      keep(action, null);
    } else {
      keep(action, [...modifiers(event), keyName(event)].join("+"));
    }
  };

  return (
    <div className="px-2 pb-2.5">
      <p className="mb-1.5 text-label text-ink-muted">Hotkeys</p>
      <ul className="flex flex-col gap-1.5">
        {ACTIONS.map(({ action, label }) => {
          const keys = settings.hotkeys[action];
          const problem = hotkeys.problems[action];
          const shown =
            typing === action
              ? held.length > 0
                ? `${held.join("+")}+`
                : "Press keys"
              : (keys ?? "None");
          return (
            <li key={action}>
              <div className="flex items-center justify-between gap-2">
                <span>{label}</span>
                <Button
                  variant="secondary"
                  size="sm"
                  aria-label={`${label}: ${shown}`}
                  aria-pressed={typing === action}
                  onClick={() => setTyping(action)}
                  onBlur={stop}
                  onKeyDown={(event) => press(action, event)}
                  onKeyUp={(event) =>
                    typing === action && setHeld(modifiers(event))
                  }
                  className={cn(
                    "min-w-32 mono-value",
                    typing === action
                      ? "border-accent-ink bg-accent-soft hover:bg-accent-soft"
                      : keys === null && "text-ink-muted",
                  )}
                >
                  {shown}
                </Button>
              </div>
              {problem && typing !== action && (
                <p role="alert" className="mt-1 text-caption text-danger">
                  {PROBLEMS[problem]}
                </p>
              )}
            </li>
          );
        })}
      </ul>
      {typing !== null && (
        <p className="mt-1.5 text-caption text-ink-muted">
          Backspace for none. Escape to leave it as it was.
        </p>
      )}
    </div>
  );
}
