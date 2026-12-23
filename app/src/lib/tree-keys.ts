import {
  useState,
  type FocusEvent,
  type KeyboardEvent,
  type RefObject,
} from "react";

/** A line of a tree, for the keys: `parent` is the line it is under, and `open` is null for one nothing is under. */
export type TreeRow = {
  id: string;
  parent: string | null;
  open: boolean | null;
};

/**
 * The arrow keys, Home, End, and Enter in a tree, as in a file manager. Each line has its id in `data-row`, and is the
 * one stop the Tab key makes in the tree when `isStop`: where the focus last was, or the top.
 */
export function useTreeKeys(
  tree: RefObject<HTMLElement | null>,
  rows: TreeRow[],
  onToggle: (id: string, open: boolean) => void,
  onPress: (id: string) => void,
) {
  const [lead, setLead] = useState<string | null>(null);
  const at = Math.max(
    0,
    rows.findIndex((row) => row.id === lead),
  );

  const go = (row: TreeRow | undefined) => {
    if (row) {
      tree.current
        ?.querySelector<HTMLElement>(`[data-row="${CSS.escape(row.id)}"]`)
        ?.focus();
    }
  };

  const onFocus = (event: FocusEvent) => {
    const row = event.target.closest<HTMLElement>("[data-row]");
    setLead(row?.dataset.row ?? null);
  };

  const onKeyDown = (event: KeyboardEvent) => {
    const row = rows.at(at);
    if (
      !row ||
      event.altKey ||
      event.ctrlKey ||
      event.metaKey ||
      // A button in a line takes its own keys.
      (event.target as HTMLElement).closest("button") !== null
    ) {
      return;
    }
    switch (event.key) {
      case "ArrowDown":
        go(rows[at + 1]);
        break;
      case "ArrowUp":
        go(rows[at - 1]);
        break;
      case "ArrowRight":
        if (row.open === false) {
          onToggle(row.id, true);
        } else if (rows.at(at + 1)?.parent === row.id) {
          go(rows[at + 1]);
        }
        break;
      case "ArrowLeft":
        if (row.open) {
          onToggle(row.id, false);
        } else {
          go(rows.find((each) => each.id === row.parent));
        }
        break;
      case "Home":
        go(rows[0]);
        break;
      case "End":
        go(rows.at(-1));
        break;
      case "Enter":
        onPress(row.id);
        break;
      default:
        return;
    }
    event.preventDefault();
  };

  return {
    onFocus,
    onKeyDown,
    isStop: (id: string) => rows.at(at)?.id === id,
  };
}
