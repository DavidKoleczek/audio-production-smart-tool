"""Signing an agent provider in to an audio provider from the app, in a terminal window of its own."""

import subprocess
import sys

from audio_production.intelligence.interface import mcp_sign_in
from audio_production.schemas import AgentProvider, AudioProductionError
from audio_production.shared.elevenlabs import ELEVENLABS

SIGN_IN = [sys.executable, "-m", "audio_production.cli", "sign-in-audio-provider", "--agent-provider"]


def sign_in_in_window(agent_provider: AgentProvider) -> None:
    """Sign `agent_provider` in to ElevenLabs in a window the person can follow it in, and return once it is."""
    if sys.platform == "win32":
        done = subprocess.run(
            [*SIGN_IN, agent_provider], check=False, creationflags=subprocess.CREATE_NEW_CONSOLE
        ).returncode
        if done == 0:
            return
    raise AudioProductionError(
        f"{agent_provider} was not signed in to ElevenLabs from the app. Run `{mcp_sign_in(agent_provider, ELEVENLABS)}` "
        "in a terminal.",
        "mcp-not-signed-in",
    )
