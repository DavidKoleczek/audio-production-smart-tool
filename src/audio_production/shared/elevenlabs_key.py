"""ElevenLabs API key lookup and OS credential store persistence."""

import os

from audio_production.core.skill import DISTRIBUTION
from audio_production.schemas import AudioProductionError, ElevenLabsKeyStatus

VARIABLE = "ELEVENLABS_API_KEY"
CREATE_URL = "https://elevenlabs.io/app/developers/api-keys"
# What the saved key is filed under in the credential store, beside the tool's name.
ENTRY = "elevenlabs-api-key"
NO_STORE = (
    f"This machine has no credential store the tool can keep the key in. Set the key in the {VARIABLE} environment "
    "variable instead."
)


def find() -> str | None:
    """Return the active key from the environment or OS credential store."""
    return _environment() or _saved()


def status() -> ElevenLabsKeyStatus:
    """Return the active key source without exposing the key."""
    saved = _saved() is not None
    return ElevenLabsKeyStatus(source="environment" if _environment() else "saved" if saved else None, saved=saved)


def save(key: str) -> None:
    """Save `key` to the OS credential store, replacing any existing entry."""
    key = key.strip()
    if not key or any(character.isspace() for character in key):
        raise AudioProductionError(
            f"That is not an API key: a key is one run of characters with no spaces. Copy it again from {CREATE_URL}.",
            "bad-key",
        )
    # Deferred, since finding the platform's store as it is imported would slow every command.
    import keyring
    from keyring.errors import KeyringError

    try:
        keyring.set_password(DISTRIBUTION, ENTRY, key)
        # A store that takes a key without keeping it would leave the person thinking it was saved.
        kept = keyring.get_password(DISTRIBUTION, ENTRY) == key
    except KeyringError:
        kept = False
    if not kept:
        raise AudioProductionError(NO_STORE, "no-credential-store")


def clear() -> None:
    """Delete the saved key from the OS credential store, if present."""
    import keyring
    from keyring.errors import KeyringError

    try:
        if keyring.get_password(DISTRIBUTION, ENTRY) is not None:
            keyring.delete_password(DISTRIBUTION, ENTRY)
    except KeyringError as error:
        raise AudioProductionError(
            f"The saved key could not be removed from the credential store: {error}. Remove the entry "
            f"{DISTRIBUTION!r} there by hand."
        ) from None


def _environment() -> str | None:
    return os.environ.get(VARIABLE, "").strip() or None


def _saved() -> str | None:
    import keyring
    from keyring.errors import KeyringError

    try:
        return keyring.get_password(DISTRIBUTION, ENTRY) or None
    except KeyringError:
        return None
