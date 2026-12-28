import { Popover as PopoverPrimitive } from "@base-ui/react/popover";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
  type RefObject,
} from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Icon } from "@/components/ui/icon";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { POPUP } from "@/components/ui/popup";
import { Section } from "@/components/ui/section";
import { Tooltip } from "@/components/ui/tooltip";
import { useDialogSize, useSettings } from "@/features/settings/settings";
import {
  estimatedSpeechCredits,
  MAX_SPEECH_CHARACTERS,
} from "@/features/speech/speech";
import { TagGroups } from "@/features/speech/TagGroups";
import { TagPalette } from "@/features/speech/TagPalette";
import {
  activeTagTrigger,
  allTags,
  applyTagTrigger,
  cleanTag,
  effectiveTagGroups,
  filterTagGroups,
  insertTagAt,
  saveCustomTag,
  splitTranscriptSegments,
  tagsInText,
  type TagTrigger,
} from "@/features/speech/tags";
import { countLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

// Empty element boundary keeps Floating UI anchored against the full viewport rather than the textarea scroll box.
const VIEWPORT_ONLY: Element[] = [];

function HighlightedSegments({ text }: { text: string }) {
  const segments = splitTranscriptSegments(text);
  return (
    <>
      {segments.map((segment, index) =>
        segment.isTag ? (
          <mark
            key={index}
            className="rounded-sm bg-accent-soft text-accent-ink shadow-[0_0_0_1px_var(--line)]"
          >
            {segment.text}
          </mark>
        ) : (
          <span key={index}>{segment.text}</span>
        ),
      )}
    </>
  );
}

/**
 * Highlighted script surface: a shared-grid mirror layer behind a native textarea so `[delivery tags]` glow as inline
 * badges while keeping native selection, undo/redo, IME, and zero scroll desync. Typing `[` opens a caret-aligned
 * floating tag picker directly at the `[` character.
 */
function ScriptSurface({
  id,
  fieldRef,
  ariaLabel,
  value,
  onChange,
  onFocus,
  placeholder,
  spacious = false,
  minHeightClass,
  maxHeightClass,
  className,
}: {
  id?: string;
  fieldRef: RefObject<HTMLTextAreaElement | null>;
  ariaLabel: string;
  value: string;
  onChange: (value: string) => void;
  onFocus?: () => void;
  placeholder: string;
  spacious?: boolean;
  minHeightClass: string;
  maxHeightClass?: string;
  className?: string;
}) {
  const { settings } = useSettings();
  const [trigger, setTrigger] = useState<TagTrigger | null>(null);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [anchorEl, setAnchorEl] = useState<HTMLSpanElement | null>(null);
  const popupRef = useRef<HTMLDivElement>(null);
  const activeChipRef = useRef<HTMLButtonElement | null>(null);
  const menuOpenRef = useRef(false);
  const pointerInPopupRef = useRef(false);

  const groups = effectiveTagGroups(settings.speech_tag_groups);
  const matchedGroups = trigger ? filterTagGroups(groups, trigger.query) : [];
  const flatTags = matchedGroups.flatMap((group) => group.tags);
  const typed = trigger ? cleanTag(trigger.query) : "";
  const existingCatalog = allTags(settings.speech_tag_groups);
  const offerSave =
    typed !== "" &&
    !existingCatalog.some((tag) => tag.toLowerCase() === typed.toLowerCase());
  const totalItems = flatTags.length + (offerSave ? 1 : 0);
  const activeIndex =
    totalItems > 0 ? Math.min(selectedIndex, totalItems - 1) : 0;
  const activeTag =
    totalItems > 0 && activeIndex < flatTags.length
      ? flatTags[activeIndex]
      : null;

  const hasValidAnchor =
    trigger !== null && trigger.start >= 0 && trigger.start < value.length;
  const popupOpen = hasValidAnchor && anchorEl !== null && totalItems > 0;

  useEffect(() => {
    if (popupOpen) {
      activeChipRef.current?.scrollIntoView({ block: "nearest" });
    }
  }, [activeIndex, popupOpen]);

  const syncTrigger = (nextText: string, cursor: number | null) => {
    if (cursor === null) {
      setTrigger(null);
      return;
    }
    const next = activeTagTrigger(nextText, cursor);
    setTrigger(next);
    setSelectedIndex(0);
  };

  const pickTag = (tag: string, saveAndInsert: boolean) => {
    if (!trigger) {
      return;
    }
    if (saveAndInsert) {
      saveCustomTag(tag);
    }
    const { text, cursor } = applyTagTrigger(value, trigger, tag);
    onChange(text);
    setTrigger(null);
    requestAnimationFrame(() => {
      const el = fieldRef.current;
      if (el) {
        el.focus();
        el.setSelectionRange(cursor, cursor);
      }
    });
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!popupOpen) {
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setSelectedIndex((current) => (current + 1) % totalItems);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setSelectedIndex((current) => (current - 1 + totalItems) % totalItems);
    } else if (event.key === "Enter" || event.key === "Tab") {
      event.preventDefault();
      event.stopPropagation();
      if (activeIndex < flatTags.length) {
        pickTag(flatTags[activeIndex], false);
      } else if (offerSave) {
        pickTag(typed, true);
      }
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setTrigger(null);
    }
  };

  // Identical typography and padding on mirror and textarea keep caret and tag highlights pixel-aligned.
  const sharedTextClass = cn(
    "col-start-1 row-start-1 w-full min-w-0 font-sans whitespace-pre-wrap wrap-break-word",
    spacious ? "px-5 py-4 text-[15px]/6.5" : "px-2.5 py-2 text-body",
    minHeightClass,
  );

  return (
    <div className={cn("relative flex min-h-0 flex-1 flex-col", className)}>
      <div
        onClick={(event) => {
          if (event.target === event.currentTarget) {
            fieldRef.current?.focus();
          }
        }}
        className={cn(
          "min-h-0 flex-1 overflow-y-auto",
          maxHeightClass,
          spacious && "cursor-text",
        )}
      >
        <div className="grid min-h-full">
          <div
            aria-hidden
            className={cn(
              sharedTextClass,
              "pointer-events-none text-ink select-none",
            )}
          >
            {value.length === 0 ? (
              <span className="text-ink-muted">{placeholder}</span>
            ) : (
              <>
                {hasValidAnchor && trigger ? (
                  <>
                    <HighlightedSegments text={value.slice(0, trigger.start)} />
                    <span key={trigger.start} ref={setAnchorEl}>
                      {value[trigger.start]}
                    </span>
                    <HighlightedSegments
                      text={value.slice(trigger.start + 1)}
                    />
                  </>
                ) : (
                  <HighlightedSegments text={value} />
                )}
                {value.endsWith("\n") && "\u200b"}
              </>
            )}
          </div>
          <textarea
            id={id}
            ref={fieldRef}
            aria-label={ariaLabel}
            value={value}
            spellCheck
            onChange={(event) => {
              onChange(event.target.value);
              syncTrigger(event.target.value, event.target.selectionStart);
            }}
            onClick={(event) =>
              syncTrigger(value, event.currentTarget.selectionStart)
            }
            onKeyUp={(event) => {
              if (
                event.key !== "ArrowDown" &&
                event.key !== "ArrowUp" &&
                event.key !== "Escape" &&
                event.key !== "Enter" &&
                event.key !== "Tab"
              ) {
                syncTrigger(value, event.currentTarget.selectionStart);
              }
            }}
            onKeyDown={onKeyDown}
            onFocus={onFocus}
            onBlur={(event) => {
              const next = event.relatedTarget as Node | null;
              if (
                menuOpenRef.current ||
                pointerInPopupRef.current ||
                (next && popupRef.current?.contains(next))
              ) {
                return;
              }
              setTimeout(() => {
                if (
                  !menuOpenRef.current &&
                  !pointerInPopupRef.current &&
                  document.activeElement !== fieldRef.current
                ) {
                  setTrigger(null);
                }
              }, 120);
            }}
            className={cn(
              sharedTextClass,
              "resize-none overflow-hidden bg-transparent text-transparent caret-ink outline-none selection:bg-accent/40 selection:text-transparent",
            )}
          />
        </div>
      </div>

      <PopoverPrimitive.Root
        open={popupOpen}
        modal={false}
        onOpenChange={(nextOpen) => {
          if (!nextOpen && !menuOpenRef.current) {
            setTrigger(null);
          }
        }}
      >
        <PopoverPrimitive.Portal>
          <PopoverPrimitive.Positioner
            anchor={anchorEl}
            positionMethod="fixed"
            side="bottom"
            align="start"
            sideOffset={4}
            collisionPadding={8}
            collisionBoundary={VIEWPORT_ONLY}
            collisionAvoidance={{
              side: "flip",
              align: "shift",
              fallbackAxisSide: "none",
            }}
            className="z-50 outline-none"
          >
            <PopoverPrimitive.Popup
              ref={popupRef}
              initialFocus={false}
              finalFocus={false}
              role="listbox"
              aria-label="Delivery tag suggestions"
              onPointerDownCapture={() => {
                pointerInPopupRef.current = true;
                setTimeout(() => {
                  pointerInPopupRef.current = false;
                }, 200);
              }}
              onMouseDown={(event) => {
                if (event.button === 0) {
                  event.preventDefault();
                }
              }}
              className={cn(
                POPUP,
                "flex max-h-[min(18rem,var(--available-height))] w-72 max-w-[calc(100vw-16px)] flex-col overflow-hidden border border-line p-0",
              )}
            >
              <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto p-2.5">
                {matchedGroups.length > 0 && (
                  <TagGroups
                    groups={matchedGroups}
                    onPick={(tag) => pickTag(tag, false)}
                    activeTag={activeTag}
                    activeChipRef={activeChipRef}
                    draggable={(trigger?.query.trim() ?? "") === ""}
                    preserveFocus
                    onMenuOpenChange={(open) => {
                      menuOpenRef.current = open;
                      if (!open) {
                        requestAnimationFrame(() => fieldRef.current?.focus());
                      }
                    }}
                  />
                )}
                {offerSave && (
                  <button
                    ref={
                      activeIndex === flatTags.length
                        ? activeChipRef
                        : undefined
                    }
                    type="button"
                    role="option"
                    aria-selected={activeIndex === flatTags.length}
                    onMouseDown={(event) => {
                      if (event.button === 0) {
                        event.preventDefault();
                      }
                    }}
                    onClick={() => pickTag(typed, true)}
                    className={cn(
                      "flex h-7 shrink-0 cursor-default items-center gap-1.5 rounded-sm border px-2 text-left text-caption outline-none",
                      activeIndex === flatTags.length
                        ? "border-accent-ink/45 bg-accent-soft text-accent-ink"
                        : "border-dashed border-line-control bg-field text-ink hover:border-ink hover:bg-hover",
                    )}
                  >
                    <Icon name="add" />
                    <span className="font-mono">[{typed}]</span>
                    <span className="ml-auto text-ink-muted">
                      Save &amp; insert
                    </span>
                  </button>
                )}
              </div>
            </PopoverPrimitive.Popup>
          </PopoverPrimitive.Positioner>
        </PopoverPrimitive.Portal>
      </PopoverPrimitive.Root>
    </div>
  );
}

