import { Dialog as DialogPrimitive } from "@base-ui/react/dialog";
import {
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent,
  type ReactNode,
  type RefObject,
} from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import type { DialogSize } from "@/connection/api";
import { cn } from "@/lib/utils";

export const Dialog = DialogPrimitive.Root;

/** The size the person gave a dialog, and what keeps another. */
export type Resizing = {
  /** Undefined for the dialog's own. */
  kept: DialogSize | undefined;
  /** Takes null for the dialog's own. */
  onKeep: (size: DialogSize | null) => void;
};

const OWN_SIZE: DialogSize = { width: null, height: null };
// The least a dialog is made by its edges, where the view leaves room for it.
const LEAST = { width: 480, height: 320 };
// Each edge and corner a dialog is resized by, and which way dragging it out makes the dialog larger.
const EDGES = [
  { id: "n", x: 0, y: -1, at: "inset-x-3 -top-1 h-2 cursor-ns-resize" },
  { id: "s", x: 0, y: 1, at: "inset-x-3 -bottom-1 h-2 cursor-ns-resize" },
  { id: "w", x: -1, y: 0, at: "inset-y-3 -left-1 w-2 cursor-ew-resize" },
  { id: "e", x: 1, y: 0, at: "inset-y-3 -right-1 w-2 cursor-ew-resize" },
  { id: "nw", x: -1, y: -1, at: "-top-1 -left-1 size-4 cursor-nwse-resize" },
  { id: "ne", x: 1, y: -1, at: "-top-1 -right-1 size-4 cursor-nesw-resize" },
  { id: "sw", x: -1, y: 1, at: "-bottom-1 -left-1 size-4 cursor-nesw-resize" },
  { id: "se", x: 1, y: 1, at: "-right-1 -bottom-1 size-4 cursor-nwse-resize" },
];

/** The custom properties a dialog has its size from, which index.css keeps from what is in it. */
function sizeStyle({ width, height }: DialogSize): Record<string, string> {
  return { "--dialog-width": `${width}px`, "--dialog-height": `${height}px` };
}

function resize(popup: HTMLElement, size: DialogSize) {
  for (const [name, value] of Object.entries(sizeStyle(size))) {
    popup.style.setProperty(name, value);
  }
}

/**
 * The edges and corners of a dialog, which resize it by dragging. Double-click puts it back to its own size, as it does
 * for a pane.
 */
function ResizeEdges({
  size,
  onDrag,
  onKeep,
}: {
  size: DialogSize;
  /** The size a drag starts from; null once it is over. */
  onDrag: (size: DialogSize | null) => void;
  /** The size to keep; null for the dialog's own. */
  onKeep: (size: DialogSize | null) => void;
}) {
  const drag = useRef<{
    popup: HTMLElement;
    from: { x: number; y: number };
    start: { width: number; height: number };
    most: { width: number; height: number };
    latest: DialogSize | null;
  } | null>(null);

  const start = (
    event: PointerEvent<HTMLElement>,
    edge: (typeof EDGES)[number],
  ) => {
    const popup = event.currentTarget.parentElement;
    const viewport = popup?.parentElement;
    if (event.button !== 0 || !popup || !viewport) {
      return;
    }
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    const room = getComputedStyle(viewport);
    // Sized in pixels from here on, so a move only has to change them.
    onDrag({
      width: edge.x ? popup.offsetWidth : size.width,
      height: edge.y ? popup.offsetHeight : size.height,
    });
    drag.current = {
      popup,
      from: { x: event.clientX, y: event.clientY },
      start: { width: popup.offsetWidth, height: popup.offsetHeight },
      most: {
        width:
          viewport.clientWidth -
          parseFloat(room.paddingLeft) -
          parseFloat(room.paddingRight),
        height:
          viewport.clientHeight -
          parseFloat(room.paddingTop) -
          parseFloat(room.paddingBottom),
      },
      latest: null,
    };
  };

  const move = (event: PointerEvent, edge: (typeof EDGES)[number]) => {
    const current = drag.current;
    if (!current) {
      return;
    }
    // The dialog stays centered, so it grows by twice what the edge moves for the edge to stay under the pointer.
    const grown = (side: "width" | "height", by: number) =>
      Math.round(
        Math.min(
          current.most[side],
          Math.max(LEAST[side], current.start[side] + by * 2),
        ),
      );
    const { x, y } = current.from;
    current.latest = {
      width: edge.x ? grown("width", edge.x * (event.clientX - x)) : size.width,
      height: edge.y
        ? grown("height", edge.y * (event.clientY - y))
        : size.height,
    };
    // Straight on the element, since rendering it on every move falls behind the pointer.
    resize(current.popup, current.latest);
  };

  const end = () => {
    const latest = drag.current?.latest;
    drag.current = null;
    if (latest) {
      onKeep(latest);
    }
    onDrag(null);
  };

  return (
    <>
      {EDGES.map((edge) => (
        <span
          key={edge.id}
          aria-hidden
          onPointerDown={(event) => start(event, edge)}
          onPointerMove={(event) => move(event, edge)}
          onPointerUp={end}
          onPointerCancel={end}
          onDoubleClick={() => onKeep(null)}
          className={cn("absolute z-10 touch-none max-sm:hidden", edge.at)}
        />
      ))}
      <span
        aria-hidden
        className="pointer-events-none absolute right-1 bottom-1 size-2 border-r border-b border-line-control max-sm:hidden"
      />
    </>
  );
}

