import {
  useState,
  type ComponentProps,
  type PointerEvent,
  type ReactNode,
} from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { NewDot } from "@/components/ui/new-dot";
import { Notice } from "@/components/ui/notice";
import { ProgressBar } from "@/components/ui/progress-bar";
import { Tooltip } from "@/components/ui/tooltip";
import type { AppMaking, AudioSummary } from "@/connection/api";
import {
  seekPlayback,
  toggleLoop,
  togglePlayback,
  usePlayback,
} from "@/features/player/playback";
import { ProgramLanes } from "@/features/player/ProgramLanes";
import { timecode } from "@/features/player/timecode";
import { Waveform } from "@/features/player/Waveform";
import { useWaveform } from "@/features/player/waveforms";
import { baseName, folderOf } from "@/lib/paths";
import { useElapsed } from "@/lib/time";
import { cn } from "@/lib/utils";

/** A file's name, with its folder on a quiet line above so the filename keeps the full header width. */
function Name({ name, isNew }: { name: string; isNew?: boolean }) {
  const folder = folderOf(name);
  return (
    <div title={name} className="flex min-w-0 flex-1 flex-col">
      {folder && (
        <span className="truncate text-caption text-ink-muted">{folder}/</span>
      )}
      <span className="flex min-w-0 items-center gap-1.5">
        <span className="truncate leading-5 font-medium">{baseName(name)}</span>
        {isNew && <NewDot />}
      </span>
    </div>
  );
}

/**
 * A row of a tab in track-header layout: a compact left track header (drag grip, name, close, and transport) beside a
 * full-height right lane for its waveform or status, and what goes with them below both. Stacks vertically when the
 * tab pane is narrow.
 */
function Row({
  name,
  isNew,
  active,
  dragging,
  onPress,
  onDragStart,
  onRemove,
  headerFooter,
  lane,
  below,
  ...props
}: Omit<ComponentProps<"li">, "onDragStart" | "children"> & {
  name: string;
  /** Whether the person has not looked at it since it was made. */
  isNew?: boolean;
  active?: boolean;
  dragging?: boolean;
  /** Anything in the row was pressed. */
  onPress?: () => void;
  /** Left out for one that stays where it is. */
  onDragStart?: (event: PointerEvent) => void;
  /** Left out for one that cannot be taken out of the tab. */
  onRemove?: () => void;
  /** Controls along the bottom of the left track header. */
  headerFooter: ReactNode;
  /** Content filling the right lane beside the track header. */
  lane: ReactNode;
  below?: ReactNode;
}) {
  return (
    <li
      data-audio={name}
      onPointerDown={(event) => {
        onPress?.();
        if (
          (event.target as HTMLElement).closest(
            "button, canvas, [role=alert]",
          ) === null
        ) {
          onDragStart?.(event);
        }
      }}
      className={cn(
        "group/row relative flex flex-col overflow-hidden rounded-lg border bg-panel outline-none select-none focus-visible:focus-ring [&_button]:cursor-default",
        onDragStart && "cursor-grab",
        dragging
          ? "z-20 cursor-grabbing border-accent-ink bg-raised shadow-popover"
          : active
            ? "border-line-control"
            : "border-line",
      )}
      {...props}
    >
      <div className="flex flex-col @lg:flex-row">
        <div className="flex shrink-0 flex-col justify-between gap-2.5 border-b border-line p-2.5 @lg:w-72 @lg:border-r @lg:border-b-0">
          <div className="flex min-w-0 items-start gap-1.5">
            <Icon
              name="grip"
              className={cn(
                "mt-0.5 text-ink-faint transition-colors group-hover/row:text-ink-muted",
                // Its room is kept, so the name stays where it is once the row can be dragged.
                !onDragStart && "invisible",
              )}
            />
            <Name name={name} isNew={isNew} />
            {onRemove && (
              <Tooltip content="Remove from tab">
                <Button
                  size="sm"
                  icon
                  aria-label={`Remove ${baseName(name)} from the tab`}
                  onClick={onRemove}
                  className="-mt-0.5 text-ink-muted hover:text-ink"
                >
                  <Icon name="close" />
                </Button>
              </Tooltip>
            )}
          </div>
          <div className="flex items-center gap-2">{headerFooter}</div>
        </div>
        <div className="flex min-h-18 min-w-0 flex-1 flex-col justify-center bg-field">
          {lane}
        </div>
      </div>
      {below}
    </li>
  );
}

