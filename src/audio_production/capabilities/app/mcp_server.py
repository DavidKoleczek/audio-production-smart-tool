"""The app's MCP server: the tool that opens the app, the tools its view calls, and the view as an MCP App resource."""

import asyncio
from collections.abc import Callable
import json
from pathlib import Path
import threading
import time
from typing import Any
import uuid

from mcp import MCPError
from mcp.server import Server, ServerRequestContext
from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID, client_supports_apps
from mcp.types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ElicitRequest,
    ElicitRequestURLParams,
    ElicitResult,
    InputRequiredResult,
    ListResourcesResult,
    ListResourceTemplatesResult,
    ListToolsResult,
    PaginatedRequestParams,
    ReadResourceRequestParams,
    ReadResourceResult,
    TextContent,
    TextResourceContents,
)

from audio_production.capabilities.app import uploads, windows_app
from audio_production.capabilities.app.resources import (
    clear_old_flacs,
    is_audio_resource,
    is_reference_resource,
    is_voice_preview_resource,
)
from audio_production.capabilities.app.server import App, serve_app, view
from audio_production.capabilities.app.showing import Showing
from audio_production.capabilities.app.tools import (
    AUDIO_FILE,
    OPEN_APP,
    REFERENCE_FILE,
    VIEW,
    VIEW_META,
    VIEW_URI,
    VOICE_PREVIEW,
)
from audio_production.capabilities.app.view_tools import VIEW_TOOLS
from audio_production.schemas import AudioProductionError

# The key `open_app` files its request to open the browser under, when the client answers by retrying the call.
OPEN_REQUEST = "open"
INSTRUCTIONS = (
    "Audio Production has an app where the user plays the audio in one workspace, the top-level directory of their "
    "project, whose .audio-production holds the audio. The user can switch workspaces in the app. Call `open_app` when "
    "they ask for it."
)
TOOLS = [OPEN_APP, *(each.tool for each in VIEW_TOOLS)]
VIEW_TOOLS_BY_NAME = {each.tool.name: each for each in VIEW_TOOLS}


