import type {
  AppDraft,
  AppMaking,
  AppState,
  AppTab,
  SoundKind,
} from "@/connection/api";
import { pauseIfPlaying } from "@/features/player/playback";
import { SPEECH_MODEL, speechFromPicks } from "@/features/speech/speech";
import { voicesNow } from "@/features/speech/voices";
import {
  appStateNow,
  updateAppState,
  useAppState,
} from "@/features/workspaces/app-state";
import { moved } from "@/lib/reorder";

/**
 * A named set of audio files, which play from one list. The app keeps the tabs for the workspace, where an agent opens
 * and closes them too.
 */
export type Tab = AppTab;

export type RevealRequest = { name: string; focus: boolean; seq: number };

type Tabs = { tabs: Tab[]; active: string };

/** A tab with no files, numbered with the first number no tab has in its id or its name. */
function emptyTab(tabs: Tab[]): Tab {
  let number = 1;
  while (
    tabs.some((tab) => tab.id === `${number}` || tab.name === `Tab ${number}`)
  ) {
    number += 1;
  }
  return { id: `${number}`, name: `Tab ${number}`, audio: [], new: false };
}

// What a workspace with no tabs kept opens on. It is kept once something is done in it.
const FIRST = emptyTab([]);

/** The tabs as the app keeps them, with the one in view. */
function tabsOf(state: AppState): Tabs {
  const tabs = state.tabs.length > 0 ? state.tabs : [FIRST];
  const active = tabs.find((tab) => tab.id === state.active) ?? tabs[0];
  return { tabs, active: active.id };
}

/** The tab that `state` has in view. */
export function tabInView(state: AppState): Tab {
  const { tabs, active } = tabsOf(state);
  return tabs.find((tab) => tab.id === active) ?? tabs[0];
}

/** `state` once the person has seen `names`: they are no longer new, and nor is a tab with nothing new left in it. */
function seen(state: AppState, names: string[]): AppState {
  const new_audio = state.new_audio.filter((name) => !names.includes(name));
  return {
    ...state,
    new_audio,
    tabs: state.tabs.map((tab) =>
      tab.new && !tab.audio.some((name) => new_audio.includes(name))
        ? { ...tab, new: false }
        : tab,
    ),
  };
}

/** Take the mark for new off `names`, which the person clicked. */
export function markSeen(names: string[]) {
  if (appStateNow().new_audio.some((name) => names.includes(name))) {
    updateAppState((current) => seen(current, names));
  }
}

/** `state` with its tabs as `make` leaves them; `state` itself when that is as they are. */
function changed(state: AppState, make: (tabs: Tabs) => Tabs): AppState {
  const before = tabsOf(state);
  const next = make(before);
  if (next === before) {
    return state;
  }
  const left = before.tabs.find(
    (tab) => tab.id === before.active && tab.id !== next.active,
  );
  return seen(
    {
      ...state,
      tabs: next.tabs,
      active: next.tabs.length > 0 ? next.active : null,
      // A sound being made for a tab that closed has no place any more.
      making: state.making.filter(({ tab: id }) =>
        next.tabs.some((tab) => tab.id === id),
      ),
      drafts: state.drafts.filter(({ tab: id }) =>
        next.tabs.some((tab) => tab.id === id),
      ),
    },
    left?.audio ?? [],
  );
}

/**
 * Change the tabs, which the app then keeps for the workspace. `make` returns the tabs it is given to leave them, and is
 * called again with the tabs an agent changed meanwhile. What is new in the tab in view has been seen once another
 * takes its place.
 */
function change(make: (tabs: Tabs) => Tabs) {
  if (changed(appStateNow(), make) !== appStateNow()) {
    updateAppState((current) => changed(current, make));
  }
}

/** The id of what a tab shows, which the tab names. */
export function tabPanelId(tab: Tab): string {
  return `tab-panel-${tab.id}`;
}

/** Open a tab with no files after the one in view, which it becomes. */
export function newTab() {
  change(({ tabs, active }) => {
    const tab = emptyTab(tabs);
    const list = tabs.slice();
    list.splice(tabs.findIndex((each) => each.id === active) + 1, 0, tab);
    return { tabs: list, active: tab.id };
  });
}

/** Open a new tab named `name` with `audio` after the one in view, which it becomes. */
export function openInNewTab(name: string, audio: string[]) {
  change(({ tabs, active }) => {
    const base = emptyTab(tabs);
    const tab: Tab = {
      id: base.id,
      name: name.trim() || base.name,
      audio: [...new Set(audio)],
      new: false,
    };
    const list = tabs.slice();
    list.splice(tabs.findIndex((each) => each.id === active) + 1, 0, tab);
    return { tabs: list, active: tab.id };
  });
}

/** Bring a tab into view, as when it is clicked, which takes the mark for new off the tab but not off its files. */
export function activateTab(id: string) {
  change((tabs) =>
    tabs.tabs.some((tab) => tab.id === id && (tab.new || id !== tabs.active))
      ? {
          tabs: tabs.tabs.map((tab) =>
            tab.id === id && tab.new ? { ...tab, new: false } : tab,
          ),
          active: id,
        }
      : tabs,
  );
}

