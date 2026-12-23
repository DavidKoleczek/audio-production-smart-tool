"""The ElevenLabs flows a workspace's sound effects are made on, kept in flows.json. The last one kept is the one new
sounds go on."""

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from audio_production.schemas import SfxFlow
from audio_production.shared.files import locked, read_atomically, write_atomically

FLOWS = "flows.json"
FLOW_URL = "https://elevenlabs.io/app/flows/{flow_id}"
NODE_URL = FLOW_URL + "?node={node_id}"
# A flow is named after its workspace's folder, so the person finds it among their flows in ElevenLabs.
NAME = "{workspace} (Audio Production)"


class Flows(BaseModel):
    """flows.json: every flow made for the workspace, oldest first."""

    flows: list[SfxFlow] = Field(default_factory=list)
    leave: bool = Field(default=False, description="Whether the next sound makes a new flow, as the person asked")


def current(folder: Path) -> SfxFlow | None:
    """The flow new sounds go on, or None when the next sound makes one."""
    kept = _load(folder)
    return kept.flows[-1] if kept.flows and not kept.leave else None


def leave(folder: Path) -> None:
    """Leave the flow new sounds go on, so the next sound makes a new one."""
    path = folder / FLOWS
    with locked(path):
        write_atomically(path, _load(folder).model_copy(update={"leave": True}).model_dump_json(indent=2))


def keep(folder: Path, flow_id: str, name: str, created: datetime) -> SfxFlow:
    """Keep the flow as the one new sounds go on."""
    flow = SfxFlow(id=flow_id, name=name, url=FLOW_URL.format(flow_id=flow_id), created=created)
    path = folder / FLOWS
    with locked(path):
        flows = [each for each in _load(folder).flows if each.id != flow_id]
        write_atomically(path, Flows(flows=[*flows, flow]).model_dump_json(indent=2))
    return flow


def name_for(workspace: Path, folder: Path) -> str:
    """What the workspace's next flow is called: after its folder, numbered from the second on."""
    name = NAME.format(workspace=workspace.name)
    made = len(_load(folder).flows)
    return f"{name} {made + 1}" if made else name


def node_url(flow_id: str, node_id: str) -> str:
    return NODE_URL.format(flow_id=flow_id, node_id=node_id)


def _load(folder: Path) -> Flows:
    try:
        return Flows.model_validate_json(read_atomically(folder / FLOWS))
    except (OSError, ValueError):
        return Flows()
