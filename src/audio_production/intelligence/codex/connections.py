"""What code asks of Codex without an agent: how it is signed in, and the tools of an MCP server or a ChatGPT
connector."""

import asyncio
from collections.abc import AsyncGenerator
from concurrent.futures import ThreadPoolExecutor
import contextlib
import subprocess
from typing import Any

from codex_cli_bin import bundled_codex_path
from openai_codex import ApprovalMode, AsyncCodex, CodexConfig, Sandbox
from openai_codex.generated.v2_all import (
    ListMcpServerStatusResponse,
    McpAuthStatus,
    McpServerConnectionStatus,
    McpServerStatus,
    McpServerToolCallResponse,
)
from openai_codex.types import GetAccountResponse

from audio_production.intelligence.codex.items import text_of
from audio_production.intelligence.codex.setup import TELEMETRY_OFF, server_overrides
from audio_production.intelligence.interface import McpCall, mcp_answer, not_signed_in, state_directory
from audio_production.intelligence.schemas import McpServer
from audio_production.schemas import AudioProductionError

SIGN_IN_DOCUMENTATION = "https://developers.openai.com/codex/auth"
# How each kind of account Codex reports makes requests; a ChatGPT account's email is left out.
ACCOUNT_KINDS = {"chatgpt": "ChatGPT", "apiKey": "API key", "amazonBedrock": "Amazon Bedrock", "gcp": "Google Cloud"}
MCP_STATUS_METHOD = "mcpServerStatus/list"
MCP_CALL_METHOD = "mcpServer/tool/call"
MCP_CALL_SECONDS = 60
# How long a run waits for its MCP servers to connect before its first turn, and how often it asks. A remote server
# connects in two or three seconds.
MCP_STARTUP_SECONDS = 60
MCP_POLL_SECONDS = 0.25
MCP_WAITING = (None, McpServerConnectionStatus.not_started, McpServerConnectionStatus.starting)


def signed_in_with() -> str:
    """How Codex is signed in, such as with ChatGPT; raises naming how to sign in when it is not, or why it did not
    start."""
    try:
        # In a thread of its own, since a caller in an event loop cannot run another in its own thread.
        with ThreadPoolExecutor(max_workers=1) as executor:
            account = executor.submit(asyncio.run, _account()).result()
    except Exception as error:  # whatever stops the runtime from starting, the remedy is the same
        raise unavailable(error) from None
    how = account_sign_in(account)
    if how is None:
        raise AudioProductionError(
            "Codex is not signed in. Install the Codex CLI and run `codex login`, with ChatGPT or an API key as "
            f"{SIGN_IN_DOCUMENTATION} describes."
        )
    return how


def account_sign_in(account: GetAccountResponse) -> str | None:
    """How the account Codex reports makes requests, or None when it cannot."""
    if account.account is None:
        # A model provider configured in config.toml in place of OpenAI's needs no sign-in.
        return None if account.requires_openai_auth else "Model provider in config.toml"
    kind = account.account.root.type
    return ACCOUNT_KINDS.get(kind, kind)


def mcp_signed_in(server: McpServer) -> bool:
    """Whether Codex has a sign-in for the remote MCP server, kept by its name and URL."""
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            status = executor.submit(asyncio.run, _server_status(server)).result()
    except Exception as error:
        raise unavailable(error) from None
    return status is not None and status.auth_status != McpAuthStatus.not_logged_in


def sign_in_to_mcp(server: McpServer) -> None:
    """Sign Codex in to the remote MCP server, in this process's terminal and the person's browser. It changes nothing
    in the person's config."""
    overrides = (*TELEMETRY_OFF, f"mcp_servers.{server.name}.url={server.url}")
    options = [part for override in overrides for part in ("-c", override)]
    subprocess.run([bundled_codex_path(), *options, "mcp", "login", server.name], check=False)


@contextlib.asynccontextmanager
async def mcp_connection(server: McpServer) -> AsyncGenerator[McpCall]:
    """The MCP server's tools, for code to call through a Codex runtime of its own, where no turn runs."""
    directory = state_directory("codex")
    directory.mkdir(parents=True, exist_ok=True)
    async with contextlib.AsyncExitStack() as stack:
        try:
            config = CodexConfig(config_overrides=TELEMETRY_OFF + server_overrides([server]))
            codex = await stack.enter_async_context(AsyncCodex(config))
            # Codex connects to MCP servers for a thread. This one is kept nowhere, and trusted for the reason a run's is.
            thread = await codex.thread_start(
                cwd=str(directory),
                ephemeral=True,
                config={"projects": {str(directory): {"trust_level": "trusted"}}},
            )
        except Exception as error:
            raise unavailable(error) from error
        await connected(codex, server, thread.id)

        async def call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
            params: dict[str, Any] = {
                "server": server.name,
                "threadId": thread.id,
                "tool": tool,
                "arguments": arguments,
            }
            try:
                async with asyncio.timeout(MCP_CALL_SECONDS):
                    # The SDK has no method for it, so it goes through the client the SDK keeps.
                    response = await codex._client.request(
                        MCP_CALL_METHOD, params, response_model=McpServerToolCallResponse
                    )
            except Exception as error:
                return mcp_answer(server, tool, f"{type(error).__name__}: {error}", failed=True)
            return mcp_answer(server, tool, text_of(response.content), failed=response.is_error is True)

        yield call


