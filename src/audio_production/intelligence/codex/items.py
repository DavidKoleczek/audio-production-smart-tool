"""What Codex reports of a turn: its notifications, and the items that are a call to a tool, read into what the events
say of them."""

from datetime import UTC, datetime
from typing import Any

from openai_codex.models import Notification, UnknownNotification

# The items that are a call to a tool, rather than words, reasoning, or the turn's own bookkeeping.
TOOL_ITEMS = frozenset(
    {
        "commandExecution",
        "fileChange",
        "imageView",
        "webSearch",
        "mcpToolCall",
        "dynamicToolCall",
        "collabAgentToolCall",
        "imageGeneration",
    }
)
# The items whose tool is named by the call rather than by the item.
NAMED_BY_TOOL = frozenset({"mcpToolCall", "dynamicToolCall", "collabAgentToolCall"})
# What a call's item carries beside what the agent called it with.
CALL_RESULT_FIELDS = frozenset(
    {
        "id",
        "type",
        "status",
        "aggregatedOutput",
        "exitCode",
        "durationMs",
        "processId",
        "source",
        "result",
        "results",
        "error",
        "contentItems",
        "success",
        "agentsStates",
    }
)
FAILED_STATUSES = ("failed", "declined")


def as_data(notification: Notification) -> dict[str, Any]:
    """The notification's payload as Codex gave it, in JSON's types and names."""
    payload = notification.payload
    if isinstance(payload, UnknownNotification):
        return dict(payload.params)
    # Some of the SDK's defaults are plain strings where it declares enums; they serialize right, but warn.
    return payload.model_dump(mode="json", by_alias=True, exclude_none=True, warnings=False)


def time_of(data: dict[str, Any]) -> datetime | None:
    milliseconds = data.get("completedAtMs", data.get("startedAtMs"))
    return datetime.fromtimestamp(milliseconds / 1000, UTC) if isinstance(milliseconds, int) else None


def called(item: dict[str, Any]) -> dict[str, str]:
    """The MCP server a call went to, or the sub-agents a collab tool call speaks to, by their thread ids."""
    match item.get("type"):
        case "mcpToolCall" if isinstance(item.get("server"), str):
            return {"server": item["server"]}
        case "collabAgentToolCall":
            receivers = [receiver for receiver in item.get("receiverThreadIds") or [] if isinstance(receiver, str)]
            return {"agent_id": ", ".join(receivers)} if receivers else {}
    return {}


def tool_name(item: dict[str, Any]) -> str:
    kind = str(item.get("type", ""))
    return str(item.get("tool") or kind) if kind in NAMED_BY_TOOL else kind


def tool_input(item: dict[str, Any]) -> dict[str, Any]:
    """What the agent called the tool with."""
    match item.get("type"):
        case "commandExecution":
            return {"command": _command(item), "cwd": item.get("cwd")}
        case "mcpToolCall" | "dynamicToolCall":
            arguments = item.get("arguments")
            return arguments if isinstance(arguments, dict) else {"arguments": arguments}
    return {key: value for key, value in item.items() if key not in CALL_RESULT_FIELDS}


def tool_output(item: dict[str, Any]) -> str:
    """What came back, as text with any images and audio left out."""
    match item.get("type"):
        case "commandExecution":
            return str(item.get("aggregatedOutput") or "")
        case "mcpToolCall":
            error = item.get("error")
            if isinstance(error, dict):
                return str(error.get("message", ""))
            result = item.get("result")
            return text_of(result.get("content") if isinstance(result, dict) else None)
        case "dynamicToolCall":
            return text_of(item.get("contentItems"))
    return ""


def has_failed(item: dict[str, Any]) -> bool:
    exit_code = item.get("exitCode")
    return (
        item.get("status") in FAILED_STATUSES
        or (isinstance(exit_code, int) and exit_code != 0)
        or isinstance(item.get("error"), dict)
        or item.get("success") is False
    )


def why_failed(item: dict[str, Any], output: str) -> str:
    """Why the call failed, in the tool's own words where it gave any."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if lines:
        # A command prints its error last, after whatever it printed on the way.
        return lines[-1] if item.get("type") == "commandExecution" else lines[0]
    exit_code = item.get("exitCode")
    return f"Exited with code {exit_code}" if isinstance(exit_code, int) else f"The call ended {item.get('status')}."


def text_of(content: Any) -> str:
    if not isinstance(content, list):
        return ""
    return "\n".join(part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str))


def _command(item: dict[str, Any]) -> str:
    """The command as the agent wrote it, without the shell Codex wraps it in."""
    actions = [
        action["command"]
        for action in item.get("commandActions") or []
        if isinstance(action, dict) and isinstance(action.get("command"), str)
    ]
    return " && ".join(actions) if actions else str(item.get("command", ""))
