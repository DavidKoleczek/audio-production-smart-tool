"""The process a detached `produce_sfx` run runs in, with its agent faked to do what the command line names."""

from pathlib import Path
import sys

from fake_sfx import fake_elevenlabs, fake_provider, hangs, says_where_it_runs, waits_for_a_message
import pytest

from audio_production.capabilities.produce_sfx import background

BEHAVIORS = {"says": says_where_it_runs, "waits": waits_for_a_message, "hangs": hangs}


def command(folder: Path, behavior: str) -> list[str]:
    """What runs a detached `produce_sfx` with its agent faked, in place of `produce.BACKGROUND_COMMAND`."""
    return [sys.executable, str(Path(__file__)), str(folder), behavior]


if __name__ == "__main__":
    with pytest.MonkeyPatch.context() as patch:
        agent = fake_elevenlabs(patch, Path(sys.argv[1]))
        agent.behavior = BEHAVIORS[sys.argv[2]]
        fake_provider(patch, agent)
        code = background.main()
    raise SystemExit(code)
