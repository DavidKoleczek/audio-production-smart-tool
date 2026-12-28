import {
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";

import { Icon } from "@/components/ui/icon";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuTrigger,
  MenuItem,
} from "@/components/ui/menu";
import { GROUP_LABEL } from "@/components/ui/popup";
import type { SpeechTagGroup } from "@/connection/api";
import { settingsNow } from "@/features/settings/settings";
import {
  deleteDeliveryTag,
  effectiveTagGroups,
  locateTag,
  moveDeliveryTag,
  restoreTagGroups,
  SAVED_TAG_GROUP,
} from "@/features/speech/tags";
import { cn } from "@/lib/utils";

// How far the pointer must move before a press on a tag chip turns into a drag.
const DRAG_SLACK = 4;

type DragGhost = {
  tag: string;
  x: number;
  y: number;
};

/** Compute the target group label and insertion index under `(clientX, clientY)` inside `container`. */
function dropTargetAt(
  container: HTMLElement,
  draggedTag: string,
  clientX: number,
  clientY: number,
): { group: string; index: number } | null {
  const groupEls = [
    ...container.querySelectorAll<HTMLElement>("[data-tag-group]"),
  ];
  if (groupEls.length === 0) {
    return null;
  }
  let targetGroupEl = groupEls[0];
  let bestDistance = Number.POSITIVE_INFINITY;
  for (const el of groupEls) {
    const rect = el.getBoundingClientRect();
    if (clientY >= rect.top - 6 && clientY <= rect.bottom + 6) {
      targetGroupEl = el;
      break;
    }
    const distance =
      clientY < rect.top ? rect.top - clientY : clientY - rect.bottom;
    if (distance < bestDistance) {
      bestDistance = distance;
      targetGroupEl = el;
    }
  }
  const groupLabel = targetGroupEl.dataset.tagGroup;
  if (!groupLabel) {
    return null;
  }
  const key = draggedTag.toLowerCase();
  const chips = [
    ...targetGroupEl.querySelectorAll<HTMLElement>("[data-tag-chip]"),
  ].filter((el) => (el.dataset.tagName ?? "").toLowerCase() !== key);

  let index = 0;
  for (const chip of chips) {
    const rect = chip.getBoundingClientRect();
    const beforeRow = rect.bottom < clientY;
    const sameRowLeft =
      clientY >= rect.top &&
      clientY <= rect.bottom &&
      clientX > rect.left + rect.width / 2;
    if (beforeRow || sameRowLeft) {
      index += 1;
    }
  }
  return { group: groupLabel, index };
}

/**
 * Grouped delivery tag chips shared by the tag palette and caret-anchored `[` picker.
 * Click inserts a tag, right-click opens a context menu to delete it, and click-and-drag reorganizes tags within or
 * across groups, persisting every change to app settings.
 */
