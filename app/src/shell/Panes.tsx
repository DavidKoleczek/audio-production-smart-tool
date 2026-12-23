import {
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import {
  Group,
  Panel,
  useGroupRef,
  type Layout,
  type PanelImperativeHandle,
} from "react-resizable-panels";

import { ResizeHandle } from "@/components/ui/resizable";
import type { AppLayout, PaneLayout } from "@/connection/api";
import { paneLayout, type Pane } from "@/shell/pane-layout";

const FILES = { min: 200, default: 300 };
const TABS_MIN = 360;
const CHAT_WIDE = { min: 340, default: 408 };
const CHAT_MEDIUM = { min: 300, default: 0.42 };

/** A side pane's width in pixels as the person left it, 0 when closed. */
function pixels(pane: PaneLayout, fallback: number): number {
  return pane.open ? (pane.size ?? fallback) : 0;
}

/** The panes as the settings keep them, as percentages of the width they have now. Your audio has one when `wide`. */
function layoutAt(
  wide: boolean,
  layout: AppLayout,
  width: number,
): Layout | undefined {
  if (width <= 0) {
    return undefined;
  }
  const chat =
    (pixels(
      layout.chat,
      wide ? CHAT_WIDE.default : CHAT_MEDIUM.default * width,
    ) /
      width) *
    100;
  if (!wide) {
    return { tabs: 100 - chat, chat };
  }
  const files = (pixels(layout.files, FILES.default) / width) * 100;
  return { files, tabs: 100 - files - chat, chat };
}

/**
 * Your audio and Chat on either side of the tabs, resizable and collapsible. Without `files`, as where the view is
 * not wide, the tabs have Chat alone beside them. A side pane opens as far as the person drags it, up to what leaves
 * the tabs 360px.
 */
export function Panes({
  layout,
  width,
  files,
  tabs,
  chat,
  panels,
  onChanged,
}: {
  layout: AppLayout;
  /** The view's width. */
  width: number;
  files?: ReactNode;
  tabs: ReactNode;
  chat: ReactNode;
  panels: Record<Pane, RefObject<PanelImperativeHandle | null>>;
  /** The side panes after a change, as the settings keep them, and whether the person made the change. */
  onChanged: (layout: AppLayout, user: boolean) => void;
}) {
  const wide = files !== undefined;
  // Read once: the group takes its layout from here only as it mounts.
  const [start] = useState(() => layoutAt(wide, layout, width));
  const group = useGroupRef();
  const element = useRef<HTMLDivElement>(null);
  // As another app open on this machine changes the layout, which shows here once this one gets focus.
  useLayoutEffect(() => {
    const wanted = layoutAt(wide, layout, element.current?.offsetWidth ?? 0);
    if (wanted) {
      group.current?.setLayout(wanted);
    }
  }, [wide, layout, group]);
  return (
    <Group
      orientation="horizontal"
      defaultLayout={start}
      groupRef={group}
      elementRef={element}
      onLayoutChanged={(changed, meta) => {
        const across = element.current?.offsetWidth ?? 0;
        const kept = (pane: Pane) =>
          paneLayout(
            Math.round(((changed[pane] ?? 0) / 100) * across),
            layout[pane],
          );
        onChanged(
          { files: wide ? kept("files") : layout.files, chat: kept("chat") },
          meta.isUserInteraction,
        );
      }}
      className="min-h-0 flex-1"
    >
      {wide && (
        <>
          <Panel
            id="files"
            panelRef={panels.files}
            collapsible
            collapsedSize={0}
            minSize={FILES.min}
            defaultSize={FILES.default}
            groupResizeBehavior="preserve-pixel-size"
            className="h-full"
          >
            {files}
          </Panel>
          <ResizeHandle label="Resize Your audio" />
        </>
      )}
      <Panel id="tabs" minSize={TABS_MIN} className="h-full">
        {tabs}
      </Panel>
      <ResizeHandle label="Resize Chat" />
      <Panel
        id="chat"
        panelRef={panels.chat}
        collapsible
        collapsedSize={0}
        minSize={wide ? CHAT_WIDE.min : CHAT_MEDIUM.min}
        defaultSize={wide ? CHAT_WIDE.default : `${CHAT_MEDIUM.default * 100}%`}
        groupResizeBehavior={wide ? "preserve-pixel-size" : undefined}
        className="h-full"
      >
        {chat}
      </Panel>
    </Group>
  );
}
