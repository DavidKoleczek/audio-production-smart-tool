from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner
import yaml

from audio_production import lib
from audio_production.cli import app
from audio_production.core import skill as skill_module
from audio_production.core.skill import CAPABILITIES
from audio_production.schemas import AudioProductionError

runner = CliRunner()


def test_the_skill_wraps_the_manifest_s_body_names_every_capability_and_every_version_agrees() -> None:
    manifest = lib.load_manifest()
    document = lib.skill()
    agent_skill = (Path(__file__).parents[1] / "skills" / "audio-production" / "SKILL.md").read_text(encoding="utf-8")
    with pytest.raises(AudioProductionError) as unknown:
        lib.skill("nope")

    assert manifest.version == lib.version() == yaml.safe_load(agent_skill.split("---")[1])["metadata"]["version"]
    assert unknown.value.reason == "no-such-capability"
    assert lib.version() in document
    assert manifest.body in document
    for capability in CAPABILITIES:
        assert capability.name in document
        assert capability.summary in document
    for resource in skill_module.skill_resources():
        assert resource in document
        assert (skill_module.skill_directory() / resource).is_file()


def test_help_prints_the_skill_and_short_help_the_terse_summary_for_the_tool_and_every_command() -> None:
    commands = typer.main.get_group(app).commands

    assert set(commands) == {capability.name for capability in CAPABILITIES}
    assert runner.invoke(app, ["--help"]).stdout.strip() == lib.skill()
    assert runner.invoke(app, ["-h"]).stdout.strip() != lib.skill()
    for capability in CAPABILITIES:
        document = lib.skill(capability.name)
        short = runner.invoke(app, [capability.name, "-h"])

        assert runner.invoke(app, [capability.name, "--help"]).stdout.strip() == document
        assert (short.exit_code, short.stdout.strip() == document) == (0, False)
        # A capability's skill documents every argument its command takes.
        for parameter in commands[capability.name].get_params(typer.Context(commands[capability.name])):
            for name in set(parameter.opts) - {"-h", "--help"}:
                assert name in document
