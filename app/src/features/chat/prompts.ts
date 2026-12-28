import type { AudioCall } from "@/connection/api";
import { callName } from "@/features/chat/calls";
import type { Thread } from "@/features/chat/thread";

/** A prompt a new chat can start from, with what it was for and when it was sent. */
export type EarlierPrompt = {
  key: string;
  /** Whether a person asked it of an agent, or a sound was made from it. */
  from: "chat" | "sound";
  tag: string;
  when: string;
  text: string;
};

/**
 * The prompts a new chat can start from, newest first: what each chat was started with, and what each sound effect was last
 * made from. What was asked later in a chat is left out, since it says little away from the rest of the chat.
 */
export function earlierPrompts(
  threads: Thread[],
  calls: AudioCall[],
): EarlierPrompt[] {
  const asked = threads.flatMap(({ key, turns, sounds }): EarlierPrompt[] => {
    const first = turns[0]?.blocks.find((block) => block.kind === "message");
    const count = sounds.length === 1 ? "1 sound" : `${sounds.length} sounds`;
    return first
      ? [
          {
            key,
            from: "chat",
            tag: sounds.length === 0 ? "Chat" : `Chat, ${count}`,
            when: turns[0].started,
            text: first.text,
          },
        ]
      : [];
  });
  const effects = calls.filter(({ kind }) => kind === "sfx");
  const lastOf = new Map(effects.map((call) => [callName(call), call]));
  const made = [...lastOf].map(([tag, call]): EarlierPrompt => ({
    key: call.id,
    from: "sound",
    tag,
    when: call.time,
    text: call.prompt ?? "",
  }));
  const seen = new Set<string>();
  return [...asked, ...made]
    .sort((a, b) => Date.parse(b.when) - Date.parse(a.when))
    .filter(({ text }) => {
      const written = text.trim();
      const fresh = written !== "" && !seen.has(written);
      seen.add(written);
      return fresh;
    });
}
