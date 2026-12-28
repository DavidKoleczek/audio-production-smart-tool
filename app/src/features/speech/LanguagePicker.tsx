import { useState } from "react";

import { Input } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { LANGUAGE_ENTRIES, languageLabel } from "@/features/speech/languages";
import { cn } from "@/lib/utils";

/** Searchable language selector for Eleven v4 speech, with Auto detection at the top. */
export function LanguagePicker({
  value,
  onChange,
  side = "bottom",
  align = "end",
  className,
}: {
  value: string | null;
  onChange: (code: string | null) => void;
  side?: "top" | "bottom" | "left" | "right";
  align?: "start" | "center" | "end";
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const label = languageLabel(value);
  const query = search.trim().toLowerCase();
  const matches = query
    ? LANGUAGE_ENTRIES.filter(
        ({ code, name }) =>
          name.toLowerCase().includes(query) ||
          code.toLowerCase().includes(query),
      )
    : LANGUAGE_ENTRIES;

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setSearch("");
        }
      }}
    >
      <PopoverTrigger
        render={
          <button
            type="button"
            aria-label={`Language: ${label}`}
            className={cn(
              "flex h-7 w-full min-w-0 cursor-default items-center gap-2 rounded-sm border border-line-control bg-field px-2 text-left text-body outline-none select-none focus-visible:border-ink focus-visible:bg-panel focus-visible:focus-ring data-popup-open:border-ink data-popup-open:bg-panel",
              value === null ? "text-ink-muted" : "text-ink",
              className,
            )}
          />
        }
      >
        <span className="min-w-0 flex-1 truncate">{label}</span>
        <Icon name="chevron" className="shrink-0 text-ink-muted" />
      </PopoverTrigger>
      <PopoverContent
        side={side}
        align={align}
        label="Language"
        className="flex max-h-[min(320px,var(--available-height))] w-64 flex-col gap-1.5 p-2"
      >
        <div className="relative">
          <Icon
            name="search"
            className="pointer-events-none absolute top-1/2 left-2 -translate-y-1/2 text-ink-muted"
          />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search languages"
            aria-label="Search languages"
            className="pl-7"
          />
        </div>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          {!query && (
            <button
              type="button"
              onClick={() => {
                onChange(null);
                setOpen(false);
              }}
              className={cn(
                "flex h-7 shrink-0 cursor-default items-center gap-2 rounded-sm px-2 text-left text-body outline-none hover:bg-hover focus-visible:bg-hover",
                value === null && "bg-accent-soft",
              )}
            >
              <span className="flex-1 text-ink">Auto</span>
              {value === null && (
                <Icon name="check" className="text-accent-ink" />
              )}
            </button>
          )}
          {matches.map(({ code, name }) => {
            const active = value?.toLowerCase() === code;
            return (
              <button
                key={code}
                type="button"
                onClick={() => {
                  onChange(code);
                  setOpen(false);
                }}
                className={cn(
                  "flex h-7 shrink-0 cursor-default items-center gap-2 rounded-sm px-2 text-left text-body outline-none hover:bg-hover focus-visible:bg-hover",
                  active && "bg-accent-soft",
                )}
              >
                <span className="min-w-0 flex-1 truncate text-ink">{name}</span>
                <span className="mono-annotation text-ink-muted">{code}</span>
                {active && <Icon name="check" className="text-accent-ink" />}
              </button>
            );
          })}
          {matches.length === 0 && (
            <p className="px-2 py-3 text-center text-caption text-ink-muted">
              No matching language.
            </p>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}