/** Give a tab another name. An empty name leaves it the one it has. */
export function renameTab(id: string, name: string) {
  const typed = name.trim();
  change((tabs) =>
    typed === "" || tabs.tabs.some((tab) => tab.id === id && tab.name === typed)
      ? tabs
      : {
          ...tabs,
          tabs: tabs.tabs.map((tab) =>
            tab.id === id ? { ...tab, name: typed } : tab,
          ),
        },
  );
}

/** Put a tab at `index` among the tabs, as when it is dragged along the strip. */
export function moveTab(id: string, index: number) {
  change((tabs) => {
    const list = moved(
      tabs.tabs,
      tabs.tabs.findIndex((tab) => tab.id === id),
      index,
    );
    return list === tabs.tabs ? tabs : { ...tabs, tabs: list };
  });
}

/** Add one or more files to the tab in view, after the files it has. Files it has already stay where they are. */
export function addAudio(name: string) {
  addAllAudio([name]);
}

/** Add every file in `names` that a tab does not have yet, in order: the tab `id`, or the one in view. */
export function addAllAudio(names: string[], id?: string) {
  change((tabs) => {
    const to = id ?? tabs.active;
    const current = tabs.tabs.find((tab) => tab.id === to);
    if (!current) {
      return tabs;
    }
    const added = names.filter((name) => !current.audio.includes(name));
    if (added.length === 0) {
      return tabs;
    }
    return {
      ...tabs,
      tabs: tabs.tabs.map((tab) =>
        tab.id === to ? { ...tab, audio: [...tab.audio, ...added] } : tab,
      ),
    };
  });
}

/** Put a file in a tab, right after one the tab has. */
export function addAudioAfter(id: string, after: string, name: string) {
  change((tabs) => ({
    ...tabs,
    tabs: tabs.tabs.map((tab) =>
      tab.id === id && !tab.audio.includes(name)
        ? {
            ...tab,
            audio: tab.audio.flatMap((each) =>
              each === after ? [each, name] : [each],
            ),
          }
        : tab,
    ),
  }));
}

/** The tab that has one of the files, the one in view before any other, and also when none has. */
export function tabHaving(names: string[]): Tab {
  const inView = tabInView(appStateNow());
  return (
    [inView, ...tabsOf(appStateNow()).tabs].find((tab) =>
      tab.audio.some((name) => names.includes(name)),
    ) ?? inView
  );
}

/** Bring the tab that has a file into view, or add the file to the one in view when none has it. */
export function showAudio(name: string) {
  const having = tabHaving([name]);
  if (having.audio.includes(name)) {
    activateTab(having.id);
  } else {
    addAudio(name);
  }
}

/** One item rendered in a tab: an audio file, a sound being made, or an unsent form. */
export type TabItem =
  | { kind: "audio"; name: string }
  | { kind: "making"; making: AppMaking }
  | { kind: "draft"; draft: AppDraft };

/**
 * What a tab shows, in order: its files by their names, each sound being made for it, and each form in it where its
 * files will go.
 */
export function tabItems(
  { id, audio }: Tab,
  making: AppMaking[],
  drafts: AppDraft[],
): TabItem[] {
  const ownMaking = making.filter(({ tab }) => tab === id);
  const ownDrafts = drafts.filter(({ tab }) => tab === id);
  const placed = (after: string | null): TabItem[] => [
    ...ownMaking
      .filter((each) => each.after === after)
      .map((each): TabItem => ({ kind: "making", making: each })),
    ...ownDrafts
      .filter((each) => each.after === after)
      .map((each): TabItem => ({ kind: "draft", draft: each })),
  ];
  return [
    ...placed(null),
    ...audio.flatMap((name): TabItem[] => [
      { kind: "audio", name },
      ...placed(name),
    ]),
    ...ownMaking
      .filter(({ after }) => after !== null && !audio.includes(after))
      .map((each): TabItem => ({ kind: "making", making: each })),
    ...ownDrafts
      .filter(({ after }) => after !== null && !audio.includes(after))
      .map((each): TabItem => ({ kind: "draft", draft: each })),
  ];
}