/**
 * A dialog over a scrim, with its title and a close button on top; it fills the view under 640px. With `resizing`, its
 * edges and corners resize it.
 */
export function DialogContent({
  title,
  subtitle,
  resizing,
  initialFocus,
  finalFocus,
  keepMounted = false,
  className,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  /** For a dialog that can be resized. */
  resizing?: Resizing;
  initialFocus?: RefObject<HTMLElement | null>;
  /** Where focus goes once it closes, in place of what opened it. */
  finalFocus?: RefObject<HTMLElement | null>;
  /** Keeps what is in it, such as a draft, while it is closed. */
  keepMounted?: boolean;
  /** Its own size among the rest, which it has until it is resized. */
  className?: string;
  children: ReactNode;
}) {
  const [dragged, setDragged] = useState<DialogSize | null>(null);
  const size = dragged ?? resizing?.kept ?? OWN_SIZE;
  return (
    <DialogPrimitive.Portal keepMounted={keepMounted}>
      <DialogPrimitive.Backdrop
        // Over the dialog it was opened from too.
        forceRender
        className="fixed inset-0 z-50 bg-scrim transition-opacity data-ending-style:opacity-0 data-starting-style:opacity-0"
      />
      <DialogPrimitive.Viewport className="fixed inset-0 z-50 flex items-center justify-center sm:p-6">
        <DialogPrimitive.Popup
          initialFocus={initialFocus}
          finalFocus={finalFocus}
          style={sizeStyle(size) as CSSProperties}
          className={cn(
            "relative flex max-h-full w-full flex-col bg-raised text-ink shadow-popover transition-[opacity,scale] outline-none data-ending-style:scale-98 data-ending-style:opacity-0 data-starting-style:scale-98 data-starting-style:opacity-0 max-sm:h-full sm:rounded-lg",
            className,
            size.width !== null && "sm:w-(--dialog-width) sm:max-w-full",
            size.height !== null && "sm:h-(--dialog-height)",
          )}
        >
          <div className="flex min-h-0 flex-auto flex-col overflow-hidden sm:rounded-lg">
            <header className="flex shrink-0 items-start gap-3 border-b border-line py-3.5 pr-3 pl-5">
              <div className="min-w-0 flex-1">
                <DialogPrimitive.Title className="text-title">
                  {title}
                </DialogPrimitive.Title>
                {subtitle && (
                  <DialogPrimitive.Description className="truncate mono-annotation text-ink-muted">
                    {subtitle}
                  </DialogPrimitive.Description>
                )}
              </div>
              <DialogPrimitive.Close
                render={<Button icon aria-label="Close" />}
              >
                <Icon name="close" size={20} />
              </DialogPrimitive.Close>
            </header>
            {children}
          </div>
          {resizing && (
            <ResizeEdges
              size={size}
              onDrag={setDragged}
              onKeep={resizing.onKeep}
            />
          )}
        </DialogPrimitive.Popup>
      </DialogPrimitive.Viewport>
    </DialogPrimitive.Portal>
  );
}

export function DialogFooter({
  className,
  children,
}: {
  className?: string;
  children: ReactNode;
}) {
  return (
    <footer
      className={cn(
        "flex shrink-0 flex-wrap items-center gap-2 border-t border-line py-3 pr-4 pl-5",
        className,
      )}
    >
      {children}
    </footer>
  );
}
