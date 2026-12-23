"""What every capability that runs an agent does with a request before it starts: check what it was given."""

from typing import Any

from pydantic import BaseModel, ValidationError

from audio_production.schemas import AudioProductionError


def validated[Request: BaseModel](request_type: type[Request], **fields: Any) -> Request:
    """A `request_type` made from `fields`, raising AudioProductionError naming the first field that does not fit."""
    try:
        return request_type(**fields)
    except ValidationError as error:
        problem = error.errors()[0]
        where = ".".join(str(part) for part in problem["loc"])
        raise invalid(f"{where}: {problem['msg']}.") from None


def invalid(message: str) -> AudioProductionError:
    return AudioProductionError(message, "invalid-request")
