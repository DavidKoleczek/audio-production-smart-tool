import { useSyncExternalStore } from "react";

import {
  listAgentProviders,
  listAudioProviders,
  listIntelligenceModels,
  listSfxModels,
  type AgentProviders,
  type AppSfxPicks,
  type AudioProviderSignIn,
  type AudioProviders,
  type IntelligenceChoice,
  type IntelligenceModel,
  type IntelligenceModels,
  type SfxModels,
} from "@/connection/api";
import { describe } from "@/connection/errors";

// How long what the agent providers answered stands before they are asked again, since asking starts each one.
const FRESH_MS = 60_000;

const PROVIDERS: Record<string, string> = { codex: "Codex", claude: "Claude" };
const EFFORTS: Record<string, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  xhigh: "Extra high",
  max: "Max",
  ultra: "Ultra",
  persistent: "Persistent",
};

export function providerLabel(provider: string): string {
  return PROVIDERS[provider] ?? provider;
}

export function effortLabel(effort: string): string {
  return EFFORTS[effort] ?? effort;
}

type ReasoningEffort = IntelligenceChoice["reasoning_effort"];

/** What a request can be sent with: the models agents run on, and the models sounds are made with. */
type Offered = {
  /** Null until read. */
  models: IntelligenceModels | null;
  sfx: SfxModels | null;
  error: string | null;
};

/** Whether the agent providers can run, and whether each is signed in to the audio providers. */
type Standing = {
  /** Null until asked. */
  agents: AgentProviders | null;
  audio: AudioProviders | null;
  checking: boolean;
  error: string | null;
};

const listeners = new Set<() => void>();
let offered: Offered = { models: null, sfx: null, error: null };
let standing: Standing = {
  agents: null,
  audio: null,
  checking: false,
  error: null,
};
let asked = false;
let checked = 0;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function notify() {
  for (const listener of listeners) {
    listener();
  }
}

/** Read what a request can be sent with, once: it is the same in every workspace. */
export async function loadOffered(): Promise<void> {
  if (asked) {
    return;
  }
  asked = true;
  try {
    const [models, sfx] = await Promise.all([
      listIntelligenceModels(),
      listSfxModels(),
    ]);
    offered = { models, sfx, error: null };
  } catch (cause) {
    asked = false;
    offered = {
      ...offered,
      error: `Could not read the models. ${describe(cause)}`,
    };
  }
  notify();
}

export function useOffered(): Offered {
  return useSyncExternalStore(subscribe, () => offered);
}

/**
 * Ask each agent provider whether it can run and whether it is signed in to ElevenLabs. Asking starts each one's
 * runtime, so what they answered within the last minute stands unless `again`.
 */
export async function checkProviders(again = false): Promise<void> {
  if (standing.checking || (!again && Date.now() - checked < FRESH_MS)) {
    return;
  }
  checked = Date.now();
  standing = { ...standing, checking: true, error: null };
  notify();
  try {
    const [agents, audio] = await Promise.all([
      listAgentProviders(),
      listAudioProviders(),
    ]);
    standing = { agents, audio, checking: false, error: null };
  } catch (cause) {
    checked = 0;
    standing = {
      ...standing,
      checking: false,
      error: `Could not ask the agent providers. ${describe(cause)}`,
    };
  }
  notify();
}

export function useStanding(): Standing {
  return useSyncExternalStore(subscribe, () => standing);
}

/** Sound uses the Codex connection even when Claude directs the work. */
export function soundSignIn(
  audio: AudioProviders | null,
): AudioProviderSignIn | null {
  return (
    audio?.audio_providers.find((each) => each.audio_provider === "chatgpt")
      ?.agent_providers[0] ?? null
  );
}

/** Whether `provider` is signed in to ElevenLabs, as it last answered; null before it was asked. */
export function elevenLabsSignIn(
  audio: AudioProviders | null,
  provider: string,
): AudioProviderSignIn | null {
  return (
    audio?.audio_providers
      .find((each) => each.audio_provider === "elevenlabs")
      ?.agent_providers.find((each) => each.agent_provider === provider) ?? null
  );
}

/** The agent a message goes to: its model, and how hard it thinks. */
export type Agent = {
  entry: IntelligenceModel;
  effort: ReasoningEffort;
};

/** The agent provider a session of a conversation runs on, and the model, null for one that is not known. */
export type SessionAgent = { provider: string; model: string | null };

/**
 * The agent a request is sent to: the model picked last when it is still offered, else the default. A conversation
 * stays with the agent provider of `session` until the person picks another in it, so that limits the models to that
 * one's, and prefers its model. It thinks as hard as was picked last, or as its agent provider's default when the model
 * does not take that. Null when no model fits, as when no agent provider is installed.
 */
export function agentOf(
  picks: AppSfxPicks,
  {
    models,
    default: fallback,
    default_reasoning_efforts: usual,
  }: IntelligenceModels,
  session: SessionAgent | null,
): Agent | null {
  const usable = session
    ? models.filter((model) => model.agent_provider === session.provider)
    : models;
  const entry =
    usable.find(
      (model) =>
        model.id === picks.model &&
        (picks.agent_provider === null ||
          model.agent_provider === picks.agent_provider),
    ) ??
    usable.find((model) => model.id === session?.model) ??
    usable.find(
      (model) =>
        model.id === fallback.model &&
        model.agent_provider === fallback.agent_provider,
    ) ??
    usable[0];
  if (!entry) {
    return null;
  }
  const effort =
    entry.reasoning_efforts.find((each) => each === picks.reasoning_effort) ??
    usual[entry.agent_provider];
  return { entry, effort };
}

/** The agent provider of the agent picked last, null when it is not installed or none was picked. */
export function pickedProvider(
  picks: AppSfxPicks,
): IntelligenceModel["agent_provider"] | null {
  return (
    offered.models?.models.find(
      ({ agent_provider }) => agent_provider === picks.agent_provider,
    )?.agent_provider ?? null
  );
}

/** What a model is called, by its id; the id itself for one the tool does not list. */
export function modelLabel(
  models: IntelligenceModels | null,
  id: string,
): string {
  return models?.models.find((model) => model.id === id)?.label ?? id;
}