export function TagGroups({
  groups,
  onPick,
  activeTag = null,
  activeChipRef,
  draggable = true,
  preserveFocus = false,
  onMenuOpenChange,
}: {
  groups: readonly SpeechTagGroup[];
  onPick: (tag: string) => void;
  /** Currently keyboard-highlighted tag (for the inline `[` picker). */
  activeTag?: string | null;
  /** Ref attached to the active chip so keyboard navigation can keep it scrolled in view. */
  activeChipRef?: RefObject<HTMLButtonElement | null>;
  /** Whether click-and-drag reorganizing is enabled (disabled while showing a filtered subset). */
  draggable?: boolean;
  /** Keep focus on the transcript textarea on left pointer press (for the inline `[` picker). */
  preserveFocus?: boolean;
  /** Called when a chip's right-click menu opens or closes. */
  onMenuOpenChange?: (open: boolean) => void;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const justDragged = useRef(false);
  const [ghost, setGhost] = useState<DragGhost | null>(null);

  const startDrag = (tag: string, event: ReactPointerEvent<HTMLElement>) => {
    if (event.button !== 0) {
      return;
    }
    if (preserveFocus) {
      event.preventDefault();
    }
    if (!draggable) {
      return;
    }
    const container = containerRef.current;
    if (!container) {
      return;
    }
    const startX = event.clientX;
    const startY = event.clientY;
    const chipRect = event.currentTarget.getBoundingClientRect();
    const grabX = startX - chipRect.left;
    const grabY = startY - chipRect.top;
    const pointerId = event.pointerId;
    const before = settingsNow().speech_tag_groups;
    let begun = false;
    let captured = false;

    const end = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("keydown", onKey, true);
      if (captured && container.isConnected) {
        try {
          container.releasePointerCapture(pointerId);
        } catch {
          // Capture may already have ended if the browser cancelled the pointer.
        }
      }
      if (!begun) {
        return;
      }
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      setGhost(null);
      setTimeout(() => {
        justDragged.current = false;
      });
    };

    const cancel = () => {
      if (begun) {
        restoreTagGroups(before);
      }
      end();
    };

    const onKey = (keyEvent: KeyboardEvent) => {
      if (keyEvent.key === "Escape") {
        keyEvent.preventDefault();
        keyEvent.stopPropagation();
        cancel();
      }
    };

    const move = (moving: PointerEvent) => {
      if ((moving.buttons & 1) === 0) {
        end();
        return;
      }
      if (!begun) {
        if (
          Math.hypot(moving.clientX - startX, moving.clientY - startY) <
          DRAG_SLACK
        ) {
          return;
        }
        begun = true;
        justDragged.current = true;
        document.body.style.cursor = "grabbing";
        document.body.style.userSelect = "none";
        if (container.isConnected) {
          try {
            container.setPointerCapture(pointerId);
            captured = true;
          } catch {
            // Continue tracking on window even if capture is rejected.
          }
        }
        window.addEventListener("keydown", onKey, true);
      }
      setGhost({
        tag,
        x: moving.clientX - grabX,
        y: moving.clientY - grabY,
      });
      const target = dropTargetAt(
        container,
        tag,
        moving.clientX,
        moving.clientY,
      );
      if (!target) {
        return;
      }
      const current = locateTag(
        effectiveTagGroups(settingsNow().speech_tag_groups),
        tag,
      );
      if (
        !current ||
        current.group !== target.group ||
        current.index !== target.index
      ) {
        moveDeliveryTag(tag, target.group, target.index);
      }
    };

    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", cancel);
  };

  return (
    <div ref={containerRef} className="flex flex-col gap-2.5">
      {groups.map((group) => {
        const isSavedGroup = group.label === SAVED_TAG_GROUP;
        return (
          <div
            key={group.label}
            data-tag-group={group.label}
            className="flex flex-col gap-1"
          >
            <p className={cn(GROUP_LABEL, "px-0")}>{group.label}</p>
            <div className="flex flex-wrap gap-1">
              {group.tags.map((tag) => {
                const isDragging =
                  ghost !== null &&
                  ghost.tag.toLowerCase() === tag.toLowerCase();
                const isActive =
                  activeTag !== null &&
                  activeTag.toLowerCase() === tag.toLowerCase();
                return (
                  <ContextMenu key={tag} onOpenChange={onMenuOpenChange}>
                    <ContextMenuTrigger
                      render={
                        <button
                          ref={isActive ? activeChipRef : undefined}
                          type="button"
                          role={activeTag !== null ? "option" : undefined}
                          aria-selected={
                            activeTag !== null ? isActive : undefined
                          }
                          data-tag-chip=""
                          data-tag-name={tag}
                          onPointerDown={(event) => startDrag(tag, event)}
                          onMouseDown={(event) => {
                            if (preserveFocus && event.button === 0) {
                              event.preventDefault();
                            }
                          }}
                          onClick={() => {
                            if (!justDragged.current) {
                              onPick(tag);
                            }
                          }}
                          className={cn(
                            "inline-flex h-6 cursor-default items-center rounded-sm border px-1.5 font-mono text-caption transition-colors select-none focus-visible:focus-ring focus-visible:outline-none",
                            isDragging
                              ? "border-dashed border-accent-ink bg-accent-soft/40 text-accent-ink opacity-35"
                              : isActive
                                ? "border-accent-ink/45 bg-accent-soft text-accent-ink"
                                : isSavedGroup
                                  ? "border-accent-ink/30 bg-accent-soft/65 text-ink hover:border-accent-ink/50 hover:text-accent-ink"
                                  : "border-line bg-field text-ink hover:border-line-control hover:bg-hover",
                          )}
                        >
                          [{tag}]
                        </button>
                      }
                    />
                    <ContextMenuContent className="min-w-32">
                      <MenuItem
                        onClick={() => deleteDeliveryTag(tag)}
                        className="text-danger"
                      >
                        <Icon name="delete" />
                        Delete
                      </MenuItem>
                    </ContextMenuContent>
                  </ContextMenu>
                );
              })}
            </div>
          </div>
        );
      })}
      {ghost &&
        createPortal(
          <span
            aria-hidden
            style={{ left: ghost.x, top: ghost.y }}
            className="pointer-events-none fixed z-50 inline-flex h-6 items-center rounded-sm border border-accent-ink bg-accent-soft px-1.5 font-mono text-caption text-accent-ink shadow-popover select-none"
          >
            [{ghost.tag}]
          </span>,
          document.body,
        )}
    </div>
  );
}