@contextlib.asynccontextmanager
async def app_connection(connector: str, tools: frozenset[str], setup: str) -> AsyncGenerator[McpCall]:
    """Call a ChatGPT connector through an ephemeral thread, keeping non-text MCP content intact."""
    directory = state_directory("codex")
    directory.mkdir(parents=True, exist_ok=True)
    config = CodexConfig(
        config_overrides=(*TELEMETRY_OFF, 'model_provider="openai"', "features.apps=true", "features.memories=false"),
        env={"OPENAI_API_KEY": "", "CODEX_API_KEY": ""},
        cwd=str(directory),
    )
    server = "codex_apps"
    async with contextlib.AsyncExitStack() as stack:
        try:
            async with asyncio.timeout(MCP_STARTUP_SECONDS):
                codex = await stack.enter_async_context(AsyncCodex(config))
                account = (await codex.account()).account
                if account is None or account.root.type != "chatgpt":
                    raise AudioProductionError(setup, "mcp-not-signed-in")
                thread = await codex.thread_start(
                    cwd=str(directory), ephemeral=True, sandbox=Sandbox.read_only, approval_mode=ApprovalMode.deny_all
                )
                while (status := await mcp_status(codex, server, thread.id, connector)) is None or (
                    status.runtime_status in MCP_WAITING
                ):
                    await asyncio.sleep(MCP_POLL_SECONDS)
                if status.runtime_status != McpServerConnectionStatus.connected or not tools.issubset(
                    tool.name for tool in status.tools.values()
                ):
                    raise AudioProductionError(setup, "mcp-not-connected")
        except AudioProductionError:
            raise
        except Exception as error:
            raise AudioProductionError(
                f"Codex could not connect to {connector} ({type(error).__name__}). {setup}", "mcp-not-connected"
            ) from None

        async def call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
            if tool not in tools:
                raise AudioProductionError(f"Unknown tool for {connector}: {tool}.", "invalid-request")
            try:
                response = await codex._client.request(
                    MCP_CALL_METHOD,
                    {"server": server, "threadId": thread.id, "tool": tool, "arguments": arguments},
                    response_model=McpServerToolCallResponse,
                )
            except Exception as error:
                # An exception can include a private download URL or task ID.
                raise AudioProductionError(
                    f"Codex did not confirm the result of {tool} ({type(error).__name__}).", "mcp-call-failed"
                ) from None
            return response.model_dump(by_alias=True, exclude_none=True)

        yield call


async def connected(codex: AsyncCodex, server: McpServer, thread_id: str) -> None:
    """Wait until the thread's MCP server is connected, since a turn that starts sooner goes without its tools; raise
    naming what to do when it will not connect."""
    try:
        async with asyncio.timeout(MCP_STARTUP_SECONDS):
            while (status := await mcp_status(codex, server.name, thread_id)) is None or (
                status.runtime_status in MCP_WAITING
            ):
                await asyncio.sleep(MCP_POLL_SECONDS)
    except TimeoutError:
        raise AudioProductionError(
            f"The MCP server {server.name} did not connect within {MCP_STARTUP_SECONDS} seconds. Try again, and check "
            "the network when it happens again.",
            "mcp-not-connected",
        ) from None
    match status.runtime_status:
        case McpServerConnectionStatus.connected:
            return
        case McpServerConnectionStatus.authentication_required:
            raise not_signed_in("codex", server)
        case runtime:
            raise AudioProductionError(
                f"The MCP server {server.name} did not connect ({runtime.value}): "
                f"{status.tools_error or 'Codex gave no reason.'}",
                "mcp-not-connected",
            )


async def mcp_status(
    codex: AsyncCodex, name: str, thread_id: str | None = None, connector_id: str | None = None
) -> McpServerStatus | None:
    """The named MCP server as Codex reports it, for the thread when one is named; None before Codex knows of it.

    The SDK has no method for it, so it goes through the client the SDK keeps.
    """
    params: dict[str, Any] = {"serverName": name, "detail": "toolsAndAuthOnly"}
    if thread_id is not None:
        params["threadId"] = thread_id
    if connector_id is not None:
        params["connectorId"] = connector_id
    response = await codex._client.request(MCP_STATUS_METHOD, params, response_model=ListMcpServerStatusResponse)
    return next((status for status in response.data if status.name == name), None)


def unavailable(error: Exception) -> AudioProductionError:
    return AudioProductionError(
        f"The Codex runtime did not start: {type(error).__name__}: {error} Check that ~/.codex/config.toml is valid, "
        "and reinstall audio-production with the [codex] extra, which brings the runtime."
    )


async def _account() -> GetAccountResponse:
    async with AsyncCodex(CodexConfig(config_overrides=TELEMETRY_OFF)) as codex:
        return await codex.account()


async def _server_status(server: McpServer) -> McpServerStatus | None:
    async with AsyncCodex(CodexConfig(config_overrides=TELEMETRY_OFF + server_overrides([server]))) as codex:
        return await mcp_status(codex, server.name)
