"""What the app's MCP server offers beside the tools its view calls: the tool that opens the app, and the view."""

from typing import Any

from mcp.server.apps import APP_MIME_TYPE
from mcp.types import Resource, ResourceTemplate, Tool

VIEW_URI = "ui://audio-production/app"
AUDIO_FILE_PREFIX = "audio-production://audio/"
REFERENCE_PREFIX = "audio-production://reference/"
VOICE_PREVIEW_PREFIX = "audio-production://voice/"
APP_ONLY = {"ui": {"resourceUri": VIEW_URI, "visibility": ["app"]}}
# What each view tool that works in the app's workspace takes, so a call sent as the app switched is refused rather
# than made in the other workspace.
SHOWN: dict[str, Any] = {
    "workspace": {
        "type": "string",
        "description": "The workspace the view shows, as `read_app_workspaces` returns it; a call for another fails "
        "with reason `workspace-changed`",
    }
}
OPEN_APP = Tool(
    name="open_app",
    description="Show the Audio Production app, where the user plays the audio in a workspace, and return its browser "
    "URL. Hosts that render MCP Apps show it inline. Opening it again returns the same URL.",
    input_schema={
        "type": "object",
        "properties": {
            "workspace": {
                "type": "string",
                "description": "The top-level directory of the user's project, whose .audio-production holds the audio "
                "to show, absolute or relative to where this server started. Omit it to keep the one the app shows, "
                "which the user can switch in the app.",
            },
        },
    },
    _meta={"ui": {"resourceUri": VIEW_URI}},
)
VIEW = Resource(uri=VIEW_URI, name="Audio Production app", mime_type=APP_MIME_TYPE)
# What the view needs past the spec's restrictive default, sent with its HTML: it plays the audio it reads from a
# Blob's object URL, as the MCP Apps video-resource-server example plays video.
VIEW_META = {"ui": {"csp": {"resourceDomains": ["blob:"]}}}
AUDIO_FILE = ResourceTemplate(
    name="Audio file",
    uri_template=f"{AUDIO_FILE_PREFIX}{{+name}}{{?offset,track}}",
    description="An audio file for playing, as base64, for the app's view: the file itself, or a FLAC made from it "
    "when a browser does not play its format. With `track`, a program in the file's `tracks`, it is what that program "
    "played in the recording. A read returns one part of it, from `offset` in bytes, with the size "
    "of the whole as `size` in `_meta`.",
)
REFERENCE_FILE = ResourceTemplate(
    name="Reference",
    uri_template=f"{REFERENCE_PREFIX}{{path}}{{?offset}}",
    description="An audio file the app offers to attach to a message, by its absolute path, for playing as an audio file "
    "of the workspace is.",
)
VOICE_PREVIEW = ResourceTemplate(
    name="Voice preview",
    uri_template=f"{VOICE_PREVIEW_PREFIX}{{id}}{{?offset}}",
    description="The preview clip of one of the user's ElevenLabs voices, by its ID, for playing in the app's view.",
)