function TranscriptActions({
  value,
  tagsOpen,
  onTagsOpenChange,
  onInsertTag,
  onExpand,
  popoverSide = "bottom",
  disabled = false,
}: {
  value: string;
  tagsOpen: boolean;
  onTagsOpenChange: (open: boolean) => void;
  onInsertTag: (tag: string) => void;
  onExpand: () => void;
  popoverSide?: "top" | "bottom";
  disabled?: boolean;
}) {
  return (
    <div className="flex shrink-0 items-center gap-0.5">
      <Popover
        key={disabled ? "disabled" : "enabled"}
        open={!disabled && tagsOpen}
        onOpenChange={(next) => {
          if (!disabled) {
            onTagsOpenChange(next);
          }
        }}
      >
        <Tooltip content="Delivery tags" side="top">
          <PopoverTrigger
            render={
              <Button size="sm" aria-label="Delivery tags" disabled={disabled}>
                <Icon name="brackets" />
                Tags
              </Button>
            }
          />
        </Tooltip>
        <PopoverContent
          side={popoverSide}
          align="end"
          label="Delivery tags"
          className="flex max-h-[min(380px,var(--available-height))] w-76 max-w-[calc(100vw-16px)] flex-col p-2.5"
        >
          <TagPalette
            text={value}
            onInsert={(tag) => {
              onInsertTag(tag);
              onTagsOpenChange(false);
            }}
          />
        </PopoverContent>
      </Popover>
      <Tooltip content="Expand transcript canvas" side="top">
        <Button
          size="sm"
          icon
          aria-label="Expand transcript editor"
          disabled={disabled}
          onClick={onExpand}
        >
          <Icon name="expand" />
        </Button>
      </Tooltip>
    </div>
  );
}

