import { useEffect, useRef, type PointerEvent } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import { Tooltip } from "@/components/ui/tooltip";
import { preciseTimecode } from "@/features/player/timecode";
import { useHotkey } from "@/features/recording/hotkeys";
import {
  endRecording,
  foundRecording,
  SOURCE_ICONS,
  sourceLabel,
  togglePause,
  useRecordings,
  useTenthSeconds,
  type Live,
} from "@/features/recording/recordings";
import { RecordingWave } from "@/features/recording/RecordingWave";
import { baseName } from "@/lib/paths";
import { cn } from "@/lib/utils";

/** How long a recording is, with the hours and minutes it does not have yet faint. */
function Elapsed({ recording }: { recording: Live }) {
  const seconds = useTenthSeconds(recording);
  const time = preciseTimecode(seconds, true);
  const faint = /^(00:)*/.exec(time)![0];
  return (
    <span role="timer" aria-label="Recorded" className="mono-timecode">
      <span className="text-ink-faint">{faint}</span>
      {time.slice(faint.length)}
    </span>
  );
}

/**
 * A file of a tab while it is being recorded: its waveform as it comes, and under it what it is of, how long it is, and
 * the buttons that stop and pause it. It gives way to the file's player once it is stopped.
 */
export function RecordingRow({
  recording,
  dragging,
  onDragStart,
}: {
  recording: Live;
  dragging?: boolean;
  onDragStart?: (event: PointerEvent) => void;
}) {
  const row = useRef<HTMLLIElement>(null);
  const { stopping, wanted } = useRecordings();
  const { id, name, workspace, source, paused, error } = recording;
  const ending = recording.stopping || stopping.has(id);
  const sought = wanted?.name === name && wanted.workspace === workspace;
  const label = sourceLabel(recording);
  const stopKeys = useHotkey("stop_recording");

  useEffect(() => {
    if (sought) {
      row.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
      foundRecording();
    }
  }, [sought]);

  return (
    <li
      ref={row}
      data-audio={name}
      onPointerDown={(event) => {
        if (
          (event.target as HTMLElement).closest("button, [role=alert]") === null
        ) {
          onDragStart?.(event);
        }
      }}
      className={cn(
        "relative flex cursor-grab flex-col overflow-hidden rounded-lg border bg-panel select-none [&_button]:cursor-default",
        dragging
          ? "z-20 cursor-grabbing border-accent-ink bg-raised shadow-popover"
          : "border-line-control",
      )}
    >
      {error === null ? (
        <div className="relative h-52 bg-field">
          <RecordingWave recording={recording} />
        </div>
      ) : (
        <div className="bg-field p-2.5">
          <Notice
            title="The recording stopped early."
            onDismiss={() => void endRecording(recording)}
          >
            {error} What was recorded until then is saved.
          </Notice>
        </div>
      )}
      <div className="grid grid-cols-2 items-center gap-x-4 gap-y-2 border-t border-line px-3 py-2.5 @lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
        <span
          title={label}
          className="flex min-w-0 items-center gap-1.5 text-ink-muted"
        >
          <Icon name={SOURCE_ICONS[source]} />
          <span className="truncate">{label}</span>
        </span>
        <div className="flex items-center justify-center gap-4 @max-lg:order-first @max-lg:col-span-2">
          {error === null && (
            <Tooltip content="Stop and save" keys={stopKeys}>
              <Button
                variant="secondary"
                size="lg"
                icon
                aria-label="Stop recording"
                aria-busy={ending}
                disabled={ending}
                onClick={() => void endRecording(recording)}
              >
                {ending ? (
                  <LoadingMark />
                ) : (
                  <Icon name="stop-filled" size={20} />
                )}
              </Button>
            </Tooltip>
          )}
          <Elapsed recording={recording} />
          {error === null && (
            <Tooltip content={paused ? "Resume" : "Pause"}>
              <Button
                variant="secondary"
                size="lg"
                icon
                aria-label={paused ? "Resume recording" : "Pause recording"}
                disabled={ending}
                onClick={() => togglePause(recording)}
              >
                <Icon
                  name={paused ? "record" : "pause"}
                  size={20}
                  className={cn(paused && "text-danger")}
                />
              </Button>
            </Tooltip>
          )}
        </div>
        <span title={name} className="min-w-0 truncate text-right">
          {baseName(name)}
        </span>
      </div>
    </li>
  );
}
