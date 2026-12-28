import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import type { AudioCall, AudioTake } from "@/connection/api";
import { callFacts, callName } from "@/features/chat/calls";
import { ElevenLabsLink } from "@/features/chat/ElevenLabsLink";
import { useListedAudio } from "@/features/files/listing";
import { togglePlayback, usePlayback } from "@/features/player/playback";
import { secondsLabel } from "@/lib/format";
import { baseName, folderOf } from "@/lib/paths";
import { between, useElapsed } from "@/lib/time";
import { cn } from "@/lib/utils";

function Elapsed({ since }: { since: string }) {
  return <>{useElapsed(since)}</>;
}

/** How long ElevenLabs has been at a call, or was; none for one not seen to finish. */
function CallTime({ call }: { call: AudioCall }) {
  const going =
    call.status === "running" ||
    call.takes.some((take) => take.status === "running");
  if (going) {
    return (
      <span className="text-accent-ink">
        {call.takes.length > 0 ? <Elapsed since={call.time} /> : "starting"}
      </span>
    );
  }
  return (
    call.finished && (
      <span title="How long generation took">
        {between(call.time, call.finished)}
      </span>
    )
  );
}

/** A line of a call's card: what plays the sound, its name and length, how it stands, and how long the call took. */
function TakeRow({
  control,
  name,
  audio,
  seconds = null,
  time,
  children,
}: {
  control: ReactNode;
  name: string;
  /** The audio file it is, which the thread is scrolled to by. */
  audio?: string;
  /** How long the sound is. */
  seconds?: number | null;
  /** How long the call took, on the first line of its card. */
  time: ReactNode;
  children?: ReactNode;
}) {
  const folder = folderOf(name);
  return (
    <li
      data-audio={audio}
      className="flex h-6 min-w-0 items-center gap-2 rounded-sm"
    >
      {control}
      <span className="flex min-w-0 flex-1 gap-1.5 mono-value">
        <span className="truncate">
          {folder && <span className="text-ink-muted">{folder}/</span>}
          {baseName(name)}
        </span>
        {seconds !== null && (
          <span className="shrink-0 text-ink-muted">
            ({secondsLabel(seconds)})
          </span>
        )}
      </span>
      <span className="flex shrink-0 items-center gap-1.5 mono-annotation text-ink-muted">
        {children}
        {time}
      </span>
    </li>
  );
}

/** A file saved from a take, which plays from here. */
function SavedTake({
  name,
  take,
  time,
}: {
  name: string;
  take: AudioTake;
  time: ReactNode;
}) {
  const file = useListedAudio()?.audio.find((each) => each.name === name);
  const { playing, loading } = usePlayback(name);
  return (
    <TakeRow
      name={name}
      audio={name}
      seconds={take.duration_seconds}
      time={time}
      control={
        <Button
          variant="secondary"
          size="sm"
          icon
          aria-label={`${playing ? "Pause" : "Play"} ${name}`}
          disabled={!file}
          onClick={() => file && togglePlayback(name, file.modified)}
          className="pointer-events-auto"
        >
          {loading ? (
            <LoadingMark />
          ) : (
            <Icon name={playing ? "pause" : "play"} />
          )}
        </Button>
      }
    />
  );
}

/** A take with no file, whose row is as tall as a saved one's, so nothing moves when its file lands. */
function UnsavedTake({
  status,
  name,
  time,
}: {
  status: AudioCall["status"];
  name: string;
  time: ReactNode;
}) {
  const failed = status === "failed";
  return (
    <TakeRow
      name={name}
      time={time}
      control={
        <span className="grid size-6 shrink-0 place-items-center">
          {status === "running" ? (
            <LoadingMark size={12} />
          ) : (
            <Icon
              name={failed ? "warning" : "waveform"}
              className={failed ? "text-danger" : "text-ink-muted"}
            />
          )}
        </span>
      }
    >
      {failed ? (
        <span className="text-danger">failed</span>
      ) : status === "completed" ? (
        "not saved"
      ) : (
        status === "unknown" && (
          <span title="The agent's run ended before it asked how the take came out.">
            not checked
          </span>
        )
      )}
    </TakeRow>
  );
}

/**
 * One run of one node in ElevenLabs, where the agent made it in the conversation: each take, which plays once it is
 * saved, then the prompt and the parameters it ran with. The whole card opens the call in full.
 */
export function AudioCallCard({
  call,
  onOpen,
}: {
  call: AudioCall;
  /** Left out for a call that is not kept yet, so there is nothing to open. */
  onOpen?: () => void;
}) {
  const name = callName(call);
  const time = <CallTime call={call} />;
  // Each by its place among all the call made. One the person deleted is left out.
  const takes = call.takes
    .map((take, index) => ({ take, index }))
    .filter(({ take }) => !take.deleted);
  return (
    <div
      className={cn(
        "relative rounded-md border border-line bg-panel transition-colors",
        onOpen && "hover:border-line-control",
      )}
    >
      {/* Under the card's content, so the whole card opens the call. */}
      {onOpen && (
        <button
          type="button"
          aria-label={`Open the ${call.kind === "speech" ? "speech" : call.audio_provider === "chatgpt" ? "ChatGPT" : "ElevenLabs"} call for ${name}`}
          onClick={onOpen}
          className="absolute inset-0 rounded-md -outline-offset-2 focus-visible:focus-ring"
        />
      )}
      <div className="pointer-events-none relative flex flex-col gap-2 p-2.5">
        <ol className="flex flex-col gap-1">
          {takes.map(({ take, index }, row) =>
            take.files.length > 0 ? (
              take.files.map((file, at) => (
                <SavedTake
                  key={file}
                  name={file}
                  take={take}
                  time={row === 0 && at === 0 && time}
                />
              ))
            ) : (
              <UnsavedTake
                key={take.generation_id}
                time={row === 0 && time}
                status={take.status}
                name={
                  call.takes.length > 1 ? `${name}, take ${index + 1}` : name
                }
              />
            ),
          )}
          {call.takes.length === 0 && (
            <UnsavedTake status={call.status} name={name} time={time} />
          )}
        </ol>
        {call.prompt && (
          <p className="line-clamp-3 wrap-break-word whitespace-pre-wrap">
            {call.prompt}
          </p>
        )}
        {call.error && (
          <p className="wrap-break-word text-danger">{call.error}</p>
        )}
      </div>
      {/* As tall before there is a link as with one, so nothing moves when the sound has its node. */}
      <div className="pointer-events-none relative flex min-h-8 items-center gap-2 border-t border-line py-1 pr-1 pl-2.5">
        <div className="flex min-w-0 flex-1 flex-wrap gap-x-2.5 gap-y-0.5 mono-annotation text-ink-muted">
          {callFacts(call).map((fact) => (
            <span key={fact}>{fact}</span>
          ))}
        </div>
        {call.node_url && (
          <ElevenLabsLink
            url={call.node_url}
            size="sm"
            className="pointer-events-auto"
          />
        )}
      </div>
    </div>
  );
}