/**
 * Speech transcript editor with inline `[delivery]` highlighting, caret-aligned `[` autocomplete, customizable
 * delivery tags, and a resizable studio dialog. Supports three layouts without nested boxes:
 * - `field`: standalone field with label + right-aligned Tags/Expand above and character/credit annotation below.
 * - `section`: collapsible pane section (for New chat) with right-aligned Tags/Expand in the section header.
 * - `composer`: seamless borderless dropdown inside the chat composer with right-aligned Tags/Expand.
 */
export function TranscriptEditor({
  id,
  label = "Transcript",
  subtitle,
  value,
  onChange,
  onFocus,
  placeholder = "Write what the voice says. Type [ for delivery tags like [whispers] or [sighs].",
  takes = 1,
  voicePrice = 1,
  showCredits = true,
  compact = false,
  variant = "field",
  open = true,
  onOpenChange,
  resized = false,
  disabled = false,
  className,
}: {
  id?: string;
  label?: string;
  /** Shown in the expanded canvas header, such as the voice or sound name. */
  subtitle?: string;
  value: string;
  onChange: (value: string) => void;
  onFocus?: () => void;
  placeholder?: string;
  takes?: number;
  voicePrice?: number;
  showCredits?: boolean;
  compact?: boolean;
  variant?: "field" | "section" | "composer";
  /** Controlled disclosure state for `section` and `composer` variants. */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  /** When inside a manually resized chat composer, flexes vertically to share space. */
  resized?: boolean;
  disabled?: boolean;
  className?: string;
}) {
  const generatedId = useId();
  const fieldId = id ?? generatedId;
  const inlineRef = useRef<HTMLTextAreaElement>(null);
  const expandedRef = useRef<HTMLTextAreaElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [tagsOpen, setTagsOpen] = useState(false);
  const resizing = useDialogSize("transcript");

  const insertInto = (
    target: RefObject<HTMLTextAreaElement | null>,
    tag: string,
    ensureOpen = false,
  ) => {
    if (ensureOpen && !open) {
      onOpenChange?.(true);
    }
    const el = target.current;
    const start = el?.selectionStart ?? value.length;
    const end = el?.selectionEnd ?? value.length;
    const { text, cursor } = insertTagAt(value, start, end, tag);
    onChange(text);
    requestAnimationFrame(() => {
      const nextEl = target.current;
      if (nextEl) {
        nextEl.focus();
        nextEl.setSelectionRange(cursor, cursor);
      }
    });
  };

  const chars = value.trim().length;
  const tooLong = value.length > MAX_SPEECH_CHARACTERS;
  const credits = estimatedSpeechCredits(value, takes, voicePrice);
  const tagCount = tagsInText(value).length;
  const shownOpen = !disabled && open;
  const shownExpanded = !disabled && expanded;

  const actions = (
    <TranscriptActions
      value={value}
      tagsOpen={tagsOpen}
      onTagsOpenChange={setTagsOpen}
      onInsertTag={(tag) => insertInto(inlineRef, tag, true)}
      onExpand={() => setExpanded(true)}
      popoverSide={variant === "composer" ? "top" : "bottom"}
      disabled={disabled}
    />
  );

  const statsFooter = (
    <div className="flex items-center justify-between gap-2 mono-annotation">
      <span className={tooLong ? "text-danger" : "text-ink-muted"}>
        {countLabel(chars)} {chars === 1 ? "character" : "characters"}
        {tooLong && ` / ${countLabel(MAX_SPEECH_CHARACTERS)}`}
      </span>
      {showCredits && chars > 0 && (
        <span className="text-ink-muted">
          about {countLabel(credits)} {credits === 1 ? "credit" : "credits"}
        </span>
      )}
    </div>
  );

  const fieldBox = (
    <div
      className={cn(
        "flex flex-col rounded-md border bg-field transition-colors focus-within:border-ink focus-within:bg-panel",
        tooLong ? "border-danger" : "border-line-control",
      )}
    >
      <ScriptSurface
        id={fieldId}
        fieldRef={inlineRef}
        ariaLabel={label}
        value={value}
        onChange={onChange}
        onFocus={onFocus}
        placeholder={placeholder}
        minHeightClass={compact ? "min-h-16" : "min-h-24"}
        maxHeightClass={compact ? "max-h-40" : "max-h-64"}
      />
    </div>
  );

  let body: ReactNode;
  if (variant === "composer") {
    body = (
      <div
        className={cn(
          "flex flex-col border-b border-line",
          shownOpen && resized ? "min-h-0 flex-1" : "shrink-0",
          className,
        )}
      >
        <div className="flex h-7 shrink-0 items-center gap-1 pr-1.5 pl-2">
          <button
            type="button"
            disabled={disabled}
            aria-expanded={shownOpen}
            onClick={() => onOpenChange?.(!open)}
            className={cn(
              "-ml-1 flex h-full min-w-0 flex-1 cursor-default items-center gap-1 rounded-sm px-1 text-left text-label focus-visible:focus-ring focus-visible:outline-none disabled:pointer-events-none",
              disabled ? "text-ink-faint" : "text-ink hover:text-ink",
            )}
          >
            <Icon
              name="chevron"
              className={cn(
                "transition-transform",
                disabled ? "text-ink-faint" : "text-ink-muted",
                !shownOpen && "-rotate-90",
              )}
            />
            <span className="shrink-0">{label}</span>
            {chars > 0 && (
              <span
                className={cn(
                  "truncate pl-1 mono-annotation",
                  disabled
                    ? "text-ink-faint"
                    : tooLong
                      ? "text-danger"
                      : "text-ink-muted",
                )}
              >
                {countLabel(chars)}
                {showCredits && `, ~${countLabel(credits)} cr`}
              </span>
            )}
          </button>
          {actions}
        </div>
        {shownOpen && (
          <ScriptSurface
            id={fieldId}
            fieldRef={inlineRef}
            ariaLabel={label}
            value={value}
            onChange={onChange}
            onFocus={onFocus}
            placeholder={placeholder}
            minHeightClass="min-h-14"
            maxHeightClass={resized ? undefined : "max-h-40"}
            className={cn("border-t border-line/60", resized && "min-h-0")}
          />
        )}
      </div>
    );
  } else if (variant === "section") {
    body = (
      <Section
        title={label}
        open={open}
        onOpenChange={(next) => onOpenChange?.(next)}
        aside={actions}
        className={className}
      >
        <div className="flex flex-col gap-1">
          {fieldBox}
          {statsFooter}
        </div>
      </Section>
    );
  } else {
    body = (
      <div className={cn("flex flex-col gap-1", className)}>
        <div className="flex items-center justify-between gap-2">
          <label htmlFor={fieldId} className="text-label text-ink">
            {label}
          </label>
          {actions}
        </div>
        {fieldBox}
        {statsFooter}
      </div>
    );
  }

  return (
    <>
      {body}

      <Dialog
        open={shownExpanded}
        onOpenChange={(next) => {
          if (!disabled) {
            setExpanded(next);
          }
        }}
      >
        <DialogContent
          title={label}
          subtitle={subtitle}
          resizing={resizing}
          initialFocus={expandedRef}
          className="h-[min(680px,calc(100dvh-48px))] sm:max-w-240"
        >
          <div className="@container flex min-h-0 flex-1 flex-col overflow-hidden">
            <div className="flex min-h-0 flex-1 flex-col @xl:flex-row">
              <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-panel">
                <ScriptSurface
                  fieldRef={expandedRef}
                  ariaLabel={`${label} canvas`}
                  value={value}
                  onChange={onChange}
                  placeholder={placeholder}
                  spacious
                  minHeightClass="min-h-full"
                />
              </div>
              <aside
                aria-label="Delivery tags"
                className="flex max-h-60 shrink-0 flex-col border-t border-line bg-canvas p-3.5 @xl:max-h-none @xl:w-76 @xl:border-t-0 @xl:border-l"
              >
                <h3 className="mb-2 flex items-center gap-1.5 text-label text-ink">
                  <Icon name="brackets" className="text-accent-ink" />
                  Delivery tags
                </h3>
                <TagPalette
                  text={value}
                  onInsert={(tag) => insertInto(expandedRef, tag)}
                  className="min-h-0 flex-1"
                />
              </aside>
            </div>
          </div>
          <DialogFooter className="justify-between">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mono-annotation">
              <span className={tooLong ? "text-danger" : "text-ink-muted"}>
                {countLabel(chars)} {chars === 1 ? "character" : "characters"}
                {tooLong && ` / ${countLabel(MAX_SPEECH_CHARACTERS)}`}
              </span>
              {showCredits && chars > 0 && (
                <span className="text-ink-muted">
                  about {countLabel(credits)}{" "}
                  {credits === 1 ? "credit" : "credits"}
                </span>
              )}
              {tagCount > 0 && (
                <span className="text-accent-ink">
                  {tagCount} {tagCount === 1 ? "tag" : "tags"}
                </span>
              )}
            </div>
            <Button variant="primary" onClick={() => setExpanded(false)}>
              Done
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
