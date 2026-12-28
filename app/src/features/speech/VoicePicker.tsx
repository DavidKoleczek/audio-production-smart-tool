import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { GROUP_LABEL } from "@/components/ui/popup";
import { Tooltip } from "@/components/ui/tooltip";
import type { Voice } from "@/connection/api";
import { ElevenLabsLink } from "@/features/chat/ElevenLabsLink";
import { MissingKeyNotice } from "@/features/settings/KeyDialog";
import {
  MY_VOICES_URL,
  voiceShortName,
  withdrawnLabel,
} from "@/features/speech/speech";
import {
  refreshVoices,
  stopVoicePreview,
  toggleVoicePreview,
  useVoicePreview,
  useVoices,
} from "@/features/speech/voices";
import { cn } from "@/lib/utils";

const LABEL_KEYS = ["gender", "age", "accent", "descriptive", "use_case"];

function labelsLine(voice: Voice): string {
  return LABEL_KEYS.flatMap((key) =>
    voice.labels[key] ? [voice.labels[key].replaceAll("_", " ")] : [],
  ).join(", ");
}

function VoiceRow({
  voice,
  selected,
  preview,
  onSelect,
}: {
  voice: Voice;
  selected: boolean;
  preview: ReturnType<typeof useVoicePreview>;
  onSelect: () => void;
}) {
  const isThis = preview.voiceId === voice.id;
  const playing = isThis && preview.playing;
  const loading = isThis && preview.loading;
  const details = voice.description?.trim() || labelsLine(voice);
  return (
    <div
      className={cn(
        "flex items-start gap-2 rounded-sm p-1.5 transition-colors hover:bg-hover",
        selected && "bg-accent-soft",
      )}
    >
      <Tooltip
        content={
          voice.preview_url
            ? playing
              ? "Stop preview"
              : "Play preview"
            : "No preview available"
        }
      >
        <Button
          variant={playing ? "primary" : "secondary"}
          size="sm"
          icon
          disabled={!voice.preview_url}
          aria-label={`${playing ? "Stop" : "Play"} ${voice.name} preview`}
          onClick={(event) => {
            event.stopPropagation();
            void toggleVoicePreview(voice.id);
          }}
          className="mt-0.5 shrink-0"
        >
          {loading ? (
            <LoadingMark size={12} />
          ) : (
            <Icon name={playing ? "pause" : "play"} />
          )}
        </Button>
      </Tooltip>
      <button
        type="button"
        onClick={onSelect}
        className="flex min-w-0 flex-1 cursor-default flex-col gap-0.5 text-left outline-none focus-visible:focus-ring"
      >
        <span className="flex min-w-0 flex-wrap items-center gap-1.5">
          <span className="truncate text-body font-medium text-ink">
            {voice.name}
          </span>
          {voice.price > 1 && (
            <span className="rounded-sm bg-pastel-butter px-1 mono-annotation text-on-pastel">
              {voice.price}x credits
            </span>
          )}
          {voice.withdrawn && (
            <span className="rounded-sm bg-danger-soft px-1 mono-annotation text-danger">
              Leaves {withdrawnLabel(voice.withdrawn)}
            </span>
          )}
        </span>
        {details && (
          <span className="line-clamp-2 text-caption text-ink-muted">
            {details}
          </span>
        )}
      </button>
      {selected && (
        <Icon name="check" className="mt-1 shrink-0 text-accent-ink" />
      )}
    </div>
  );
}

/**
 * Picks one of the user's ElevenLabs voices (made or saved), with free preview playback and a link to My Voices.
 * Refreshes the list from ElevenLabs each time it opens so newly added voices appear immediately.
 */
