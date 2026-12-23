import { useEffect, useRef, useState } from "react";

/** A name typed in place of the one a tab or a chat shows. Enter, or leaving the field, keeps it. Escape drops it. */
export function NameField({
  name,
  onKeep,
  onDrop,
}: {
  /** The name as the field starts, all of it selected. */
  name: string;
  /** Called with the name typed, and whether a key kept it rather than the field being left. */
  onKeep: (typed: string, byKey: boolean) => void;
  onDrop: () => void;
}) {
  const [value, setValue] = useState(name);
  const input = useRef<HTMLInputElement>(null);
  // Keeping or dropping the name takes the field away, which a browser may report as the field being left.
  const settled = useRef(false);

  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);

  const settle = (keep: boolean, byKey: boolean) => {
    if (settled.current) {
      return;
    }
    settled.current = true;
    if (keep) {
      onKeep(value, byKey);
    } else {
      onDrop();
    }
  };

  return (
    <input
      ref={input}
      value={value}
      aria-label="Name"
      spellCheck={false}
      autoComplete="off"
      onChange={(event) => setValue(event.target.value)}
      onKeyDown={(event) => {
        // The keys are the field's while a name is typed, not those of what it is in.
        event.stopPropagation();
        if (event.key === "Enter") {
          settle(true, true);
        } else if (event.key === "Escape") {
          settle(false, true);
        }
      }}
      onBlur={() => settle(true, false)}
      className="rounded-xs -mx-1 h-5 min-w-12 flex-1 border border-ink bg-panel px-0.75 font-normal text-ink outline-none select-text"
    />
  );
}