function newDraftId(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Add a blank Sound effect or Speech form at the end of `tab`, kept in app state across reloads. */
export function addDraft(tab: Tab, kind: SoundKind): string {
  const id = newDraftId();
  const time = new Date().toISOString();
  updateAppState((current) => {
    const { tabs, active } = tabsOf(current);
    const target = tabs.find((each) => each.id === tab.id) ?? tab;
    const savedTabs = tabs.some((each) => each.id === target.id)
      ? tabs
      : [...tabs, target];
    const voices = voicesNow();
    const rememberedVoice =
      voices?.find((each) => each.id === current.speech.voice_id) ??
      (current.speech.voice_id ? null : (voices?.[0] ?? null));
    const draft: AppDraft = {
      tab: target.id,
      after: target.audio.at(-1) ?? null,
      takes: kind === "speech" ? current.speech.takes : current.sfx.takes,
      call: {
        id,
        kind,
        audio_provider:
          kind === "speech" ? "elevenlabs" : current.sfx.audio_provider,
        run_id: null,
        tool_call_id: null,
        resumed_by: [],
        time,
        finished: null,
        flow_id: null,
        node_id: null,
        node_url: null,
        label: "",
        prompt: "",
        model:
          kind === "speech"
            ? SPEECH_MODEL
            : current.sfx.audio_provider === "elevenlabs"
              ? (current.sfx.sfx_model ?? "eleven_text_to_sound_v3")
              : null,
        parameters:
          kind === "speech"
            ? { duration_seconds: null, prompt_influence: null, loop: null }
            : {
                duration_seconds: current.sfx.duration_seconds,
                prompt_influence: current.sfx.prompt_influence,
                loop: current.sfx.loop,
              },
        speech:
          kind === "speech"
            ? speechFromPicks(current.speech, rememberedVoice)
            : null,
        takes: [],
        status: "draft",
        error: null,
      },
    };
    return {
      ...current,
      tabs: savedTabs,
      active: active || target.id,
      drafts: [...current.drafts, draft],
    };
  });
  return id;
}

/** Update a form kept in a tab. */
export function updateDraft(
  draftId: string,
  change: (draft: AppDraft) => AppDraft,
) {
  updateAppState((current) => {
    if (!current.drafts.some((each) => each.call.id === draftId)) {
      return current;
    }
    return {
      ...current,
      drafts: current.drafts.map((each) =>
        each.call.id === draftId ? change(each) : each,
      ),
    };
  });
}

/** Discard a form from its tab. */
export function removeDraft(draftId: string) {
  updateAppState((current) => {
    if (!current.drafts.some((each) => each.call.id === draftId)) {
      return current;
    }
    return {
      ...current,
      drafts: current.drafts.filter((each) => each.call.id !== draftId),
    };
  });
}

/** Restore a form if generation failed after it was swapped for its generating placeholder. */
export function restoreDraft(draft: AppDraft) {
  updateAppState((current) => {
    if (current.drafts.some((each) => each.call.id === draft.call.id)) {
      return current;
    }
    if (!current.tabs.some((tab) => tab.id === draft.tab)) {
      return current;
    }
    return {
      ...current,
      drafts: [...current.drafts, draft],
    };
  });
}

/** Put a file at `index` among a tab's files, as when it is dragged vertically. */
export function moveAudio(id: string, name: string, index: number) {
  change((tabs) => {
    const target = tabs.tabs.find((tab) => tab.id === id);
    if (!target) {
      return tabs;
    }
    const list = moved(target.audio, target.audio.indexOf(name), index);
    return list === target.audio
      ? tabs
      : {
          ...tabs,
          tabs: tabs.tabs.map((tab) =>
            tab.id === id ? { ...tab, audio: list } : tab,
          ),
        };
  });
}

/** Take a file out of a tab, leaving the file where it is. */
export function removeAudio(id: string, name: string) {
  removeAllAudio(id, [name]);
}

/** Take every file in `names` out of a tab, leaving the files where they are. */
export function removeAllAudio(id: string, names: string[]) {
  const before = tabsOf(appStateNow());
  if (id === before.active) {
    names.forEach(pauseIfPlaying);
  }
  change((tabs) => ({
    ...tabs,
    tabs: tabs.tabs.map((tab) =>
      tab.id === id
        ? { ...tab, audio: tab.audio.filter((each) => !names.includes(each)) }
        : tab,
    ),
  }));
}

/**
 * Close every tab that `keep` leaves out. When the one in view closes, the one after it comes into view, or the one
 * before when it was the last. Closing every tab leaves the empty one a workspace opens on.
 */
function close(keep: (tabs: Tab[]) => Tab[]) {
  change(({ tabs, active }) => {
    const left = keep(tabs);
    const at = tabs.findIndex((tab) => tab.id === active);
    const next =
      tabs.slice(at).find((tab) => left.includes(tab)) ?? left.at(-1);
    return { tabs: left, active: next?.id ?? active };
  });
}

export function closeTab(id: string) {
  close((tabs) => tabs.filter((tab) => tab.id !== id));
}

/** Close every tab but `id`. */
export function closeOtherTabs(id: string) {
  close((tabs) => tabs.filter((tab) => tab.id === id));
}

/** Close the tabs after `id`. */
export function closeTabsAfter(id: string) {
  close((tabs) => tabs.slice(0, tabs.findIndex((tab) => tab.id === id) + 1));
}

export function closeAllTabs() {
  close(() => []);
}

/** The tabs open, in the order they show, and the one in view. */
export function useTabs(): Tabs & { current: Tab } {
  const { state } = useAppState();
  return { ...tabsOf(state), current: tabInView(state) };
}
