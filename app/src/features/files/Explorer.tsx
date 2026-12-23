import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";

import { Icon } from "@/components/ui/icon";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuTrigger,
} from "@/components/ui/menu";
import { NewDot } from "@/components/ui/new-dot";
import { INDENT } from "@/features/files/AudioRow";
import { readDrop } from "@/features/files/drops";
import { FileNameField } from "@/features/files/explorer/FileNameField";
import { boxed, only, stepped } from "@/features/files/explorer/selection";
import { useBox } from "@/features/files/explorer/useBox";
import { useDrag } from "@/features/files/explorer/useDrag";
import type { Explorer as Model } from "@/features/files/explorer/useExplorer";
import type { Entry, Row } from "@/features/files/tree";
import { baseName, folderOf, splitName, within } from "@/lib/paths";
import { cn } from "@/lib/utils";

function itemOf(list: HTMLElement, path: string): HTMLElement | null {
  return list.querySelector(`[data-path="${CSS.escape(path)}"]`);
}

/**
 * The audio as a file tree, one line an entry, with folders that open and close. A click on a file picks it, as for the
 * tab in view, or takes it out. Ctrl and Shift with a click, the arrow keys, and a box drawn from blank space select as in a
 * file manager. A name is typed in place, entries are dragged to another folder or cut, copied, and pasted there, and
 * files are dropped in from outside. `useExplorer` holds what it shows.
 */
