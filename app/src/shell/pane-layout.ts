import type { PaneLayout } from "@/connection/api";

/** A side pane beside the tabs. */
export type Pane = "files" | "chat";

/** What shows where there is room for one pane at a time. */
export type NarrowPane = "audio" | "chat";

/** A pane as the settings keep it, from its width now; a closed pane keeps the width it comes back at. */
export function paneLayout(width: number, before: PaneLayout): PaneLayout {
  return width > 0 ? { open: true, size: width } : { ...before, open: false };
}