class AppServer:
    """The app's MCP server, and the browser host page once it is open.

    Serve `server` over any MCP transport. Several at once share `showing`, so the browser host page reaches the
    same server the agent's session does.
    """

    def __init__(self, server_name: str, version: str, showing: Showing) -> None:
        self.showing = showing
        clear_old_flacs(time.time())
        uploads.clear_old(time.time())
        self._lock = threading.Lock()
        self._app: App | None = None
        # Whether the client was asked to open the app in the browser, so it is asked once a session.
        self._offered = False
        self.server = Server(
            server_name,
            version=version,
            instructions=INSTRUCTIONS,
            on_list_tools=self._list_tools,
            on_call_tool=self._call_tool_or_explain,
            on_list_resources=self._list_resources,
            on_list_resource_templates=self._list_resource_templates,
            on_read_resource=self._read_resource,
        )
        self.server.extensions[EXTENSION_ID] = {}

    @property
    def workspace(self) -> Path | None:
        """The workspace the app shows; None until one is picked."""
        return self.showing.workspace

    def open(self, port: int | None = None) -> App:
        """Serve the browser host page, unless it already is, and return it, taking the hotkeys and keeping its workspace
        as opened last."""
        with self._lock:
            if self._app is None:
                self._app = serve_app(self.server, port)
            app = self._app
        self.showing.hotkeys.start()
        self.showing.record()
        return app

    def wait(self, tell: Callable[[str], None]) -> None:
        """Return once whoever started this process has the app end, which only the Windows app does. `tell` prints a
        line for it."""
        if self.showing.windows_app is None:
            while True:
                time.sleep(1)
        windows_app.follow(
            windows_app.take_commands(),
            self.showing.recordings.any_going,
            lambda: self.showing.press("stop_recording"),
            tell,
        )

    def close(self) -> None:
        """Let go of the hotkeys, end and save the recordings going, and stop serving the browser host page, if it was
        opened."""
        self.showing.hotkeys.close()
        self.showing.recordings.stop_all()
        with self._lock:
            if self._app is not None:
                self._app.stop()
                self._app = None

    async def _list_tools(
        self, ctx: ServerRequestContext[Any], params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        # Tools only the view calls stay hidden from clients that would show them to the model.
        return ListToolsResult(tools=TOOLS if client_supports_apps(ctx) else [OPEN_APP])

    async def _list_resources(
        self, ctx: ServerRequestContext[Any], params: PaginatedRequestParams | None
    ) -> ListResourcesResult:
        return ListResourcesResult(resources=[VIEW] if client_supports_apps(ctx) else [])

    async def _list_resource_templates(
        self, ctx: ServerRequestContext[Any], params: PaginatedRequestParams | None
    ) -> ListResourceTemplatesResult:
        templates = [AUDIO_FILE, REFERENCE_FILE, VOICE_PREVIEW] if client_supports_apps(ctx) else []
        return ListResourceTemplatesResult(resource_templates=templates)

    async def _read_resource(
        self, ctx: ServerRequestContext[Any], params: ReadResourceRequestParams
    ) -> ReadResourceResult:
        # A read carries no arguments, so it is of the workspace shown as it arrives.
        current = self.showing.workspace
        try:
            if params.uri == VIEW_URI:
                contents = TextResourceContents(uri=VIEW_URI, mime_type=APP_MIME_TYPE, text=view(), _meta=VIEW_META)
                return ReadResourceResult(contents=[contents])
            if is_audio_resource(params.uri):
                content = await asyncio.to_thread(self.showing.audio_resource, params.uri, current)
                return ReadResourceResult(contents=[content])
            if is_reference_resource(params.uri):
                content = await asyncio.to_thread(self.showing.reference_resource, params.uri, current)
                return ReadResourceResult(contents=[content])
            if is_voice_preview_resource(params.uri):
                content = await asyncio.to_thread(self.showing.voice_preview_resource, params.uri)
                return ReadResourceResult(contents=[content])
        except AudioProductionError as error:
            raise MCPError(INVALID_PARAMS, str(error)) from None
        raise MCPError(
            INVALID_PARAMS,
            f"'{params.uri}' is not a resource of this server. It has {VIEW_URI}, each audio file for playing at "
            f"{AUDIO_FILE.uri_template}, each it offers to attach at {REFERENCE_FILE.uri_template}, and each voice "
            f"preview at {VOICE_PREVIEW.uri_template}.",
        )

    async def _call_tool_or_explain(
        self, ctx: ServerRequestContext[Any], params: CallToolRequestParams
    ) -> CallToolResult | InputRequiredResult:
        # A low-level handler's exception is a protocol error the model never reads, so a named failure is a result.
        try:
            return await self._call_tool(ctx, params)
        except AudioProductionError as error:
            # Which failure it was rides along, so the view can word it for the person rather than showing the
            # message, which names commands and arguments for an agent.
            return CallToolResult(
                content=[TextContent(type="text", text=str(error))],
                structured_content={"reason": error.reason},
                is_error=True,
            )

    async def _call_tool(
        self, ctx: ServerRequestContext[Any], params: CallToolRequestParams
    ) -> CallToolResult | InputRequiredResult:
        if params.name == OPEN_APP.name:
            return await self._open_app(ctx, params)
        view_tool = VIEW_TOOLS_BY_NAME.get(params.name)
        if view_tool is None:
            known = ", ".join(tool.name for tool in TOOLS)
            raise AudioProductionError(
                f"'{params.name}' is not a tool of this server. The tools are: {known}.", "no-such-tool"
            )
        result = await view_tool.call(self.showing, params.arguments or {})
        structured = result.model_dump(mode="json")
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(structured))], structured_content=structured
        )

    async def _open_app(
        self, ctx: ServerRequestContext[Any], params: CallToolRequestParams
    ) -> CallToolResult | InputRequiredResult:
        arguments = params.arguments or {}
        workspace = arguments.get("workspace")
        if workspace is not None:
            await asyncio.to_thread(self.showing.switch, Path(workspace))
        app = await asyncio.to_thread(self.open)
        embedded = client_supports_apps(ctx)
        answer = (params.input_responses or {}).get(OPEN_REQUEST)
        opened = isinstance(answer, ElicitResult) and answer.action == "accept"
        if not embedded and not self._offered and _takes_url_elicitation(ctx):
            self._offered = True
            message = "Open the Audio Production app."
            elicitation_id = str(uuid.uuid4())
            # Before protocol version 2026-07-28 the server asks mid-call. From it on, the server returns the question
            # and the client retries the call with the answer.
            if not ctx.session.can_send_request:
                request = ElicitRequestURLParams(message=message, url=app.url, elicitation_id=elicitation_id)
                return InputRequiredResult(input_requests={OPEN_REQUEST: ElicitRequest(params=request)})
            try:
                response = await ctx.session.elicit_url(message, app.url, elicitation_id)
            except MCPError:
                response = None
            opened = response is not None and response.action == "accept"
        if embedded:
            where = f"The app is shown to the user inline, and at {app.url} for a browser."
        elif opened:
            where = f"The user opened the app at {app.url}."
        else:
            where = f"Give the user this URL to open the app: {app.url}"
        shown = self.showing.workspace
        if shown is None:
            return _text(
                f"{where} It shows no workspace yet: the user picks one there, or call `open_app` again with "
                "`workspace`."
            )
        # The session's commands run in its own project, so they need the workspace named when the app shows another.
        elsewhere = shown != Path.cwd().resolve()
        commands = f' Pass `--workspace "{shown}"` to commands for its audio.' if elsewhere else ""
        return _text(f"{where} It shows the audio in the workspace {shown}.{commands}")


def _text(text: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)])


def _takes_url_elicitation(ctx: ServerRequestContext[Any]) -> bool:
    capabilities = ctx.session.client_capabilities
    return (
        capabilities is not None and capabilities.elicitation is not None and capabilities.elicitation.url is not None
    )