export function Explorer({
  explorer,
  label,
  marked,
  fresh,
  line: fileLine,
  menu,
  onOpenApart,
  onSpace,
  takesFiles = true,
  children,
}: {
  explorer: Model;
  /** Names the tree, for a screen reader. */
  label: string;
  /** The files that show as picked, such as those of the tab in view. */
  marked: ReadonlySet<string>;
  /** The files made that the person has not looked at. A closed folder shows that it has one. */
  fresh: ReadonlySet<string>;
  /** What the line of a file says, with the field its name is being typed in when it is. */
  line: (path: string, naming: ReactNode) => ReactNode;
  /**
   * The items of the menu a right click opens: on an entry, which is then in the selection, or with null on the space
   * under the entries.
   */
  menu: (entry: Entry | null) => ReactNode;
  /** The middle button was clicked on a file. */
  onOpenApart?: (path: string) => void;
  /** Space was pressed on a file. */
  onSpace?: (path: string) => void;
  /** Whether files dragged in from outside are dropped into its folders, rather than on what it is in. */
  takesFiles?: boolean;
  /** Shows under the entries. */
  children?: ReactNode;
}) {
  const list = useRef<HTMLDivElement>(null);
  const { selection, order, editing } = explorer;
  const { box, start, drew } = useBox(list, (adding) => {
    const kept = adding ? selection : null;
    return (touched) => explorer.select(boxed(kept, touched));
  });
  const drag = useDrag(list, {
    take: explorer.take,
    folderAt: explorer.folderAt,
    allows: explorer.allows,
    onHold: explorer.hold,
    onDrop: explorer.putInto,
    onFiles: (transfer, folder) =>
      void readDrop(transfer).then((dropped) =>
        explorer.bring(dropped, folder),
      ),
  });
  const { dragging } = drag;
  // What the menu is about: the entry that was right clicked, or none for the space under the entries.
  const [menuOn, setMenuOn] = useState<Entry | null>(null);
  const { lead } = selection;
  // The one stop the Tab key makes in the tree: where the keys last were, or the top.
  const stop = lead ?? order[0] ?? null;

  // The keys move the focus with the selection, while the focus is in the tree and not in a name being typed.
  useEffect(() => {
    const element = list.current;
    const focused = document.activeElement;
    if (
      lead !== null &&
      element?.contains(focused) &&
      !(focused instanceof HTMLInputElement)
    ) {
      itemOf(element, lead)?.focus();
    }
  }, [lead]);

  const focusOn = (path: string) =>
    requestAnimationFrame(() => {
      if (list.current) {
        itemOf(list.current, path)?.focus();
      }
    });

  /** The entry an event in the tree is for. One from a menu, which React passes up from outside the tree, has none. */
  const entryOf = (event: MouseEvent | KeyboardEvent): string | null => {
    const target = event.target as HTMLElement;
    return event.currentTarget.contains(target)
      ? (target.closest<HTMLElement>("[data-path]")?.dataset.path ?? null)
      : null;
  };
  // A button in a line, and a name being typed, take their own.
  const inTree = (event: MouseEvent | KeyboardEvent) =>
    event.currentTarget.contains(event.target as Node) &&
    (event.target as HTMLElement).closest("input, button") === null;

  const clicked = (event: MouseEvent) => {
    if (!inTree(event) || drew() || drag.dragged()) {
      return;
    }
    const path = entryOf(event);
    if (path === null) {
      explorer.clear();
      list.current?.focus();
    } else if ((event.target as HTMLElement).closest("[data-toggle]")) {
      explorer.toggle(path);
    } else {
      explorer.click(path, {
        toggle: event.ctrlKey || event.metaKey,
        range: event.shiftKey,
      });
    }
  };

  // The middle button opens a file apart, as it opens a link in a browser, rather than scrolling.
  const middleClicked = (event: MouseEvent) => {
    const path = entryOf(event);
    if (
      event.button === 1 &&
      path !== null &&
      explorer.row(path)?.folder === false &&
      inTree(event)
    ) {
      onOpenApart?.(path);
    }
  };

  const menuOpened = (event: MouseEvent) => {
    // A name being typed keeps the menu a field has, to paste into it.
    if ((event.target as HTMLElement).closest("input") !== null) {
      event.stopPropagation();
      return;
    }
    const row = explorer.row(entryOf(event) ?? "");
    setMenuOn(row ? { path: row.path, folder: row.folder } : null);
    // A right click on an entry outside the selection selects it first, so the menu is about what looks picked.
    if (row && !selection.paths.has(row.path)) {
      explorer.select(only(row.path));
    }
  };

  const keys = (event: KeyboardEvent) => {
    if (!inTree(event) || event.altKey) {
      return;
    }
    const command = event.ctrlKey || event.metaKey;
    const at = lead === null ? undefined : explorer.row(lead);
    const step = (by: number) => stepped(selection, order, by);
    const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
    switch (command ? `Mod+${key}` : key) {
      case "ArrowDown":
        explorer.go(step(1), event.shiftKey);
        break;
      case "ArrowUp":
        explorer.go(step(-1), event.shiftKey);
        break;
      case "ArrowRight":
        if (at?.folder && !at.open) {
          explorer.toggle(at.path);
        } else if (at?.folder && folderOf(step(1) ?? "") === at.path) {
          explorer.go(step(1), false);
        }
        break;
      case "ArrowLeft":
        if (at?.folder && at.open) {
          explorer.toggle(at.path);
        } else if (at && folderOf(at.path) !== "") {
          explorer.go(folderOf(at.path), false);
        }
        break;
      case "Home":
        explorer.go(order[0] ?? null, event.shiftKey);
        break;
      case "End":
        explorer.go(order.at(-1) ?? null, event.shiftKey);
        break;
      case "Enter":
        if (at) {
          explorer.press(at.path);
        }
        break;
      case " ":
        if (!onSpace || !at || at.folder) {
          return;
        }
        onSpace(at.path);
        break;
      case "Mod+a":
        explorer.selectAll();
        break;
      case "Mod+x":
        explorer.clip(true);
        break;
      case "Mod+c":
        explorer.clip(false);
        break;
      case "Mod+v":
        explorer.paste();
        break;
      case "Escape":
        if (explorer.uncut()) {
          // Not for a dialog it is in, which the key would close.
          event.stopPropagation();
          break;
        }
        if (selection.paths.size === 0) {
          return;
        }
        explorer.clear();
        break;
      case "F2":
        if (lead !== null) {
          explorer.rename(lead);
        }
        break;
      // Keyboards without a Delete key, as on many Macs, delete with Command and Backspace, as Finder does.
      case "Delete":
      case "Mod+Backspace":
        if (event.shiftKey || (command && !event.metaKey)) {
          return;
        }
        explorer.remove();
        break;
      default:
        return;
    }
    event.preventDefault();
  };

  /** The name of an entry being typed, in place of the one it shows; none for the rest. */
  const nameField = (row: Row) => {
    if (editing?.path !== row.path) {
      return undefined;
    }
    const name = baseName(row.path);
    const [stem, extension] = row.folder ? [name, ""] : splitName(name);
    return (
      <FileNameField
        name={stem}
        extension={extension}
        onKeep={(typed, byKey) => {
          const kept = explorer.keep(typed);
          if (byKey && kept !== null) {
            focusOn(kept);
          }
        }}
        onDrop={(byKey) => {
          explorer.drop();
          if (byKey && editing.kind === "rename") {
            focusOn(row.path);
          }
        }}
      />
    );
  };

  const line = (row: Row) => {
    const selected = selection.paths.has(row.path);
    const naming = nameField(row);
    return (
      <div
        key={row.path}
        role="treeitem"
        aria-level={row.depth + 1}
        aria-selected={selected}
        aria-expanded={row.folder ? row.open : undefined}
        aria-checked={row.folder ? undefined : marked.has(row.path)}
        data-path={row.path}
        tabIndex={row.path === stop ? 0 : -1}
        style={{ paddingLeft: 8 + row.depth * INDENT }}
        className={cn(
          "group relative flex h-6.5 items-center gap-1 rounded-sm pr-1.5 whitespace-nowrap outline-none focus-visible:focus-ring",
          selected ? "bg-accent-soft" : "hover:bg-hover",
          // What was cut shows faded until it is pasted.
          explorer.isCut(row.path) && "opacity-50",
          // The folder a drop would land in is outlined.
          row.folder &&
            dragging?.into === row.path &&
            "ring-1 ring-accent ring-inset",
        )}
      >
        {row.folder ? (
          <>
            <span data-toggle aria-hidden className="-m-1 p-1">
              <Icon
                name="chevron"
                className={cn(
                  "text-ink-muted transition-transform",
                  !row.open && "-rotate-90",
                )}
              />
            </span>
            <span
              data-handle
              className={cn("flex min-w-0 items-center", naming && "flex-1")}
            >
              <Icon name="folder" className="mr-2 text-ink-muted" />
              {naming ?? (
                <span title={row.path} className="min-w-0 truncate">
                  {baseName(row.path)}
                </span>
              )}
            </span>
            {!row.open && [...fresh].some((path) => within(path, row.path)) && (
              <span className="ml-1 flex shrink-0">
                <NewDot />
              </span>
            )}
          </>
        ) : (
          fileLine(row.path, naming)
        )}
      </div>
    );
  };

  const carried = dragging?.paths ?? [];
  const one = carried.length === 1 ? explorer.row(carried[0]) : undefined;

  return (
    <ContextMenu>
      <ContextMenuTrigger
        ref={list}
        role="tree"
        aria-label={label}
        aria-multiselectable
        tabIndex={-1}
        onClick={clicked}
        onMouseDown={(event) => event.button === 1 && event.preventDefault()}
        onAuxClick={middleClicked}
        onContextMenuCapture={menuOpened}
        onKeyDown={keys}
        onPointerDown={(event) => {
          start(event);
          drag.start(event);
        }}
        onDragOver={(event) => takesFiles && drag.files.onDragOver(event)}
        onDragLeave={(event) => takesFiles && drag.files.onDragLeave(event)}
        onDrop={(event) => takesFiles && drag.files.onDrop(event)}
        className={cn(
          "relative min-h-0 flex-1 overflow-y-auto px-1.5 py-2 outline-none select-none",
          dragging?.into === "" && "ring-1 ring-accent ring-inset",
        )}
      >
        {explorer.rows.map(line)}
        {children}
        {box && (
          <div
            aria-hidden
            style={box}
            className="pointer-events-none absolute z-10 rounded-[2px] border border-accent bg-accent/15"
          />
        )}
      </ContextMenuTrigger>
      <ContextMenuContent>{menu(menuOn)}</ContextMenuContent>
      {carried.length > 0 &&
        // Over everything, where nothing the tree is in can clip it.
        createPortal(
          <div
            ref={(element) => drag.ghost(element)}
            aria-hidden
            className="pointer-events-none fixed top-0 left-0 z-50 flex h-7 max-w-56 items-center gap-2 rounded-sm border border-line bg-raised px-2 text-body whitespace-nowrap text-ink shadow-popover"
          >
            {dragging?.copy && <Icon name="add" className="text-accent-ink" />}
            {one ? (
              <>
                <Icon
                  name={one.folder ? "folder" : "waveform"}
                  className="text-ink-muted"
                />
                <span className="min-w-0 truncate">{baseName(one.path)}</span>
              </>
            ) : (
              `${carried.length} items`
            )}
          </div>,
          document.body,
        )}
    </ContextMenu>
  );
}
