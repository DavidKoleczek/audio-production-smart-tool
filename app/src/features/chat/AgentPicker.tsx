import type { RefObject } from "react";

import { Button } from "@/components/ui/button";
import {
  Menu,
  MenuContent,
  MenuGroup,
  MenuGroupLabel,
  MenuRadioGroup,
  MenuRadioItem,
  MenuSeparator,
  MenuTrigger,
} from "@/components/ui/menu";
import { Select } from "@/components/ui/select";
import type { IntelligenceModels } from "@/connection/api";
import {
  effortLabel,
  providerLabel,
  type Agent,
  type SessionAgent,
} from "@/features/chat/agents";
import { updatePicks } from "@/features/chat/chat";
import { ParameterRow } from "@/features/chat/SoundParameters";
import { cn } from "@/lib/utils";

/** What a list of the models has for one, whose id is its agent provider's own. */
function valueOf(entry: Agent["entry"]): string {
  return `${entry.agent_provider}/${entry.id}`;
}

/** Pick the model that a list has as `value`, and return it. */
function pickModel(value: string): SessionAgent {
  const [provider, ...rest] = value.split("/");
  const model = rest.join("/");
  updatePicks({ agent_provider: provider, model });
  return { provider, model };
}

/**
 * The agent a message goes to, by its agent provider, and how hard it thinks. A session goes on only with the agent
 * provider it started on, so a model of another one starts a new session in the conversation.
 */
export function AgentPicker({
  agent,
  models,
  runsOn,
  onPick,
  returnFocus,
  disabled = false,
}: {
  /** Null when none can go on in the conversation in view, as before the models are read. */
  agent: Agent | null;
  models: IntelligenceModels | null;
  /** The agent provider the last session of the conversation in view runs on; null when it has none yet. */
  runsOn: string | null;
  onPick: (agent: SessionAgent) => void;
  /** What takes the focus once the menu closes. */
  returnFocus: RefObject<HTMLElement | null>;
  disabled?: boolean;
}) {
  const offered = models?.models ?? [];
  const providers = [...new Set(offered.map((model) => model.agent_provider))];
  const unavailable = disabled || offered.length === 0;
  return (
    <Menu key={unavailable ? "disabled" : "enabled"}>
      <MenuTrigger
        render={
          <Button
            size="sm"
            disabled={unavailable}
            aria-label="Agent and reasoning effort"
            // The sound's settings beside it give way first.
            className="max-w-3/5"
          />
        }
      >
        <span className="truncate">
          {agent?.entry.label ??
            (offered.length > 0 ? "Pick a model" : "No agent")}
        </span>
        {agent && (
          <span
            className={cn(unavailable ? "text-ink-faint" : "text-ink-muted")}
          >
            {effortLabel(agent.effort)}
          </span>
        )}
      </MenuTrigger>
      <MenuContent
        side="top"
        align="start"
        className="w-60"
        returnFocus={returnFocus}
      >
        <MenuRadioGroup
          value={agent ? valueOf(agent.entry) : ""}
          onValueChange={(value: string) => onPick(pickModel(value))}
        >
          {providers.map((provider) => (
            <MenuGroup key={provider}>
              <MenuGroupLabel>
                {providerLabel(provider)}
                {runsOn !== null && provider !== runsOn && ", in a new session"}
              </MenuGroupLabel>
              {offered
                .filter((model) => model.agent_provider === provider)
                .map((model) => (
                  <MenuRadioItem
                    key={model.id}
                    value={valueOf(model)}
                    closeOnClick
                  >
                    {model.label}
                  </MenuRadioItem>
                ))}
            </MenuGroup>
          ))}
        </MenuRadioGroup>
        {agent && (
          <>
            <MenuSeparator />
            <MenuGroup>
              <MenuGroupLabel>Reasoning effort</MenuGroupLabel>
              <MenuRadioGroup
                value={agent.effort}
                onValueChange={(value: string) =>
                  updatePicks({ reasoning_effort: value })
                }
              >
                {agent.entry.reasoning_efforts.map((effort) => (
                  <MenuRadioItem key={effort} value={effort} closeOnClick>
                    {effortLabel(effort)}
                  </MenuRadioItem>
                ))}
              </MenuRadioGroup>
            </MenuGroup>
          </>
        )}
      </MenuContent>
    </Menu>
  );
}

/** The agent and how hard it thinks, as rows of the form a new chat starts from. */
export function AgentRows({
  agent,
  models,
}: {
  /** Null when there is none, as before the models are read. */
  agent: Agent | null;
  models: IntelligenceModels | null;
}) {
  const offered = models?.models ?? [];
  return (
    <>
      <ParameterRow label="Agent">
        <Select
          label="Agent"
          value={agent ? valueOf(agent.entry) : ""}
          disabled={offered.length === 0}
          onChange={pickModel}
          items={offered.map((model) => ({
            value: valueOf(model),
            label: model.label,
            group: providerLabel(model.agent_provider),
          }))}
        />
      </ParameterRow>
      <ParameterRow label="Reasoning">
        <Select
          label="Reasoning effort"
          value={agent?.effort ?? ""}
          disabled={!agent}
          onChange={(reasoning_effort) => updatePicks({ reasoning_effort })}
          items={(agent?.entry.reasoning_efforts ?? []).map((effort) => ({
            value: effort,
            label: effortLabel(effort),
          }))}
        />
      </ParameterRow>
    </>
  );
}
