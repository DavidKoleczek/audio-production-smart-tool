"""What an intelligence implementation is asked to do, what it reports while it works, and what it answers with."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from audio_production.schemas import ReasoningEffort

# How a steering message lands: in the current turn, or when the agent next reads input.
Steering = Literal["mid-turn", "queued"]
AgentEventKind = Literal["message", "reasoning_started", "reasoning", "tool_call", "tool_result", "usage", "terminal"]
# Both agent providers name MCP servers in their config and in what they call a server's tools by this.
MCP_SERVER_NAME_PATTERN = r"^[A-Za-z0-9_-]+$"


class McpServer(BaseModel):
    """An MCP server the agent gets beside its own tools: a remote one, which the agent provider signs in to, or a
    local one it starts."""

    name: str = Field(
        pattern=MCP_SERVER_NAME_PATTERN,
        description="What the agent provider calls the server; it keeps a remote server's sign-in under this and the URL",
    )
    url: str | None = Field(default=None, description="A remote server's streamable HTTP address")
    command: list[str] = Field(
        default_factory=list, description="A local server's program and its arguments, which serves over stdio"
    )
    disabled_tools: list[str] = Field(default_factory=list, description="Tools of the server the agent does not get")

    @model_validator(mode="after")
    def _one_transport(self) -> Self:
        if (self.url is None) == (not self.command):
            raise ValueError("An MCP server has either a url or a command, not both or neither.")
        return self


class AgentRequest(BaseModel):
    """One agent run: a prompt, a model, and the workspace it works in."""

    prompt: str
    model: str
    reasoning_effort: ReasoningEffort
    workspace: Path = Field(description="Where the agent works, reading, writing, and running things as the caller can")
    timeout_seconds: float | None = Field(gt=0, description="None for no limit")
    resume: str | None = Field(
        default=None,
        description="The session_id of an earlier result to continue in, so the agent keeps what it learned; None starts fresh",
    )
    session_directory: Path | None = Field(
        default=None,
        description="Where the session is also kept, so it can be read and resumed from there; None keeps it only "
        "where the agent provider keeps its sessions",
    )
    skill_directories: list[Path] = Field(
        default_factory=list, description="Directories of Agent Skills, a folder holding a SKILL.md each, it may use"
    )
    path_directories: list[Path] = Field(
        default_factory=list,
        description="Directories put first on the PATH of the agent's own processes, so it runs what they hold by name",
    )
    environment: dict[str, str] = Field(
        default_factory=dict, description="Variables set for the agent's own processes, over this process's"
    )
    mcp_servers: list[McpServer] = Field(
        default_factory=list,
        description="MCP servers the agent gets beside its own tools and any the person set up for the agent "
        "provider. Each is connected before the prompt is sent, and a run whose server is not signed in does not "
        "start.",
    )
    denied_mcp_servers: list[McpServer] = Field(
        default_factory=list,
        description="MCP servers whose tools the agent does not get, also when the person set one of the name up",
    )


class AgentEvent(BaseModel):
    """One thing the agent did, in the same shape for every agent provider; `terminal` comes last, once.

    `reasoning` ends the reasoning that `reasoning_started` began, and its text is the agent's own summary of it, empty
    when it gave none.

    A call to a tool of one of the request's MCP servers names the server in `data["server"]` and the tool by its own
    name in `data["tool_name"]`.
    """

    time: datetime = Field(default_factory=lambda: datetime.now(UTC))
    kind: AgentEventKind
    text: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class AgentResult(BaseModel):
    """The run's outcome; in-flight agent failures set `error` instead of raising."""

    text: str = Field(default="", description="The agent's final message")
    error: str | None = None
    cancelled: bool = Field(default=False, description="Whether the run ended because it was cancelled")
    session_id: str | None = Field(
        default=None, description="Identifies this run's session so a later request can resume it"
    )
