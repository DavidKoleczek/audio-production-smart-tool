import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Tooltip } from "@/components/ui/tooltip";
import { timecode } from "@/features/player/timecode";
import { RecordingDot } from "@/features/recording/RecordingDot";
import {
  sourceLabel,
  useRecordings,
  useWholeSeconds,
  wantRecording,
  type Live,
} from "@/features/recording/recordings";
import { openWorkspace, useWorkspaces } from "@/features/workspaces/workspaces";

function Indicator({
  recording,
  onShow,
}: {
  recording: Live;
  onShow: () => void;
}) {
  const seconds = useWholeSeconds(recording);
  const doing = recording.error
    ? "Stopped early"
    : recording.paused
      ? "Paused"
      : "Recording";
  const label = `${doing}: ${sourceLabel(recording)}`;
  return (
    <Tooltip content={label}>
      <Button size="sm" aria-label={label} onClick={onShow}>
        {recording.error ? (
          <Icon name="warning" className="text-danger" />
        ) : recording.paused ? (
          <Icon name="pause" className="text-ink-muted" />
        ) : (
          <RecordingDot />
        )}
        {/* Against a minute, so it has no tenths at first. */}
        <span className="mono-value">{timecode(seconds, 60)}</span>
      </Button>
    </Tooltip>
  );
}

/**
 * What is being recorded, wherever in the app the person is. Each goes to its recording, in the workspace it is made
 * in.
 */
export function RecordingIndicators({ onShow }: { onShow: () => void }) {
  const { recordings } = useRecordings();
  const { shown } = useWorkspaces();
  return recordings.map((recording) => (
    <Indicator
      key={recording.id}
      recording={recording}
      onShow={() => {
        onShow();
        wantRecording(recording);
        if (recording.workspace !== shown) {
          void openWorkspace(recording.workspace);
        }
      }}
    />
  ));
}