export function VoicePicker({
  voiceId,
  voiceName,
  allowAuto = false,
  onChange,
  side = "bottom",
  align = "end",
  className,
}: {
  voiceId: string | null;
  voiceName: string | null;
  /** In chat, leaving Voice on Auto lets the agent pick from the user's voices. */
  allowAuto?: boolean;
  onChange: (voice: Voice | null) => void;
  side?: "top" | "bottom" | "left" | "right";
  align?: "start" | "center" | "end";
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const { voices, loading, noKey, error } = useVoices();
  const preview = useVoicePreview();

  const selected = voices?.find((each) => each.id === voiceId) ?? null;
  const label = selected
    ? voiceShortName(selected.name)
    : voiceName
      ? voiceShortName(voiceName)
      : allowAuto
        ? "Auto"
        : "Pick a voice";
  const canPreviewSelected =
    selected !== null
      ? selected.preview_url !== null
      : voiceId !== null && voiceId !== "";
  const isPlayingSelected =
    voiceId !== null && preview.voiceId === voiceId && preview.playing;
  const isLoadingSelected =
    voiceId !== null && preview.voiceId === voiceId && preview.loading;

  const query = search.trim().toLowerCase();
  const filtered = (voices ?? []).filter((voice) => {
    if (!query) {
      return true;
    }
    return (
      voice.name.toLowerCase().includes(query) ||
      (voice.description ?? "").toLowerCase().includes(query) ||
      labelsLine(voice).toLowerCase().includes(query)
    );
  });
  const made = filtered.filter((voice) => voice.made);
  const saved = filtered.filter((voice) => !voice.made);
  const hasBothGroups = made.length > 0 && saved.length > 0;

  return (
    <div className={cn("flex min-w-0 flex-1 items-center gap-1", className)}>
      {voiceId && canPreviewSelected && (
        <Tooltip
          content={isPlayingSelected ? "Stop voice preview" : "Preview voice"}
        >
          <Button
            variant={isPlayingSelected ? "primary" : "secondary"}
            size="md"
            icon
            aria-label={`${isPlayingSelected ? "Stop" : "Play"} preview of ${label}`}
            onClick={() => void toggleVoicePreview(voiceId)}
            className="shrink-0"
          >
            {isLoadingSelected ? (
              <LoadingMark size={12} />
            ) : (
              <Icon name={isPlayingSelected ? "pause" : "play"} />
            )}
          </Button>
        </Tooltip>
      )}
      <Popover
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (next) {
            setSearch("");
            void refreshVoices();
          } else {
            stopVoicePreview();
          }
        }}
      >
        <PopoverTrigger
          render={
            <button
              type="button"
              aria-label={`Voice: ${label}`}
              className={cn(
                "flex h-7 w-full min-w-0 cursor-default items-center gap-1.5 rounded-sm border border-line-control bg-field px-2 text-left text-body outline-none select-none focus-visible:border-ink focus-visible:bg-panel focus-visible:focus-ring data-popup-open:border-ink data-popup-open:bg-panel",
                !selected && !voiceName ? "text-ink-muted" : "text-ink",
              )}
            />
          }
        >
          <span className="min-w-0 flex-1 truncate">{label}</span>
          {selected && selected.price > 1 && (
            <span className="shrink-0 mono-annotation text-accent-ink">
              {selected.price}x
            </span>
          )}
          {selected?.withdrawn && (
            <Icon name="warning" className="shrink-0 text-danger" />
          )}
          <Icon name="chevron" className="shrink-0 text-ink-muted" />
        </PopoverTrigger>
        <PopoverContent
          side={side}
          align={align}
          label="Voices"
          className="flex max-h-[min(440px,var(--available-height))] w-92 max-w-[calc(100vw-16px)] flex-col gap-1.5 p-2"
        >
          <div className="flex items-center gap-1.5">
            <div className="relative flex-1">
              <Icon
                name="search"
                className="pointer-events-none absolute top-1/2 left-2 -translate-y-1/2 text-ink-muted"
              />
              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search voices"
                aria-label="Search voices"
                className="pl-7"
              />
            </div>
            {loading && <LoadingMark />}
          </div>
          {preview.error && (
            <Notice onDismiss={stopVoicePreview}>{preview.error}</Notice>
          )}
          {noKey && <MissingKeyNotice />}
          {error && <Notice>{error}</Notice>}
          <div className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto">
            {allowAuto && !query && (
              <button
                type="button"
                onClick={() => {
                  onChange(null);
                  setOpen(false);
                }}
                className={cn(
                  "flex h-8 shrink-0 cursor-default items-center gap-2 rounded-sm px-2 text-left text-body outline-none hover:bg-hover focus-visible:bg-hover",
                  voiceId === null && "bg-accent-soft",
                )}
              >
                <span className="min-w-0 flex-1 font-medium text-ink">
                  Auto
                </span>
                <span className="text-caption text-ink-muted">Agent picks</span>
                {voiceId === null && (
                  <Icon name="check" className="text-accent-ink" />
                )}
              </button>
            )}
            {made.length > 0 && (
              <>
                {hasBothGroups && <p className={GROUP_LABEL}>Your voices</p>}
                {made.map((voice) => (
                  <VoiceRow
                    key={voice.id}
                    voice={voice}
                    selected={voice.id === voiceId}
                    preview={preview}
                    onSelect={() => {
                      onChange(voice);
                      setOpen(false);
                    }}
                  />
                ))}
              </>
            )}
            {saved.length > 0 && (
              <>
                {hasBothGroups && <p className={GROUP_LABEL}>Saved</p>}
                {saved.map((voice) => (
                  <VoiceRow
                    key={voice.id}
                    voice={voice}
                    selected={voice.id === voiceId}
                    preview={preview}
                    onSelect={() => {
                      onChange(voice);
                      setOpen(false);
                    }}
                  />
                ))}
              </>
            )}
            {!loading && !noKey && !error && filtered.length === 0 && (
              <p className="px-2 py-4 text-center text-caption text-ink-muted">
                {voices && voices.length > 0
                  ? "No voices match."
                  : "No voices yet. Create or save one in ElevenLabs."}
              </p>
            )}
          </div>
          <div className="flex items-center justify-between gap-2 border-t border-line pt-1.5">
            <ElevenLabsLink url={MY_VOICES_URL} label="My Voices" size="sm" />
            {error && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => void refreshVoices()}
              >
                Retry
              </Button>
            )}
          </div>
        </PopoverContent>
      </Popover>
    </div>
  );
}
