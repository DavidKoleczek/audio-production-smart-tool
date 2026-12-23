import type { SfxCall, SfxParameters } from "@/connection/api";
import { creditsLabel, secondsLabel } from "@/lib/format";
import { splitName } from "@/lib/paths";

// What ElevenLabs takes for a sound effect, which the tool checks again when a request is sent.
export const MAX_TAKES = 4;
export const MAX_PROMPT_CHARACTERS = 450;

/** The sound a call makes, by the name it is saved under. */
export function callName(call: SfxCall): string {
  return call.label ?? call.node_id ?? "Sound";
}

/** The audio files saved from a call's takes. */
export function callFiles(call: SfxCall): string[] {
  return call.takes.flatMap((take) => take.files);
}

/** What the tool makes a call's sound again by: its name, or that of a file of it. None when it has neither. */
export function soundName(call: SfxCall): string | null {
  const [file] = callFiles(call);
  return call.label ?? (file ? splitName(file)[0] : null);
}

/** The last call that made an audio file; none for one no call of the workspace made. */
export function callThatMade(calls: SfxCall[], name: string): SfxCall | null {
  return calls.findLast((call) => callFiles(call).includes(name)) ?? null;
}

/** What a call cost, from its takes; none when none says. */
export function callCredits(call: SfxCall): number | null {
  const costs = call.takes.flatMap((take) =>
    take.credits === null ? [] : [take.credits],
  );
  return costs.length > 0 ? costs.reduce((sum, cost) => sum + cost, 0) : null;
}

/** What a call set and cost, as its card lists it. The length asked for is left out once the takes have their own. */
export function callFacts(call: SfxCall): string[] {
  const { duration_seconds, prompt_influence, loop } = call.parameters;
  const credits = callCredits(call);
  const facts: string[] = [];
  if (
    duration_seconds !== null &&
    call.takes.every((take) => take.duration_seconds === null)
  ) {
    facts.push(secondsLabel(duration_seconds));
  }
  if (prompt_influence !== null) {
    facts.push(`influence ${prompt_influence}`);
  }
  if (loop) {
    facts.push("loop");
  }
  if (credits !== null) {
    facts.push(creditsLabel(credits));
  }
  return facts;
}

/** What a call's dialog lets the person change before the sound is made again. */
export type CallEdit = SfxParameters & { prompt: string; takes: number };

/** A call as its dialog starts from it. */
export function editOf(call: SfxCall): CallEdit {
  return {
    prompt: call.prompt ?? "",
    ...call.parameters,
    takes: Math.min(MAX_TAKES, Math.max(1, call.takes.length)),
  };
}

/**
 * An edited call as a message for the agent to make. It names the sound, so the agent makes that one again and it keeps
 * the takes it has.
 */
export function callMessage(call: SfxCall, edit: CallEdit): string {
  const sound = call.label
    ? `the sound "${call.label}"`
    : `the sound of the node ${call.node_id}`;
  const { duration_seconds: duration, prompt_influence: influence } = edit;
  return [
    `Make ${sound} again with exactly this prompt and these parameters:`,
    `Prompt: ${edit.prompt.trim()}`,
    `Duration: ${duration === null ? "your choice" : duration === 1 ? "1 second" : `${duration} seconds`}`,
    `Prompt influence: ${influence ?? "your choice"}`,
    `Loop: ${edit.loop === null ? "your choice" : edit.loop ? "yes" : "no"}`,
    `Takes: ${edit.takes}`,
  ].join("\n");
}
