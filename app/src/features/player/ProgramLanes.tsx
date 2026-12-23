import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import { Tooltip } from "@/components/ui/tooltip";
import type { AudioSummary } from "@/connection/api";
import { describe } from "@/connection/errors";
import {
  seekPlayback,
  togglePlayback,
  type Playback,
} from "@/features/player/playback";
import {
  saveProgram,
  togglePrograms,
  useProgramsOpen,
} from "@/features/player/programs";
import { Waveform } from "@/features/player/Waveform";
import { useWaveform } from "@/features/player/waveforms";
import { baseName } from "@/lib/paths";
import { cn } from "@/lib/utils";

// How long a program shows that it was saved.
const SAVED_MS = 2500;

/** What one program played, on the recording's own time line: play it in place of the whole, or save it as a file. */
function Program({
  file,
  program,
  playback,
  onHover,
  onSaved,
}: {
  file: AudioSummary;
  program: string;
  /** Of the recording. */
  playback: Playback;
  onHover: (position: number | null) => void;
  onSaved: (name: string) => void;
}) {
  const { name, modified } = file;
  const { view, error } = useWaveform(name, modified, program);
  const [saving, setSaving] = useState<"saving" | "saved" | null>(null);
  const [unsaved, setUnsaved] = useState<string | null>(null);
  const heard = playback.track === program;
  const playing = heard && playback.playing;
  const loading = heard && playback.loading;
  const label = `${program} in ${baseName(name)}`;
  const problem = unsaved && `Couldn't save ${program}. ${unsaved}`;

  useEffect(() => {
    if (saving === "saved") {
      const timer = setTimeout(() => setSaving(null), SAVED_MS);
      return () => clearTimeout(timer);
    }
  }, [saving]);

  const save = async () => {
    setSaving("saving");
    setUnsaved(null);
    try {
      onSaved(await saveProgram(name, program));
      setSaving("saved");
    } catch (cause) {
      setUnsaved(describe(cause));
      setSaving(null);
    }
  };

  return (
    <li className="flex flex-col border-t border-line @lg:flex-row">
      <div className="flex shrink-0 items-center gap-2 px-2.5 py-1.5 @lg:w-72 @lg:border-r @lg:border-line">
        <Tooltip content={playing ? "Pause" : `Hear only ${program}`}>
          <Button
            variant={playing ? "primary" : "secondary"}
            icon
            aria-label={`${playing ? "Pause" : "Play"} ${label}`}
            aria-busy={loading}
            onClick={() => togglePlayback(name, modified, program)}
          >
            {loading ? (
              <LoadingMark />
            ) : (
              <Icon name={playing ? "pause" : "play"} />
            )}
          </Button>
        </Tooltip>
        <span
          title={program}
          className={cn(
            "min-w-0 flex-1 truncate font-medium",
            heard && "text-accent-ink",
          )}
        >
          {program}
        </span>
        <Tooltip content="Save as an audio file of its own">
          <Button
            size="sm"
            aria-label={`Save ${label} as a file`}
            aria-busy={saving === "saving"}
            disabled={saving === "saving"}
            onClick={() => void save()}
            className="text-ink-muted hover:text-ink"
          >
            {saving === "saving" ? (
              <LoadingMark />
            ) : (
              <Icon name={saving === "saved" ? "check" : "save"} />
            )}
            {saving === "saved" ? "Saved" : "Save"}
          </Button>
        </Tooltip>
      </div>
      <div className="flex min-w-0 flex-1 flex-col bg-field">
        {(error ?? problem) ? (
          <div className="p-2">
            <Notice onDismiss={problem ? () => setUnsaved(null) : undefined}>
              {problem ?? error}
            </Notice>
          </div>
        ) : (
          <div className="relative h-12 w-full">
            {view ? (
              <Waveform
                peaks={view.peaks}
                duration={view.duration_seconds}
                position={playback.position}
                playing={playback.playing}
                heard={heard}
                label={label}
                onSeek={(position) =>
                  seekPlayback(name, modified, position, program)
                }
                onHover={onHover}
              />
            ) : (
              <div className="flex size-full items-center px-3">
                <span className="h-0.5 w-full bg-line" />
              </div>
            )}
          </div>
        )}
      </div>
    </li>
  );
}

/**
 * The programs that played in a recording of the computer's audio, along the bottom of its row. It opens to a lane for
 * each, on the same time line as the recording above them.
 */
export function ProgramLanes({
  file,
  playback,
  onHover,
  onSaved,
}: {
  file: AudioSummary;
  playback: Playback;
  onHover: (position: number | null) => void;
  /** A program was saved as the file it names. */
  onSaved: (name: string) => void;
}) {
  const { name, tracks } = file;
  const open = useProgramsOpen(name);
  return (
    <>
      <button
        type="button"
        aria-expanded={open}
        aria-label={`Programs in ${baseName(name)}`}
        onClick={() => togglePrograms(name)}
        className="flex h-7 w-full shrink-0 items-center gap-1.5 border-t border-line px-2.5 text-left text-label -outline-offset-2 hover:bg-hover"
      >
        <Icon
          name="chevron"
          className={cn(
            "text-ink-muted transition-transform",
            !open && "-rotate-90",
          )}
        />
        <span className="shrink-0">
          {tracks.length} {tracks.length === 1 ? "program" : "programs"}
        </span>
        {!open && (
          <span className="min-w-0 truncate font-normal text-ink-muted">
            {tracks.join(", ")}
          </span>
        )}
      </button>
      {open && (
        <ul aria-label={`Programs in ${baseName(name)}`}>
          {tracks.map((program) => (
            <Program
              key={program}
              file={file}
              program={program}
              playback={playback}
              onHover={onHover}
              onSaved={onSaved}
            />
          ))}
        </ul>
      )}
    </>
  );
}
