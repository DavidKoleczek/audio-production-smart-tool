import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { Icon } from "@/components/ui/icon";
import { GROUP_LABEL } from "@/components/ui/popup";
import { useSettings } from "@/features/settings/settings";
import { TagGroups } from "@/features/speech/TagGroups";
import {
  cleanTag,
  effectiveTagGroups,
  isCustomizedTagGroups,
  resetDeliveryTags,
  saveCustomTag,
  unsavedTagsInText,
} from "@/features/speech/tags";
import { cn } from "@/lib/utils";

/**
 * Palette of Eleven v4 `[tag]` delivery cues with an inline input to save new reusable tags, one-click save for custom
 * tags spotted in the script, right-click deletion, and drag-to-reorganize across groups.
 */
export function TagPalette({
  text,
  onInsert,
  className,
}: {
  text: string;
  onInsert: (tag: string) => void;
  className?: string;
}) {
  const { settings } = useSettings();
  const [custom, setCustom] = useState("");
  const groups = effectiveTagGroups(settings.speech_tag_groups);
  const customized = isCustomizedTagGroups(settings.speech_tag_groups);
  const spotted = unsavedTagsInText(text, settings.speech_tag_groups);
  const cleaned = cleanTag(custom);

  const add = (insert: boolean) => {
    const tag = saveCustomTag(custom);
    if (!tag) {
      return;
    }
    setCustom("");
    if (insert) {
      onInsert(tag);
    }
  };

  return (
    <div className={cn("flex min-h-0 flex-col gap-2", className)}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          add(true);
        }}
        className="flex shrink-0 items-center gap-1"
      >
        <Input
          value={custom}
          onChange={(event) => setCustom(event.target.value)}
          placeholder="Add tag (e.g. British accent)"
          aria-label="New delivery tag"
          className="flex-1"
        />
        <Button
          type="submit"
          size="md"
          variant="secondary"
          disabled={!cleaned}
          title="Save tag and insert at cursor"
        >
          <Icon name="add" />
          Save
        </Button>
      </form>
      <div className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto pr-0.5">
        {spotted.length > 0 && (
          <div className="flex flex-col gap-1">
            <p className={cn(GROUP_LABEL, "px-0")}>In this script</p>
            <div className="flex flex-wrap gap-1">
              {spotted.map((tag) => (
                <button
                  key={tag}
                  type="button"
                  title={`Save [${tag}] for reuse`}
                  onClick={() => saveCustomTag(tag)}
                  className="inline-flex h-6 cursor-default items-center gap-1 rounded-sm border border-dashed border-line-control bg-field px-1.5 font-mono text-caption text-ink hover:border-ink hover:bg-hover focus-visible:focus-ring focus-visible:outline-none"
                >
                  <Icon name="add" />[{tag}]
                </button>
              ))}
            </div>
          </div>
        )}
        {groups.length > 0 ? (
          <TagGroups groups={groups} onPick={onInsert} />
        ) : (
          <div className="flex flex-col items-start gap-1.5 py-2 text-caption text-ink-muted">
            <span>No delivery tags left.</span>
            <Button size="sm" variant="secondary" onClick={resetDeliveryTags}>
              Restore default tags
            </Button>
          </div>
        )}
        {customized && groups.length > 0 && (
          <div className="pt-0.5">
            <Button
              size="sm"
              className="-ml-2 text-ink-muted"
              onClick={resetDeliveryTags}
            >
              Reset defaults
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