/**
 * One file of a tab: a compact left track header with drag grip, name, remove, play/pause, live timecode, and loop
 * toggle, paired with a full-height waveform lane. A recording of the computer's audio has the programs that played in it
 * below. Its audio is read when it is first played, and the button shows that it is on its way.
 */
export function Player({
  file,
  isNew,
  madeIn,
  dragging,
  onPress,
  onShowChat,
  onDragStart,
  onSaved,
  onRemove,
  below,
}: {
  file: AudioSummary;
  /** Whether the person has not looked at it since it was made. */
  isNew: boolean;
  /** The title of the chat that made it, if one did. */
  madeIn: string | null;
  dragging?: boolean;
  /** Anything in its row was pressed. */
  onPress: () => void;
  onShowChat: () => void;
  onDragStart?: (event: PointerEvent) => void;
  /** What a program played in it was saved as the file named. */
  onSaved: (name: string) => void;
  onRemove: () => void;
  /** What else goes along the bottom of its row. */
  below?: ReactNode;
}) {
  const { name, modified, tracks } = file;
  const { view, error } = useWaveform(name, modified);
  const playback = usePlayback(name);
  const [hoverPosition, setHoverPosition] = useState<number | null>(null);
  const problem = error ?? playback.error;
  // Whether all of it is heard, and not one of its programs.
  const whole = playback.track === null;
  const playing = whole && playback.playing;
  const loading = whole && playback.loading;
  const shownPosition =
    hoverPosition ??
    (playback.playing || playback.position > 0 ? playback.position : null);

  return (
    <Row
      name={name}
      isNew={isNew}
      active={playback.playing}
      dragging={dragging}
      onPress={onPress}
      onDragStart={onDragStart}
      onRemove={onRemove}
      // So a click on the row lets Space play it.
      tabIndex={-1}
      onKeyDown={(event) => {
        // Space on a button presses the button.
        if (
          event.key === " " &&
          (event.target as HTMLElement).closest("button") === null
        ) {
          event.preventDefault();
          togglePlayback(name, modified, playback.track);
        }
      }}
      headerFooter={
        <>
          <Button
            variant={playing ? "primary" : "secondary"}
            size="lg"
            icon
            aria-label={`${playing ? "Pause" : "Play"} ${baseName(name)}`}
            aria-busy={loading}
            onClick={() => togglePlayback(name, modified)}
          >
            {loading ? (
              <LoadingMark />
            ) : (
              <Icon name={playing ? "pause" : "play"} size={20} />
            )}
          </Button>
          <span className="min-w-0 flex-1 truncate mono-value text-ink-muted">
            {view && (
              <>
                {shownPosition !== null && (
                  <>
                    <span className="text-ink">
                      {timecode(shownPosition, view.duration_seconds)}
                    </span>
                    {" / "}
                  </>
                )}
                {timecode(view.duration_seconds)}
              </>
            )}
          </span>
          {madeIn !== null && (
            <Tooltip content={`Made in the chat "${madeIn}"`}>
              <Button
                size="sm"
                icon
                aria-label={`Open the chat that made ${baseName(name)}`}
                onClick={onShowChat}
                className="text-ink-muted hover:text-ink"
              >
                <Icon name="chat" />
              </Button>
            </Tooltip>
          )}
          <Tooltip content={playback.loop ? "Stop looping" : "Loop"}>
            <Button
              size="sm"
              icon
              aria-label={`${playback.loop ? "Stop looping" : "Loop"} ${baseName(name)}`}
              aria-pressed={playback.loop}
              onClick={() => toggleLoop(name)}
              className={cn(!playback.loop && "text-ink-muted")}
            >
              <Icon name="loop" />
            </Button>
          </Tooltip>
        </>
      }
      lane={
        <>
          {/* The waveform fills the lane so clicking in its left margin resets cleanly to 0. */}
          {!error && (
            <div className="relative h-18 w-full @lg:h-auto @lg:min-h-22 @lg:flex-1">
              {view ? (
                <Waveform
                  peaks={view.peaks}
                  duration={view.duration_seconds}
                  position={playback.position}
                  playing={playback.playing}
                  heard={whole}
                  label={baseName(name)}
                  onSeek={(position) => seekPlayback(name, modified, position)}
                  onHover={setHoverPosition}
                />
              ) : (
                <div className="flex size-full items-center px-3">
                  <span className="h-0.5 w-full bg-line" />
                </div>
              )}
            </div>
          )}
          {problem && (
            <div className="p-2.5">
              <Notice>{problem}</Notice>
            </div>
          )}
        </>
      }
      below={
        <>
          {tracks.length > 0 && (
            <ProgramLanes
              file={file}
              playback={playback}
              onHover={setHoverPosition}
              onSaved={onSaved}
            />
          )}
          {below}
        </>
      }
    />
  );
}

