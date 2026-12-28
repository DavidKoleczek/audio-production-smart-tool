import { useSyncExternalStore } from "react";

import type { IconName } from "@/components/ui/icon";
import type {
  RunEvent,
  RunRecord,
  RunUsage,
  AudioCall,
} from "@/connection/api";
import { useActivity, type Activity } from "@/features/chat/activity";
import type { SessionAgent } from "@/features/chat/agents";
import { callName } from "@/features/chat/calls";
import { onRenamed } from "@/features/files/renames";
import { machineName, movedPath } from "@/lib/paths";

const APP = "app";
// The MCP servers an agent's tool calls name: ElevenLabs's, and the tool's own that plays the agent a file.
const ELEVENLABS = "elevenlabs";
const LISTEN = "listen";
// The tool's own commands that make a sound and save a take, which read better as the sound than as the command.
const CREATE =
  /audio-production(?:\.cmd)?\s+create-(?:elevenlabs-sfx|chatgpt-sfx|elevenlabs-speech)\b/;
const SAVE = /audio-production(?:\.cmd)?\s+save-sfx\b/;
const DRAFT_FLAG = /(?:^|\s)--draft(?:\s|$)/;
// The tool's own command an agent names its chat with, and nothing else but a change to the workspace's folder before it.
const NAMES_CHAT =
  /^\s*(?:cd\s+(?:"[^"]*"|'[^']*'|[^\s;&|"']+)\s*&&\s*)?audio-production(?:\.cmd)?\s+rename-chat(?:\s+(?:"[^"]*"|'[^']*'|[^\s;&|"']+))*\s*$/;
const NAMED = /--name\s+("[^"]+"|'[^']+'|\S+)/;
// A reference an agent listens to goes by its whole path, and the workspace's audio by its path there.
const WHOLE_PATH = /^(?:[a-z]:)?[\\/]/i;
const AUDIO_FOLDER = /^\.audio-production\//;
const PROMPTED = /--prompt\s+("(?:[^"\\]|\\.)+"|'[^']+')/;
const TEXT_ARG = /--text\s+("(?:[^"\\]|\\.)+"|'[^']+')/;

type Words = { done: string; doing: string; icon: IconName };

/** A tool's verb for done and for under way, and its icon, by the name the agent gives the tool. */
const TOOLS: Record<string, Words> = {
  Bash: { done: "Ran", doing: "Running", icon: "terminal" },
  PowerShell: { done: "Ran", doing: "Running", icon: "terminal" },
  Read: { done: "Read", doing: "Reading", icon: "file" },
  Edit: { done: "Edited", doing: "Editing", icon: "file-edit" },
  MultiEdit: { done: "Edited", doing: "Editing", icon: "file-edit" },
  Write: { done: "Wrote", doing: "Writing", icon: "file-edit" },
  Glob: { done: "Searched", doing: "Searching", icon: "search" },
  Grep: { done: "Searched", doing: "Searching", icon: "search" },
  commandExecution: { done: "Ran", doing: "Running", icon: "terminal" },
  Skill: { done: "Read the skill", doing: "Reading the skill", icon: "file" },
  fileChange: { done: "Edited", doing: "Editing", icon: "file-edit" },
  webSearch: { done: "Searched", doing: "Searching", icon: "search" },
  WebSearch: { done: "Searched", doing: "Searching", icon: "search" },
  WebFetch: { done: "Read", doing: "Reading", icon: "link-out" },
  ToolSearch: {
    done: "Looked up tools",
    doing: "Looking up tools",
    icon: "search",
  },
  imageView: { done: "Looked at", doing: "Looking at", icon: "file" },
};
// An agent makes sounds with the tool's own command. When it calls ElevenLabs directly instead, these word its steps.
const ELEVENLABS_TOOLS: Record<string, Words> = {
  creative_create_flow: {
    done: "Created the flow",
    doing: "Creating the flow",
    icon: "waveform",
  },
  creative_get_flow: {
    done: "Read the flow",
    doing: "Reading the flow",
    icon: "waveform",
  },
  creative_get_flow_node: {
    done: "Read the node",
    doing: "Reading the node",
    icon: "waveform",
  },
  creative_add_flow_node: {
    done: "Added the node",
    doing: "Adding the node",
    icon: "waveform",
  },
  creative_update_node: {
    done: "Changed the node",
    doing: "Changing the node",
    icon: "waveform",
  },
  creative_run_flow_nodes: {
    done: "Ran the node",
    doing: "Running the node",
    icon: "waveform",
  },
  creative_get_flow_run_status: {
    done: "Checked the takes",
    doing: "Checking the takes",
    icon: "waveform",
  },
  creative_get_guide: {
    done: "Read the guide",
    doing: "Reading the guide",
    icon: "file",
  },
  creative_get_model_guide: {
    done: "Read the guide for",
    doing: "Reading the guide for",
    icon: "file",
  },
  creative_get_model_schema: {
    done: "Read the parameters of",
    doing: "Reading the parameters of",
    icon: "file",
  },
  account_get_usage: {
    done: "Read the credits",
    doing: "Reading the credits",
    icon: "waveform",
  },
};
const LISTENED: Words = {
  done: "Listened to",
  doing: "Listening to",
  icon: "speaker",
};
const CREATED: Words = { done: "Made", doing: "Making", icon: "waveform" };
const DRAFTED: Words = {
  done: "Drafted",
  doing: "Drafting",
  icon: "file-edit",
};
const SAVED: Words = { done: "Saved", doing: "Saving", icon: "waveform" };
// The arguments that name what a call works on, in the order they are looked for.
const TARGET_ARGUMENTS = [
  "file_path",
  "path",
  "command",
  "pattern",
  "query",
  "url",
  "description",
  "skill",
  "prompt",
];

export type StepState = "running" | "done" | "failed" | "unfinished";

/**
 * One step as a row shows it: a plain verb, what it worked on, and how it went. A tool call, with what it was called
 * with and what came back; or a stretch of reasoning, with the agent's own summary of it when it gave one.
 */
export type Step = {
  kind: "tool" | "reasoning";
  key: string;
  /** The tool's name, as the agent called it. */
  name: string;
  verb: string;
  doing: string;
  icon: IconName;
  target: string;
  state: StepState;
  started: string;
  finished: string | null;
  error: string | null;
  input: Record<string, unknown>;
  output: string | null;
  summary: string | null;
};

type Ending = Exclude<RunRecord["status"], "running">;

/** What one part of a run shows as, in order. */
export type Block =
  | {
      kind: "message";
      key: string;
      sender: string;
      text: string;
      /** Whether a separate exact transcript accompanied this request. */
      hasTranscript?: boolean;
      /** The names of the files that came with it. */
      references: string[];
      /** Whether it was sent to the agent while it worked. */
      steering: boolean;
      /** Why it did not reach the agent, when it did not. */
      failed: string | null;
    }
  | { kind: "said"; key: string; text: string }
  | {
      kind: "steps";
      key: string;
      steps: Step[];
      started: string;
      finished: string | null;
      state: "running" | "done" | "failed";
      /** Nothing has followed it yet in a run still working, so it stays open. */
      latest: boolean;
    }
  | {
      kind: "call";
      key: string;
      call: AudioCall;
      /** Whether the call is kept, and not only asked for by a command that has yet to begin. */
      kept: boolean;
    }
  | {
      kind: "ended";
      key: string;
      status: Ending;
      /** None for a run whose process stopped without saying how. */
      ended: string | null;
      error: string | null;
      usage: RunUsage | null;
      /** What the sounds it made cost in the audio provider's credits; none when it made no sound. */
      credits: number | null;
    };

/** One request to an agent and everything that came of it. */
export type Turn = {
  /** The id of the run that it is. */
  id: string;
  number: number;
  started: string;
  /** What its record says it was sent with, such as the model. */
  request: Record<string, unknown>;
  blocks: Block[];
  steps: Step[];
  /** The names of the sounds being made in it now, in the order they were asked for. */
  making: string[];
  /** Whether its agent is still at work. */
  live: boolean;
  /** Whether it started a new session in a conversation that had one, as with a model of another agent provider. */
  newSession: boolean;
};

/** A conversation: a request, and those that went on from it, oldest first, in one agent session or more. */
export type Thread = {
  /** The id of its first run, which it keeps as runs are added. */
  key: string;
  /** What its last session runs on, which the next request goes on in; none when no run of it started an agent. */
  session: SessionAgent | null;
  /** The name it was given, or else the first line of its first request. */
  title: string;
  turns: Turn[];
  /** The audio files saved from what it made, in the order they were made. */
  sounds: string[];
  /** The turn whose agent is at work. */
  live: Turn | null;
  /** When something last happened in it. */
  latest: string;
};

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function strings(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((each): each is string => typeof each === "string")
    : [];
}

/** The names of the files that came with a message. A run keeps the workspace's audio by its path from the workspace. */
function attached(value: unknown): string[] {
  return strings(value).map((name) => name.replace(AUDIO_FOLDER, ""));
}

function firstLine(value: string): string {
  return value.trim().split("\n")[0]?.trim() ?? "";
}

/** Who sent a request or a message, by the origin the run records. */
function sender(origin: unknown): string {
  if (origin === APP) {
    return "You";
  }
  return text(origin) ?? "Command line";
}

/** What a call works on, from what it was called with. */
function targetOf(name: string, input: Record<string, unknown>): string {
  if (name === "fileChange" && Array.isArray(input.changes)) {
    return input.changes
      .map((change) => machineName(text(record(change).path) ?? ""))
      .filter(Boolean)
      .join(", ");
  }
  for (const argument of TARGET_ARGUMENTS) {
    const value = text(input[argument]);
    if (value?.trim()) {
      return argument.includes("path") ? machineName(value) : firstLine(value);
    }
  }
  return "";
}

/** The command a call to a shell runs; empty for a call to any other tool. */
function commandOf(event: RunEvent): string {
  return text(record(record(event.data.data).arguments).command) ?? "";
}

/** What an ElevenLabs call works on: what it names, or the nodes it names by their ids, as the flow labels them. */
function elevenLabsTarget(
  input: Record<string, unknown>,
  labels: ReadonlyMap<string, string>,
): string {
  const named =
    text(input.label) ?? text(input.name) ?? text(input.model_id) ?? null;
  if (named) {
    return named;
  }
  const nodes = [text(input.node_id) ?? "", ...strings(input.node_ids)];
  return nodes
    .filter(Boolean)
    .map((node) => labels.get(node) ?? node)
    .join(", ");
}

function toolStep(
  runId: string,
  event: RunEvent,
  labels: ReadonlyMap<string, string>,
  draftRun: boolean,
): Step {
  const data = record(event.data.data);
  const name = text(data.tool_name) ?? "";
  const server = text(data.server);
  const input = record(data.arguments);
  const command = commandOf(event);
  let words = TOOLS[name] ?? { done: name, doing: name, icon: "terminal" };
  let target: string;
  if (server === ELEVENLABS) {
    words = ELEVENLABS_TOOLS[name] ?? {
      done: name,
      doing: name,
      icon: "waveform",
    };
    target = elevenLabsTarget(input, labels);
  } else if (server === LISTEN) {
    words = LISTENED;
    const heard = text(input.name) ?? "";
    target = WHOLE_PATH.test(heard) ? machineName(heard) : heard;
  } else if (
    words.icon === "terminal" &&
    (CREATE.test(command) || SAVE.test(command))
  ) {
    words = CREATE.test(command)
      ? draftRun || DRAFT_FLAG.test(command)
        ? DRAFTED
        : CREATED
      : SAVED;
    target = argument(command, NAMED) ?? "";
  } else {
    target = targetOf(name, input);
  }
  return {
    kind: "tool",
    key: `${runId}:${text(data.tool_call_id) ?? event.time}`,
    name,
    verb: words.done,
    doing: words.doing,
    icon: words.icon,
    target,
    state: "running",
    started: event.time,
    finished: null,
    error: null,
    input,
    output: null,
    summary: null,
  };
}

/** What a command gives an argument that `pattern` finds, without its quotes. */
function argument(command: string, pattern: RegExp): string | null {
  return (
    pattern
      .exec(command)?.[1]
      ?.replace(/^["']|["']$/g, "")
      .replace(/\\(.)/g, "$1") ?? null
  );
}

/**
 * The call a command is about to make, as far as the command says. It stands in for the call until that is kept, which
 * is a moment after the command begins, and an agent provider may run the commands it is given one after another.
 */
function asked(runId: string, callId: string, event: RunEvent): AudioCall {
  const command = commandOf(event);
  const isSpeech = command.includes("create-elevenlabs-speech");
  return {
    id: callId,
    kind: isSpeech ? "speech" : "sfx",
    audio_provider: command.includes("create-chatgpt-sfx")
      ? "chatgpt"
      : "elevenlabs",
    run_id: runId,
    tool_call_id: callId,
    resumed_by: [],
    time: event.time,
    finished: null,
    flow_id: null,
    node_id: null,
    node_url: null,
    label: argument(command, NAMED),
    prompt: argument(command, isSpeech ? TEXT_ARG : PROMPTED),
    model: null,
    parameters: { duration_seconds: null, prompt_influence: null, loop: null },
    speech: null,
    takes: [],
    status: "running",
    error: null,
  };
}

/** The first line of a reasoning summary, without the Markdown that makes it a heading. */
function headline(summary: string): string {
  return firstLine(summary)
    .replace(/^#+\s*/, "")
    .replace(/\*\*|__/g, "")
    .trim();
}

function reasoning(runId: string, event: RunEvent): Step {
  return {
    kind: "reasoning",
    key: `${runId}:reasoning:${event.time}`,
    name: "",
    verb: "Reasoned",
    doing: "Reasoning",
    icon: "thought",
    target: "",
    state: "running",
    started: event.time,
    finished: null,
    error: null,
    input: {},
    output: null,
    summary: null,
  };
}

function latestOf(times: string[]): string | null {
  let latest: string | null = null;
  for (const time of times) {
    if (latest === null || Date.parse(time) > Date.parse(latest)) {
      latest = time;
    }
  }
  return latest;
}

/** What a run's sounds cost, from the calls it made; none when it made no sound that says. */
function creditsOf(calls: AudioCall[]): number | null {
  const costs = calls.flatMap((call) =>
    call.takes.flatMap((take) => (take.credits === null ? [] : [take.credits])),
  );
  return costs.length > 0 ? costs.reduce((sum, cost) => sum + cost, 0) : null;
}

/** One run's blocks: its request, what its agent said and did, the sounds it made, and how it ended. */
function turnOf(
  run: RunRecord,
  events: RunEvent[],
  calls: AudioCall[],
  number: number,
  newSession: boolean,
  labels: ReadonlyMap<string, string>,
): Turn {
  const over = events.some(
    (event) => event.kind === "finished" || event.kind === "failed",
  );
  // A run's last event is written before its record says it ended.
  const live = run.status === "running" && !over;
  const draftRun = run.request.draft === true;
  const turn: Turn = {
    id: run.id,
    number,
    started: run.started,
    request: run.request,
    blocks: [
      {
        kind: "message",
        key: `${run.id}:asked`,
        sender: sender(run.origin),
        text: run.prompt,
        hasTranscript: run.request.transcript === true,
        references: attached(run.request.references),
        steering: false,
        failed: null,
      },
    ],
    steps: [],
    making: [],
    live,
    newSession,
  };
  const byKey = new Map<string, Step>();
  // The tool calls that have ended.
  const answered = new Set(
    events.flatMap((event) =>
      event.data.kind === "tool_result"
        ? [text(record(event.data.data).tool_call_id)]
        : [],
    ),
  );
  // The reasoning that has not ended yet.
  let thinking: Step | null = null;
  const stepsIn = (time: string): Extract<Block, { kind: "steps" }> => {
    const lastBlock = turn.blocks.at(-1);
    if (lastBlock?.kind === "steps") {
      return lastBlock;
    }
    const block = {
      kind: "steps" as const,
      key: `${run.id}:${turn.blocks.length}`,
      steps: [],
      started: time,
      finished: null,
      state: "done" as const,
      latest: false,
    };
    turn.blocks.push(block);
    return block;
  };
  for (const event of events) {
    if (event.kind === "started") {
      continue;
    }
    const kind = event.kind === "agent" ? text(event.data.kind) : null;
    const said = text(event.data.text) ?? "";
    // What the agent does next ends reasoning whose own end was not reported. A command's result or a message to the
    // agent can come while it reasons.
    if (
      thinking &&
      (kind === "reasoning_started" ||
        kind === "tool_call" ||
        kind === "message")
    ) {
      thinking.finished = event.time;
      thinking = null;
    }
    if (
      kind === "reasoning_started" ||
      // A run made before starts were kept has only its summaries.
      (kind === "reasoning" && !thinking && said.trim())
    ) {
      thinking = reasoning(run.id, event);
      turn.steps.push(thinking);
      stepsIn(event.time).steps.push(thinking);
    }
    if (thinking && kind === "reasoning") {
      if (said.trim()) {
        thinking.summary = said;
        thinking.target = headline(said);
      }
      thinking.finished = event.time;
      thinking = null;
    }
    if (event.kind === "agent") {
      const data = record(event.data.data);
      const callId = text(data.tool_call_id) ?? "";
      if (kind === "tool_call") {
        // A command that makes sounds shows as their cards in place of a step, and one that goes on with a sound as
        // the card it has.
        const command = commandOf(event);
        const creates =
          CREATE.test(command) && !draftRun && !DRAFT_FLAG.test(command);
        const made = calls.filter((call) => call.tool_call_id === callId);
        const goesOn = calls.some((call) => call.resumed_by.includes(callId));
        const waiting =
          live &&
          creates &&
          !goesOn &&
          made.length === 0 &&
          !answered.has(callId);
        if (made.length > 0 || waiting) {
          const shown = waiting ? [asked(run.id, callId, event)] : made;
          for (const [index, call] of shown.entries()) {
            // A call goes with its sounds once the person has deleted every one of them.
            if (
              call.takes.length > 0 &&
              call.takes.every((take) => take.deleted)
            ) {
              continue;
            }
            turn.blocks.push({
              kind: "call",
              // The same once the call is kept, so its card stays the one it was.
              key: `${run.id}:${callId}:${index}`,
              call,
              kept: !waiting,
            });
            if (live && call.status === "running") {
              turn.making.push(callName(call));
            }
          }
        } else if (!goesOn && !NAMES_CHAT.test(command)) {
          // The name an agent gives its chat shows as the chat's, and not as a step.
          const step = toolStep(run.id, event, labels, draftRun);
          byKey.set(step.key, step);
          turn.steps.push(step);
          stepsIn(event.time).steps.push(step);
        }
      } else if (kind === "tool_result") {
        const step = byKey.get(`${run.id}:${callId}`);
        if (step) {
          step.finished = event.time;
          step.output = text(data.result);
          step.state = data.success === false ? "failed" : "done";
          step.error =
            data.success === false
              ? firstLine(step.output ?? "") || "It failed."
              : null;
        }
      } else if (kind === "message" && said.trim()) {
        turn.blocks.push({
          kind: "said",
          key: `${run.id}:said:${event.time}`,
          text: said,
        });
      }
    } else if (event.kind === "steered") {
      turn.blocks.push({
        kind: "message",
        key: `${run.id}:steered:${event.time}`,
        sender: sender(event.data.origin),
        text: text(event.data.message) ?? "",
        references: attached(event.data.references),
        steering: true,
        failed: text(event.data.error),
      });
    } else {
      const status = (text(event.data.status) as Ending | null) ?? "failed";
      turn.blocks.push({
        kind: "ended",
        key: `${run.id}:ended`,
        status,
        ended: event.time,
        error: text(event.data.error),
        usage: (event.data.usage as RunUsage | null | undefined) ?? run.usage,
        credits: creditsOf(calls),
      });
    }
  }
  // A run whose process ended before the run did says so only in its record.
  if (!over && run.status !== "running") {
    turn.blocks.push({
      kind: "ended",
      key: `${run.id}:ended`,
      status: run.status,
      ended: null,
      error: run.error,
      usage: run.usage,
      credits: creditsOf(calls),
    });
  }
  const lastBlock = turn.blocks.at(-1);
  for (const step of turn.steps) {
    if (step.state === "running" && step.finished === null && !live) {
      step.state = "unfinished";
    } else if (step.state === "running" && step.finished !== null) {
      step.state = "done";
    }
  }
  for (const block of turn.blocks) {
    if (block.kind !== "steps") {
      continue;
    }
    const states = block.steps.map((step) => step.state);
    block.state = states.includes("failed")
      ? "failed"
      : states.includes("running")
        ? "running"
        : "done";
    block.finished = latestOf(
      block.steps.map((step) => step.finished ?? step.started),
    );
    block.latest = live && lastBlock === block;
  }
  return turn;
}

// The turn last made of each run, and what it was made from, so a run that has not changed keeps its turn.
const made = new Map<string, { from: string; turn: Turn }>();
// The conversations last made and what they were made from, since several parts of the view show them.
let listed: { from: Activity; threads: Thread[] } | null = null;

/** The workspace's conversations, oldest first. */
function threadsOf(activity: Activity): Thread[] {
  if (listed?.from === activity) {
    return listed.threads;
  }
  const labels = new Map(
    activity.calls.flatMap((call) =>
      call.label === null || call.node_id === null
        ? []
        : [[call.node_id, call.label] as const],
    ),
  );
  const callsOf = new Map<string, AudioCall[]>();
  for (const call of activity.calls) {
    if (call.run_id !== null) {
      callsOf.set(call.run_id, [...(callsOf.get(call.run_id) ?? []), call]);
    }
  }
  const threads: Thread[] = [];
  const byKey = new Map<string, Thread>();
  for (const run of activity.runs) {
    let thread = byKey.get(run.chat);
    if (!thread) {
      thread = {
        key: run.chat,
        session: null,
        title: activity.chat_names[run.chat] ?? firstLine(run.prompt),
        turns: [],
        sounds: [],
        live: null,
        latest: run.started,
      };
      threads.push(thread);
      byKey.set(run.chat, thread);
    }
    const events = activity.events.get(run.id) ?? [];
    const calls = callsOf.get(run.id) ?? [];
    const number = thread.turns.length + 1;
    const newSession = thread.session !== null && !run.request.resumed;
    const from = `${number}:${newSession}:${events.length}:${JSON.stringify(run)}:${JSON.stringify(calls)}`;
    let kept = made.get(run.id);
    if (kept?.from !== from) {
      kept = {
        from,
        turn: turnOf(run, events, calls, number, newSession, labels),
      };
      made.set(run.id, kept);
    }
    thread.turns.push(kept.turn);
    thread.sounds.push(
      ...calls.flatMap((call) => call.takes.flatMap((take) => take.files)),
    );
    thread.latest = run.last_event ?? run.started;
    // An agent that is only starting has no session yet, and is the one the conversation goes on with.
    if (run.agent_provider && (run.session_id !== null || kept.turn.live)) {
      thread.session = {
        provider: run.agent_provider,
        model: text(run.request.model),
      };
    }
    if (kept.turn.live) {
      thread.live = kept.turn;
    }
  }
  listed = { from: activity, threads };
  return threads;
}

/** The workspace's conversations, oldest first. */
export function useThreads(): Thread[] {
  return threadsOf(useActivity());
}

/** The conversation that made an audio file; none for one no agent of the workspace made. */
export function threadThatMade(threads: Thread[], name: string): Thread | null {
  return threads.find((thread) => thread.sounds.includes(name)) ?? null;
}

/** What a working turn does now, and which of its steps that is, counting from 1; null for making sounds. */
export type Work = { doing: string; target: string; step: number | null };

/** What a working turn does now: the step it is on, or else the sounds it is making. */
export function currentWork(turn: Turn): Work | null {
  const index = turn.steps.findLastIndex((step) => step.state === "running");
  if (index >= 0) {
    const { doing, target } = turn.steps[index];
    return { doing, target, step: index + 1 };
  }
  return turn.making.length > 0
    ? { doing: CREATED.doing, target: turn.making.join(", "), step: null }
    : null;
}

const listeners = new Set<() => void>();
// The blocks of steps, and the prompts of the sounds in a tab, that the person opened or closed, by their keys, kept
// while the view is open.
let opened: Record<string, boolean> = {};

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

const PROMPT = "prompt:";

/** What the prompt of the audio file `name`, along the bottom of its row in a tab, is opened and closed by. */
export function promptKey(name: string): string {
  return PROMPT + name;
}

/** What the person opened or closed, which keeps that until they change it again. */
export function useOpened(): Record<string, boolean> {
  return useSyncExternalStore(subscribe, () => opened);
}

export function toggleOpened(key: string, open: boolean) {
  opened = { ...opened, [key]: open };
  for (const listener of listeners) {
    listener();
  }
}

// The prompt of a sound stays open as the sound is renamed.
onRenamed((from, to) => {
  opened = Object.fromEntries(
    Object.entries(opened).map(([key, open]) => [
      key.startsWith(PROMPT)
        ? promptKey(movedPath(key.slice(PROMPT.length), from, to))
        : key,
      open,
    ]),
  );
  for (const listener of listeners) {
    listener();
  }
});

/** Forget the turns made and the blocks opened or closed, for a workspace shown next, whose runs are others. */
export function forgetThreads() {
  made.clear();
  listed = null;
  opened = {};
  for (const listener of listeners) {
    listener();
  }
}
