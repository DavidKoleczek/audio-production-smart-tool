"""The workspace's flow in ElevenLabs as code works on it: the flow new sounds go on, and a node for each sound, laid
out in rows."""

import contextlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

from pydantic import ValidationError

from audio_production.capabilities.produce_sfx import calls, flows
from audio_production.capabilities.produce_sfx.calls import Position
from audio_production.capabilities.produce_sfx.store import Located
from audio_production.intelligence.interface import McpCall
from audio_production.schemas import SFX_MODELS, AudioProductionError, SfxFlow, SfxParameters

# The sounds are laid out in rows of this many, so the flow grows down and a row fits a window without scrolling across:
# a node is some 480 wide with its ports. It is about 240 tall with one take, and each more take adds about 60.
COLUMNS = 4
COLUMN_WIDTH = 520
ROW_HEIGHT = 520
# How far under the lowest node ElevenLabs puts a new one, at most. It leaves room for a tall node until the flow was
# opened in a browser, which measures the nodes.
ELEVENLABS_GAP = 700


class Sound(NamedTuple):
    """What a node makes a sound from."""

    prompt: str
    model: str
    parameters: SfxParameters


class Canvas(NamedTuple):
    """A flow, and the label of each sound effect node on it by the node's id."""

    flow: SfxFlow
    labels: dict[str, str]


async def opened(elevenlabs: McpCall, place: Located, new_flow: bool) -> Canvas:
    """The flow new sounds go on, made when there is none yet, when ElevenLabs no longer has it, or when `new_flow`."""
    kept = None if new_flow else flows.current(place.folder)
    if kept is not None:
        try:
            read = await elevenlabs("creative_get_flow", {"flow_id": kept.id})
        except AudioProductionError as error:
            if "not found" not in str(error):
                raise
        else:
            nodes = [node for node in calls.dicts(read.get("nodes")) if node.get("model_id") in SFX_MODELS]
            return Canvas(kept, {str(node.get("id")): str(node.get("label") or "") for node in nodes})
    name = flows.name_for(place.workspace, place.folder)
    made = await elevenlabs("creative_create_flow", {"name": name})
    return Canvas(flows.keep(place.folder, _id(made, "flow_id"), name, datetime.now(UTC)), {})


async def sound_of(elevenlabs: McpCall, canvas: Canvas, node_id: str) -> Sound:
    """What the node makes its sound from now, which the person can have changed in ElevenLabs."""
    node = await elevenlabs("creative_get_flow_node", {"flow_id": canvas.flow.id, "node_id": node_id})
    return Sound(
        prompt=str(node.get("prompt") or ""),
        model=str(node.get("model_id") or SFX_MODELS[0]),
        parameters=_parameters(node.get("model_parameters")),
    )


async def change(elevenlabs: McpCall, canvas: Canvas, node_id: str, label: str, sound: Sound) -> None:
    """Make the node one for `sound`, labeled `label`. It keeps its takes."""
    arguments: dict[str, Any] = {
        "flow_id": canvas.flow.id,
        "node_id": node_id,
        "label": label,
        "prompt": sound.prompt,
        "model_id": sound.model,
        # ElevenLabs puts these in place of all the node has, so one left out goes back to its default.
        "model_parameters": sound.parameters.model_dump(exclude_none=True),
    }
    await elevenlabs("creative_update_node", arguments)


async def add(elevenlabs: McpCall, folder: Path, canvas: Canvas, label: str, sound: Sound) -> tuple[str, SfxParameters]:
    """Add a node for the sound in the next place on the flow, and return its id and the parameters it has, with
    ElevenLabs's defaults for those the sound leaves out."""
    arguments: dict[str, Any] = {
        "flow_id": canvas.flow.id,
        "node_type": "sfx",
        "model_id": sound.model,
        "prompt": sound.prompt,
        "label": label,
        "model_parameters": sound.parameters.model_dump(exclude_none=True),
    }
    added = await elevenlabs("creative_add_flow_node", arguments)
    node_id = _id(added, "node_ids")
    made = next(iter(calls.dicts(added.get("created_nodes"))), {})
    parameters = _parameters(made["model_parameters"]) if "model_parameters" in made else sound.parameters
    try:
        given = Position.model_validate({"flow_id": canvas.flow.id, **(made.get("position") or {})})
    except ValidationError:
        return node_id, parameters
    kept = calls.load(folder).positions
    place = next_place([position for each, position in kept.items() if each in canvas.labels], given)
    if place != given:
        copy = await _copied(elevenlabs, node_id, label, given, place)
        node_id, place = (copy, place) if copy is not None else (node_id, given)
    calls.placed(folder, node_id, place)
    return node_id, parameters


def next_place(placed: list[Position], given: Position) -> Position:
    """Where a new node goes, for the nodes `placed` before it and the place ElevenLabs has `given` it: at the end of
    the last row, or at the start of a row under it.

    ElevenLabs puts a new node under every other. When that is further under the last row than it leaves under its
    lowest node, a node the person moved or added is lower than the row, and the new one stays where it is.
    """
    if not placed:
        return given
    row_y = max(position.y for position in placed)
    if not 0 < given.y - row_y <= ELEVENLABS_GAP:
        return given
    row = [position.x for position in placed if position.y == row_y]
    if len(row) < COLUMNS:
        return given.model_copy(update={"x": max(row) + COLUMN_WIDTH, "y": row_y})
    return given.model_copy(update={"x": min(row), "y": min(given.y, row_y + ROW_HEIGHT)})


async def _copied(elevenlabs: McpCall, node_id: str, label: str, at: Position, to: Position) -> str | None:
    """Move the node by copying it and deleting it, since ElevenLabs takes a position only for a copy. Returns the
    copy's id, or None when it cannot be copied, as where a node is never keeps its sound from being made."""
    arguments: dict[str, Any] = {
        "flow_id": at.flow_id,
        "node_ids": [node_id],
        "offset_x": to.x - at.x,
        "offset_y": to.y - at.y,
        "labels": {node_id: label},
    }
    try:
        copy = _id(await elevenlabs("creative_duplicate_flow_nodes", arguments), "node_ids")
    except AudioProductionError:
        return None
    with contextlib.suppress(AudioProductionError):
        await elevenlabs("creative_delete_flow_nodes", {"flow_id": at.flow_id, "node_ids": [node_id]})
    return copy


def _id(result: dict[str, Any], key: str) -> str:
    """The id ElevenLabs answered under `key`, the first when it is a list."""
    value = result.get(key)
    if isinstance(value, list) and value:
        value = value[0]
    if not isinstance(value, str):
        raise AudioProductionError(
            f"ElevenLabs answered without {key}, so its MCP server has changed. Update audio-production.",
            "mcp-call-failed",
        )
    return value


def _parameters(given: object) -> SfxParameters:
    """The parameters among `given` that a sound effect has, leaving out any that do not fit."""
    if not isinstance(given, dict):
        return SfxParameters()
    kept: dict[str, Any] = {}
    for name in SfxParameters.model_fields:
        try:
            SfxParameters(**{name: given.get(name)})
        except ValidationError:
            continue
        kept[name] = given.get(name)
    return SfxParameters(**kept)