/**
 * A take on its way, in the place and at the size of the player it becomes: how long ElevenLabs has been at it, and the
 * prompt it is made from.
 */
export function MakingPlayer({
  making,
  take,
}: {
  making: AppMaking;
  /** Which of the sound's takes it is, counting from 1. */
  take: number;
}) {
  const { id, name, prompt, takes, started } = making;
  const elapsed = useElapsed(started);
  return (
    <Row
      name={takes > 1 ? `${name}, take ${take}` : name}
      aria-busy
      data-making={id}
      data-fixed=""
      headerFooter={
        <>
          <Button
            variant="secondary"
            size="lg"
            icon
            disabled
            aria-label={`Making ${baseName(name)}`}
          >
            <LoadingMark size={12} />
          </Button>
          <span className="min-w-0 flex-1 truncate mono-value text-ink-muted">
            Making <span className="text-ink">{elapsed}</span>
          </span>
        </>
      }
      lane={
        <div className="relative h-18 w-full @lg:h-auto @lg:min-h-22 @lg:flex-1">
          <ProgressBar className="inset-x-3 top-1/2 -translate-y-1/2" />
        </div>
      }
      below={
        prompt && (
          <p
            title={prompt}
            className="flex h-7 shrink-0 items-center gap-1.5 border-t border-line px-2.5 text-label"
          >
            {/* Where its chevron will be. */}
            <span className="w-4 shrink-0" />
            <span className="shrink-0">
              {making.kind === "speech" ? "Transcript" : "Prompt"}
            </span>
            <span className="min-w-0 truncate font-normal text-ink-muted">
              {prompt}
            </span>
          </p>
        )
      }
    />
  );
}

/** A file of a tab that is no longer in the workspace, which can only be taken out of the tab. */
export function MissingPlayer({
  name,
  dragging,
  onDragStart,
  onRemove,
}: {
  name: string;
  dragging?: boolean;
  onDragStart?: (event: PointerEvent) => void;
  onRemove: () => void;
}) {
  return (
    <Row
      name={name}
      dragging={dragging}
      onDragStart={onDragStart}
      onRemove={onRemove}
      headerFooter={
        <>
          <span className="grid size-9 shrink-0 place-items-center">
            <Icon name="warning" size={20} className="text-danger" />
          </span>
          <span className="text-label text-danger">Missing file</span>
        </>
      }
      lane={
        <p className="px-3.5 py-2.5 text-ink-muted">
          This file is no longer there. It may have been moved or deleted
          outside the app. Remove it from the tab, or put the file back.
        </p>
      }
    />
  );
}
