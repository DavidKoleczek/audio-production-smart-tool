import type { SpeechTagGroup } from "@/connection/api";
import { settingsNow, updateSettings } from "@/features/settings/settings";

export const SAVED_TAG_GROUP = "Saved";

/** Default Eleven v4 delivery tag groups (without brackets). */
export const DEFAULT_TAG_GROUPS: readonly SpeechTagGroup[] = [
  {
    label: "Emotion",
    tags: [
      "excited",
      "angry",
      "sarcastic",
      "curious",
      "happy",
      "sad",
      "playful",
      "menacing",
      "tired",
      "nervous",
      "weak",
      "bored",
    ],
  },
  {
    label: "Reactions",
    tags: [
      "clears throat",
      "laughs",
      "chuckles",
      "sighs",
      "gasps",
      "exhales",
      "coughing",
      "yawning",
      "humming",
      "scoffing",
      "panting",
    ],
  },
  {
    label: "Delivery",
    tags: [
      "whispers",
      "shouts",
      "softly",
      "measured",
      "casual",
      "singing",
      "under his breath",
      "voice breaking",
    ],
  },
  {
    label: "Pacing",
    tags: ["short pause", "long pause", "slowly", "rushed"],
  },
];

function cloneGroups(groups: readonly SpeechTagGroup[]): SpeechTagGroup[] {
  return groups.map((group) => ({
    label: group.label,
    tags: [...group.tags],
  }));
}

/** Active tag groups: the user's persisted organization when customized, or the built-in defaults. */
export function effectiveTagGroups(
  stored: readonly SpeechTagGroup[] | null | undefined,
): SpeechTagGroup[] {
  if (stored === null || stored === undefined) {
    return cloneGroups(DEFAULT_TAG_GROUPS);
  }
  return cloneGroups(stored);
}

/** Whether the user has added, deleted, or reorganized delivery tags from the defaults. */
export function isCustomizedTagGroups(
  stored: readonly SpeechTagGroup[] | null | undefined,
): boolean {
  return stored !== null && stored !== undefined;
}

/** Strip surrounding square brackets and collapse outer whitespace. */
export function cleanTag(raw: string): string {
  return raw
    .trim()
    .replace(/^\[+/, "")
    .replace(/\]+$/, "")
    .replace(/[\r\n[\]]+/g, " ")
    .trim();
}

/** All tags across every group in display order, deduplicated case-insensitively. */
export function allTags(
  stored: readonly SpeechTagGroup[] | null | undefined,
): string[] {
  const seen = new Set<string>();
  const combined: string[] = [];
  for (const group of effectiveTagGroups(stored)) {
    for (const tag of group.tags) {
      const key = tag.toLowerCase();
      if (!seen.has(key)) {
        seen.add(key);
        combined.push(tag);
      }
    }
  }
  return combined;
}

/** Filter tag groups by a search query, omitting groups with no matches. */
export function filterTagGroups(
  groups: readonly SpeechTagGroup[],
  query: string,
): SpeechTagGroup[] {
  const needle = query.trim().toLowerCase();
  if (!needle) {
    return groups.filter((group) => group.tags.length > 0);
  }
  const matched: SpeechTagGroup[] = [];
  for (const group of groups) {
    const tags = group.tags.filter((tag) => tag.toLowerCase().includes(needle));
    if (tags.length > 0) {
      matched.push({ label: group.label, tags });
    }
  }
  return matched;
}

/** Save a custom delivery tag into the Saved group in global app settings. */
export function saveCustomTag(raw: string): string | null {
  const tag = cleanTag(raw);
  if (!tag) {
    return null;
  }
  const key = tag.toLowerCase();
  const current = effectiveTagGroups(settingsNow().speech_tag_groups);
  for (const group of current) {
    const existing = group.tags.find((each) => each.toLowerCase() === key);
    if (existing) {
      return existing;
    }
  }
  updateSettings((settings) => {
    const groups = effectiveTagGroups(settings.speech_tag_groups);
    const saved = groups.find((group) => group.label === SAVED_TAG_GROUP);
    if (saved) {
      saved.tags.unshift(tag);
    } else {
      groups.unshift({ label: SAVED_TAG_GROUP, tags: [tag] });
    }
    return { ...settings, speech_tag_groups: groups };
  });
  return tag;
}

/** Delete any delivery tag (custom or default) from global app settings, pruning empty groups. */
export function deleteDeliveryTag(tag: string) {
  const key = tag.toLowerCase();
  updateSettings((settings) => {
    const groups = effectiveTagGroups(settings.speech_tag_groups)
      .map((group) => ({
        label: group.label,
        tags: group.tags.filter((each) => each.toLowerCase() !== key),
      }))
      .filter((group) => group.tags.length > 0);
    return { ...settings, speech_tag_groups: groups };
  });
}

