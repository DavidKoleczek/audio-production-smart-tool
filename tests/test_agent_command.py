"""The `audio-production` command an agent is given on Windows, whose shells each pass a prompt on in their own way."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from audio_production.capabilities.produce_audio.agent_setup import agent_request
from audio_production.capabilities.produce_audio.storage.files import located
from audio_production.core.skill import DISTRIBUTION
from audio_production.intelligence.interface import agent_environment

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="The command is one POSIX script elsewhere.")

# Stands in for the CLI, in a package found before the real one.
ECHO = """import json, sys


def app():
    print(json.dumps(sys.argv[1:]))


main = app
if __name__ == "__main__":
    app()
"""
PROMPTS = [
    'A sign creaks, "OPEN" side out, then a slam.',
    'A voice says "Stop"',
    '"Stop" says a voice',
    'say"hi"',
    "First line.\nSecond line.\r\n\r\nLast line.\n",
    "one\ntwo",
    "Now 50% louder, %PATHEXT% stays.",
    'Labeled "Wind & Rain" | > < ^ ! at dusk.',
    "https://example.test/take.mp3?a=1&b=2&c=%2F",
    "A folder C:\\some dir\\",
    'A backslash and a quote \\" and \\\\" here',
    "Costs $5, a `tick`, and 'single' quotes",
    "Caf\u00e9 \u65e5\u672c \U0001f3a8 \u201ccurly\u201d",
    "",
    'word "q" ' * 1200,
]
# Runs the command once for each prompt, with an option before and after it, and then without one.
SCRIPT = """
Set-StrictMode -Version Latest
[Console]::OutputEncoding = [Text.Encoding]::UTF8
foreach ($prompt in (Get-Content -Raw -Encoding UTF8 $env:PROMPTS | ConvertFrom-Json)) {
    audio-production --name x.mp3 $prompt --replace
}
audio-production list-audio
audio-production --workspace=C:\\my\\game --takes 02
"""


def test_the_agent_is_given_a_script_for_powershell_and_a_launcher_as_far_as_the_computer_has_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    policy: dict[str, str | int] = {"EnableScripts": 1, "ExecutionPolicy": "RemoteSigned"}
    monkeypatch.setattr(agent_request, "_policy", lambda key, name: policy.get(name))

    def given() -> set[str]:
        return {path.name.removeprefix(DISTRIBUTION) for path in agent_request.command_directory().iterdir()}

    assert given() == {"", ".exe", ".ps1"}
    policy["ExecutionPolicy"] = "AllSigned"
    assert given() == {"", ".exe"}
    policy.clear()
    policy["EnableScripts"] = 0
    assert given() == {"", ".exe"}
    policy.clear()
    monkeypatch.setattr(sys, "executable", str(tmp_path / "O'Neil" / "python.exe"))
    assert given() == {"", ".cmd", ".ps1"}
    script = agent_request.command_directory() / f"{DISTRIBUTION}.ps1"
    assert "O''Neil" in script.read_text(encoding="utf-8-sig")


@pytest.mark.powershell
@pytest.mark.parametrize(("shell", "blocked"), [("powershell", False), ("pwsh", False), ("pwsh", True)])
def test_powershell_passes_a_prompt_on_as_it_was_written_on_a_computer_that_runs_no_scripts(
    shell: str, blocked: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    program = shutil.which(shell)
    if program is None:
        pytest.skip(f"{shell} is not installed.")
    package = tmp_path / "standin" / "audio_production"
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    (package / "cli.py").write_text(ECHO, encoding="utf-8")
    prompts = tmp_path / "prompts.json"
    prompts.write_text(json.dumps(PROMPTS), encoding="utf-8")
    monkeypatch.setenv("PSExecutionPolicyPreference", "Restricted")
    monkeypatch.setattr(agent_request, "_scripts_blocked", lambda: blocked)
    request = agent_request.agent_request(
        prompt="A door slam.",
        model="any",
        reasoning_effort="low",
        place=located(tmp_path),
        run_id="run",
        audio_provider="elevenlabs",
        hears=False,
        timeout_seconds=None,
        resume=None,
    )
    environment = {
        **os.environ,
        **agent_environment(request),
        "PYTHONPATH": str(package.parent),
        "PROMPTS": str(prompts),
    }

    ran = subprocess.run(
        [program, "-NoProfile", "-Command", SCRIPT], env=environment, capture_output=True, encoding="utf-8", check=False
    )

    assert ran.stderr == ""
    assert [json.loads(line) for line in ran.stdout.splitlines()] == [
        *(["--name", "x.mp3", prompt, "--replace"] for prompt in PROMPTS),
        ["list-audio"],
        ["--workspace=C:\\my\\game", "--takes", "02"],
    ]
