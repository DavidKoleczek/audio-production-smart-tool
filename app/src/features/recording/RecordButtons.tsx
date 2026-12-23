import { useEffect } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Tooltip } from "@/components/ui/tooltip";
import {
  defaultName,
  refreshDevices,
  useDevices,
} from "@/features/recording/devices";
import { refreshHotkeys, useHotkey } from "@/features/recording/hotkeys";
import {
  SOURCE_ICONS,
  startRecording,
  useRecordings,
  type Source,
} from "@/features/recording/recordings";
import { useSettings } from "@/features/settings/settings";

function RecordButton({
  source,
  label,
  about,
}: {
  source: Source;
  label: string;
  /** What is recorded, in full. */
  about: string;
}) {
  const { recordings, starting } = useRecordings();
  const keys = useHotkey(
    source === "computer" ? "record_computer" : "record_microphone",
  );
  const going = recordings.some(
    (each) => each.source === source && each.error === null,
  );
  const begun = starting.has(source);

  return (
    <Tooltip content={about} keys={keys}>
      <Button
        size="sm"
        aria-label={label}
        aria-busy={begun}
        disabled={begun || going}
        // The system's default microphone may be another since it was read.
        onPointerEnter={() => source === "microphone" && void refreshDevices()}
        onClick={() => void startRecording(source)}
      >
        {begun ? (
          <LoadingMark />
        ) : (
          <Icon
            name={SOURCE_ICONS[source]}
            className={going ? undefined : "text-danger"}
          />
        )}
        <span className="@max-xl/strip:hidden">{label}</span>
      </Button>
    </Tooltip>
  );
}

/** Start a recording, which goes in the tab in view: one button for what the computer plays, one for the microphone. */
export function RecordButtons() {
  const { settings } = useSettings();
  const { connected } = useDevices();
  const microphone =
    settings.recording_device?.name ??
    defaultName(connected) ??
    "the system's default microphone";

  useEffect(() => void refreshHotkeys(), []);

  return (
    <div className="mx-1.5 my-auto flex shrink-0 items-center gap-0.5">
      <RecordButton
        source="computer"
        label="Record PC"
        about="Record everything the PC plays"
      />
      <RecordButton
        source="microphone"
        label="Record mic"
        about={`Record ${microphone}`}
      />
    </div>
  );
}