/** Move a delivery tag to `targetIndex` inside `targetGroupLabel` (within or across groups). */
export function moveDeliveryTag(
  tag: string,
  targetGroupLabel: string,
  targetIndex: number,
) {
  const key = tag.toLowerCase();
  updateSettings((settings) => {
    const groups = effectiveTagGroups(settings.speech_tag_groups);
    let moving: string | null = null;
    for (const group of groups) {
      const idx = group.tags.findIndex((each) => each.toLowerCase() === key);
      if (idx >= 0) {
        moving = group.tags.splice(idx, 1)[0];
        break;
      }
    }
    if (moving === null) {
      return settings;
    }
    let destination = groups.find((group) => group.label === targetGroupLabel);
    if (!destination) {
      destination = { label: targetGroupLabel, tags: [] };
      groups.push(destination);
    }
    const clamped = Math.max(0, Math.min(destination.tags.length, targetIndex));
    destination.tags.splice(clamped, 0, moving);
    const nonEmpty = groups.filter((group) => group.tags.length > 0);
    return { ...settings, speech_tag_groups: nonEmpty };
  });
}

/** Replace persisted delivery tag groups directly, such as when Escape cancels a drag. */
export function restoreTagGroups(groups: SpeechTagGroup[] | null) {
  updateSettings((settings) => ({
    ...settings,
    speech_tag_groups: groups === null ? null : cloneGroups(groups),
  }));
}

/** Restore the default delivery tag groups and order. */
export function resetDeliveryTags() {
  updateSettings((settings) => ({
    ...settings,
    speech_tag_groups: null,
  }));
}

/** Locate a tag's group label and index within `groups`, or null if absent. */
export function locateTag(
  groups: readonly SpeechTagGroup[],
  tag: string,
): { group: string; index: number } | null {
  const key = tag.toLowerCase();
  for (const group of groups) {
    const index = group.tags.findIndex((each) => each.toLowerCase() === key);
    if (index >= 0) {
      return { group: group.label, index };
    }
  }
  return null;
}

/** Return unique `[tag]` names currently present in `text`, in order of appearance. */
export function tagsInText(text: string): string[] {
  const found: string[] = [];
  const seen = new Set<string>();
  for (const match of text.matchAll(/\[([^[\]\r\n]+)\]/g)) {
    const tag = cleanTag(match[1]);
    const key = tag.toLowerCase();
    if (tag && !seen.has(key)) {
      seen.add(key);
      found.push(tag);
    }
  }
  return found;
}

/** Tags in `text` that are not currently in any saved or default tag group. */
export function unsavedTagsInText(
  text: string,
  stored: readonly SpeechTagGroup[] | null | undefined,
): string[] {
  const existing = new Set(allTags(stored).map((tag) => tag.toLowerCase()));
  return tagsInText(text).filter((tag) => !existing.has(tag.toLowerCase()));
}

/** Insert `[tag]` cleanly at `[start, end]` in `text`, spacing around adjacent words. */
export function insertTagAt(
  text: string,
  start: number,
  end: number,
  rawTag: string,
): { text: string; cursor: number } {
  const tag = cleanTag(rawTag);
  if (!tag) {
    return { text, cursor: end };
  }
  const before = text.slice(0, start);
  const after = text.slice(end);
  const needSpaceBefore =
    before.length > 0 && !/[\s(["'\u201c\u2018]$/.test(before);
  const needSpaceAfter =
    after.length === 0 || !/^[\s.,!?;:\])"'\u201d\u2019]/.test(after);
  const token = `${needSpaceBefore ? " " : ""}[${tag}]${needSpaceAfter ? " " : ""}`;
  return {
    text: before + token + after,
    cursor: before.length + token.length,
  };
}

export type TagTrigger = {
  /** Index of the opening `[` in the text. */
  start: number;
  /** End index to replace (including an adjacent auto-inserted `]` if present). */
  end: number;
  /** What the user has typed after `[`. */
  query: string;
};

/** Detect whether the caret is inside an unfinished `[...` tag for inline autocomplete. */
export function activeTagTrigger(
  text: string,
  cursor: number,
): TagTrigger | null {
  const before = text.slice(0, cursor);
  const open = before.lastIndexOf("[");
  if (open < 0) {
    return null;
  }
  const inside = before.slice(open + 1);
  if (inside.includes("]") || inside.includes("\n") || inside.length > 48) {
    return null;
  }
  const nextChar = text[cursor];
  return {
    start: open,
    end: nextChar === "]" ? cursor + 1 : cursor,
    query: inside,
  };
}

/** Replace the active `[query` trigger with `[tag]`. */
export function applyTagTrigger(
  text: string,
  trigger: TagTrigger,
  rawTag: string,
): { text: string; cursor: number } {
  const tag = cleanTag(rawTag);
  const before = text.slice(0, trigger.start);
  const after = text.slice(trigger.end);
  const needSpaceAfter =
    after.length === 0 || !/^[\s.,!?;:\])"'\u201d\u2019]/.test(after);
  const token = `[${tag}]${needSpaceAfter ? " " : ""}`;
  return {
    text: before + token + after,
    cursor: before.length + token.length,
  };
}

/** Split text into alternating plain segments and `[tag]` segments for live highlighting. */
export type TextSegment = { text: string; isTag: boolean };

export function splitTranscriptSegments(text: string): TextSegment[] {
  const segments: TextSegment[] = [];
  let last = 0;
  for (const match of text.matchAll(/\[[^[\]\r\n]+\]/g)) {
    const index = match.index ?? 0;
    if (index > last) {
      segments.push({ text: text.slice(last, index), isTag: false });
    }
    segments.push({ text: match[0], isTag: true });
    last = index + match[0].length;
  }
  if (last < text.length) {
    segments.push({ text: text.slice(last), isTag: false });
  }
  return segments;
}
