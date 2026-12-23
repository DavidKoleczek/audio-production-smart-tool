import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Segmented } from "@/components/ui/segmented";
import { Tooltip } from "@/components/ui/tooltip";
import { RecordingIndicators } from "@/features/recording/RecordingIndicators";
import { SettingsMenu } from "@/features/settings/SettingsMenu";
import { WorkspacePicker } from "@/features/workspaces/WorkspacePicker";
import {
  folderName,
  refreshWorkspaces,
  useWorkspaces,
} from "@/features/workspaces/workspaces";
import { APP_NAME } from "@/lib/brand";
import type { Breakpoint } from "@/shell/breakpoint";
import { NotRunning } from "@/shell/NotRunning";
import type { NarrowPane, Pane } from "@/shell/pane-layout";
import { AppMark, Wordmark } from "@/shell/Wordmark";

const PANE_LABELS: Record<Pane, string> = {
  files: "Your audio",
  chat: "Chat",
};

function Divider() {
  return <span aria-hidden className="mx-1 h-5 w-px shrink-0 bg-line" />;
}

/** The workspace the app shows, by its folder's name, opening the workspaces to switch to; its icon alone when narrow. */
function WorkspaceSwitcher({ compact }: { compact: boolean }) {
  const { shown } = useWorkspaces();
  const [open, setOpen] = useState(false);
  const name = shown === null ? "Workspace" : folderName(shown);
  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        // Another app may have opened, or a folder gone, since they were read.
        if (next) {
          void refreshWorkspaces();
        }
      }}
    >
      <Tooltip content={shown ?? "Workspace"}>
        <PopoverTrigger
          render={
            <Button
              size="sm"
              icon={compact}
              aria-label={`Workspace: ${name}`}
              className={compact ? undefined : "min-w-0 shrink"}
            />
          }
        >
          <Icon name="folder" />
          {!compact && (
            <>
              <span className="min-w-0 truncate text-body font-medium">
                {name}
              </span>
              <Icon name="chevron" className="text-ink-muted" />
            </>
          )}
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent
        label="Workspaces"
        align="start"
        className="w-90 max-w-[calc(100vw-16px)]"
      >
        <p className="px-2 pt-1 pb-1.5 text-label text-ink-muted">Workspaces</p>
        <WorkspacePicker onPicked={() => setOpen(false)} />
      </PopoverContent>
    </Popover>
  );
}

function PaneToggle({
  pane,
  open,
  onToggle,
}: {
  pane: Pane;
  open: boolean;
  onToggle: (pane: Pane) => void;
}) {
  const label = PANE_LABELS[pane];
  return (
    <Tooltip content={label} keys={pane === "files" ? "[" : "]"}>
      <Button
        size="sm"
        icon
        aria-label={label}
        aria-pressed={open}
        onClick={() => onToggle(pane)}
      >
        <Icon name={pane === "files" ? "sidebar-left" : "sidebar-right"} />
      </Button>
    </Tooltip>
  );
}

/** The bar along the top: the brand, the workspace, and the app's controls. */
export function TopBar({
  breakpoint,
  files,
  panes,
  onTogglePane,
  narrowPane,
  onNarrowPane,
  onExpand,
}: {
  breakpoint: Breakpoint;
  /** Picks the files of the tab in view, where Your audio has no room beside the tabs. */
  files: ReactNode;
  panes: Record<Pane, boolean>;
  onTogglePane: (pane: Pane) => void;
  narrowPane: NarrowPane;
  onNarrowPane: (pane: NarrowPane) => void;
  /** Asks the host for fullscreen; absent when the view is fullscreen already, or the host has no such mode. */
  onExpand?: () => void;
}) {
  return (
    <header className="flex h-11 shrink-0 items-center gap-2 border-b border-line bg-panel pr-2 pl-3">
      {breakpoint === "narrow" ? (
        <AppMark label={APP_NAME} />
      ) : (
        <h1 className="flex shrink-0 items-center gap-2">
          <AppMark />
          <Wordmark />
        </h1>
      )}
      {breakpoint !== "narrow" && <Divider />}
      <WorkspaceSwitcher compact={breakpoint === "narrow"} />
      {breakpoint !== "wide" && files}
      <span className="flex-1" />
      <RecordingIndicators onShow={() => onNarrowPane("audio")} />
      <NotRunning compact={breakpoint === "narrow"} />
      {breakpoint === "narrow" && (
        <Segmented
          label="Show"
          size="sm"
          value={narrowPane}
          onChange={onNarrowPane}
          options={[
            { value: "audio", label: "Audio" },
            { value: "chat", label: "Chat" },
          ]}
        />
      )}
      {breakpoint === "wide" && (
        <PaneToggle pane="files" open={panes.files} onToggle={onTogglePane} />
      )}
      {breakpoint !== "narrow" && (
        <PaneToggle pane="chat" open={panes.chat} onToggle={onTogglePane} />
      )}
      <SettingsMenu />
      {onExpand && (
        <Tooltip content="Expand">
          <Button size="sm" icon aria-label="Expand" onClick={onExpand}>
            <Icon name="expand" />
          </Button>
        </Tooltip>
      )}
    </header>
  );
}
