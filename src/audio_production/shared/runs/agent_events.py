"""How a run reports what its agent does: the progress it shows, and the usage it adds up."""

from typing import Any

from audio_production.intelligence.schemas import AgentEvent
from audio_production.schemas import RunUsage

# How much of a tool call a run's progress shows; its event's data has the call in full.
SHOWN_CALL_CHARACTERS = 200


def shown(event: AgentEvent) -> str:
    """What a run's progress shows of an agent event: what it said, and the tools it called."""
    match event.kind:
        case "message":
            return event.text
        case "tool_call":
            line = " ".join(event.text.split())
            return line if len(line) <= SHOWN_CALL_CHARACTERS else line[: SHOWN_CALL_CHARACTERS - 3] + "..."
    return ""


def added(usage: RunUsage | None, data: dict[str, Any]) -> RunUsage:
    """The run's usage with one more model call's added, its cost known only when the agent provider gives it."""
    total = usage or RunUsage()
    cost = (data.get("cost") or {}).get("USD")
    return RunUsage(
        input_tokens=total.input_tokens + (data.get("input_tokens") or 0),
        output_tokens=total.output_tokens + (data.get("output_tokens") or 0),
        cost=(total.cost or 0) + cost if cost is not None else total.cost,
    )
