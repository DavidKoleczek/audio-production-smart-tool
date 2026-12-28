"""Requests to ElevenLabs's API made with the API key: the key each needs, and why ElevenLabs refused one."""

from typing import NamedTuple
import urllib.error

from pydantic import BaseModel

from audio_production.schemas import AudioProductionError
from audio_production.shared import elevenlabs_key


class Refusal(NamedTuple):
    """Why ElevenLabs refused a request."""

    code: str | None  # ElevenLabs's own name for the reason, when it gave one
    why: str


class _Detail(BaseModel):
    message: str
    code: str | None = None


class _BadValue(BaseModel):
    loc: list[str | int]
    msg: str


class _Answer(BaseModel):
    detail: _Detail | list[_BadValue]


def require_key(what: str, access: str) -> str:
    """The active key, for `what`, which needs one that has `access`, as ElevenLabs names it."""
    key = elevenlabs_key.find()
    if key is None:
        raise AudioProductionError(
            f"{what} needs an ElevenLabs API key that has access to {access}. Create one at "
            f"{elevenlabs_key.CREATE_URL}, then set it in the {elevenlabs_key.VARIABLE} environment variable, or save it "
            "once in the app's settings or with `save_elevenlabs_api_key`.",
            "no-api-key",
        )
    return key


def refusal(error: urllib.error.HTTPError, key: str | None, access: str) -> Refusal:
    """Why ElevenLabs refused a request made with `key`, which needs one that has `access`. Never has the key in it."""
    code = None
    try:
        detail = _Answer.model_validate_json(error.read()).detail
        if isinstance(detail, _Detail):
            code, why = detail.code, detail.message
        else:
            why = " ".join(f"{'.'.join(str(part) for part in each.loc[1:])}: {each.msg}." for each in detail)
    except (OSError, ValueError):
        why = f"HTTP {error.code}."
    if key is not None:
        why = why.replace(key, "[key]")
        if error.code == 401:
            why += (
                f" Check that the key in {elevenlabs_key.VARIABLE}, or the saved key when that is not set, is right and "
                f"has access to {access}."
            )
    return Refusal(code, why)
