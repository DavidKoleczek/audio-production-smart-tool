from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
from typing import Any

from conftest import tone
import fake_recorder
import pytest
from typer.testing import CliRunner

from audio_production import lib
from audio_production.capabilities.record_audio import capturing, record_audio
from audio_production.cli import app
from audio_production.schemas import AUDIO_FOLDER, AudioProductionError

TIMEOUT_SECONDS = 10
UNPLUGGED_SECONDS = fake_recorder.UNPLUGGED_AFTER * capturing.BLOCK / capturing.SAMPLE_RATE
runner = CliRunner()


@pytest.fixture
def microphones(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """SoundCard with two microphones, the second of them the default."""
    yeti, headset = SimpleNamespace(id="{1}", name="Yeti"), SimpleNamespace(id="{2}", name="Headset")
    soundcard = SimpleNamespace(all_microphones=lambda: [yeti, headset], default_microphone=lambda: headset)
    monkeypatch.setattr(capturing, "_soundcard", lambda: soundcard)
    return soundcard


def test_the_microphones_are_listed_and_a_recording_that_cannot_be_made_is_refused_before_it_starts(
    microphones: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Nothing may start.
    monkeypatch.setattr(record_audio, "RECORDER", None)
    root = tmp_path / AUDIO_FOLDER
    listed = runner.invoke(app, ["list-recording-devices"]).output
    refused = {}
    requests: dict[str, dict[str, Any]] = {
        "device": {"source": "microphone", "device": "Webcam"},
        "device of the computer": {"source": "computer", "device": "Yeti"},
        "outside": {"source": "computer", "name": "../song"},
        "hidden": {"source": "computer", "name": ".agents/song"},
        "duration": {"source": "computer", "duration_seconds": 0},
        "workspace": {"source": "computer", "workspace": tmp_path / "gone"},
    }
    for request, given in requests.items():
        arguments: dict[str, Any] = {"workspace": tmp_path, **given}
        with pytest.raises(AudioProductionError) as error:
            lib.record_audio(**arguments)
        refused[request] = error.value.reason
    read_only = not root.exists()
    (root / "voice").mkdir(parents=True)
    (root / "voice" / "line.flac").write_bytes(b"")
    with pytest.raises(AudioProductionError) as taken:
        lib.record_audio(source="computer", name="voice/line", workspace=tmp_path)
    microphones.all_microphones = list
    with pytest.raises(AudioProductionError) as none:
        lib.record_audio(source="microphone", workspace=tmp_path)

    assert listed.splitlines() == ["- Yeti", "- Headset (default)"]
    assert refused == {
        "device": "no-such-device",
        "device of the computer": "invalid-request",
        "outside": "invalid-request",
        "hidden": "invalid-request",
        "duration": "invalid-request",
        "workspace": "no-such-workspace",
    }
    assert (read_only, taken.value.reason, none.value.reason) == (True, "already-exists", "no-microphone")
    assert lib.list_recording_devices().default is None


@pytest.mark.recorder
def test_a_recording_leaves_out_its_pauses_and_is_saved_when_it_is_stopped_and_when_it_is_as_long_as_was_asked(
    microphones: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(record_audio, "RECORDER", fake_recorder.command("plays"))
    # A path the console's own encoding may not have.
    workspace = tmp_path / "café ☕"
    workspace.mkdir()

    recording = lib.record_audio(source="microphone", device="yeti", workspace=workspace)
    while recording.progress().seconds < 1:
        time.sleep(0.01)
    there_already = [file.name for file in lib.list_audio(workspace).audio]
    recording.pause()
    # What was on its way as it was paused has come by then.
    time.sleep(0.2)
    paused = recording.progress()
    time.sleep(0.2)
    still = recording.progress().seconds
    recording.resume()
    while (resumed := recording.progress()).seconds == still:
        time.sleep(0.01)
    going = recording.wait(0)
    recorded = recording.stop()
    view = lib.view_audio(recorded.name, workspace=workspace)
    arguments = ["record-audio", "--source", "microphone", "--duration-seconds", "0.5", "--workspace", str(workspace)]
    timed = runner.invoke(app, arguments)
    named = runner.invoke(app, [*arguments, "--name", "voice/line 1.5.wav"])

    assert (recording.device, recording.workspace, recording.name) == (
        "Yeti",
        workspace,
        "recordings/Microphone 1.flac",
    )
    assert there_already == [recording.name]
    assert (paused.paused, still, going) == (True, paused.seconds, False)
    # The clock leaves out the pause as well.
    assert (paused.elapsed_seconds, resumed.elapsed_seconds) == (None, pytest.approx(resumed.seconds, abs=0.3))
    # A peak for each whole 40 ms, the latest last.
    assert len(paused.peaks) == int(paused.seconds / paused.peak_seconds + 1e-6)
    assert set(paused.peaks) == {fake_recorder.LOUDNESS}
    assert (recorded.error, recording.stop()) == (None, recorded)
    assert view.duration_seconds == pytest.approx(recorded.duration_seconds, abs=0.01)
    assert (timed.exit_code, timed.stdout.strip()) == (0, "Saved recordings/Microphone 2.flac: 0.50 s")
    assert named.stdout.strip() == "Saved voice/line 1.5.wav: 0.50 s"


@pytest.mark.recorder
def test_what_each_program_played_in_a_recording_is_kept_as_a_track_and_saved_as_a_file_of_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(record_audio, "RECORDER", fake_recorder.command("programs"))
    root, (first, second) = tmp_path / AUDIO_FOLDER, fake_recorder.PROGRAMS
    block_seconds = capturing.BLOCK / capturing.SAMPLE_RATE
    arguments = ["--workspace", str(tmp_path)]

    recorded = runner.invoke(app, ["record-audio", "--source", "computer", "--duration-seconds", "2", *arguments])
    listed = runner.invoke(app, ["list-audio", *arguments]).stdout
    whole = lib.view_audio("recordings/pc 1.flac", bins=50, workspace=tmp_path)
    view = lib.view_audio("recordings/PC 1.flac", bins=50, workspace=tmp_path, track=second.lower())
    save = ["save-track", "--recording", "recordings/PC 1.flac", "--track", second, *arguments]
    saved = [runner.invoke(app, each).stdout.strip() for each in (save, save, [*save, "--name", "voice/game.wav"])]
    with pytest.raises(AudioProductionError) as missing:
        lib.save_track("recordings/PC 1.flac", "Radio", workspace=tmp_path)
    with pytest.raises(AudioProductionError) as taken:
        lib.save_track("recordings/PC 1.flac", first, name="voice/game.wav", workspace=tmp_path)
    # Renamed outside the tool, it keeps its tracks. A file put in its place has none.
    (root / "recordings" / "PC 1.flac").rename(root / "interview.flac")
    tone(root / "recordings" / "PC 1.flac")
    tracks = {file.name: file.tracks for file in lib.list_audio(tmp_path).audio}

    assert recorded.stdout.splitlines() == ["Saved recordings/PC 1.flac: 2.00 s", f"Tracks: {first}, {second}"]
    assert f"tracks: {first}, {second}" in listed
    # A track is as long as the recording, so it lines up with it, and silent where its program was.
    assert (view.track, view.duration_seconds) == (second, whole.duration_seconds)
    playing = [index for index, peak in enumerate(view.peaks) if peak > 0.1]
    # A bin beside it can have some of it.
    turn = (fake_recorder.SECOND_FROM, fake_recorder.SECOND_TO - 1)
    assert (playing[0], playing[-1]) == pytest.approx(turn, abs=1)
    # Each program plays half as loud as the whole.
    assert view.peaks[playing[1]] == pytest.approx(whole.peaks[playing[1]] / 2, abs=0.001)
    # It is saved from when its program was first heard to when it was last heard.
    seconds = f"{(fake_recorder.SECOND_TO - fake_recorder.SECOND_FROM) * block_seconds:.2f} s"
    assert saved == [
        f"Saved recordings/PC 1 - Game 2.flac: {seconds}",
        f"Saved recordings/PC 1 - Game 2 2.flac: {seconds}",
        f"Saved voice/game.wav: {seconds}",
    ]
    assert (missing.value.reason, taken.value.reason) == ("no-such-track", "already-exists")
    assert (tracks["interview.flac"], tracks["recordings/PC 1.flac"]) == ([first, second], [])


@pytest.mark.recorder
def test_what_was_recorded_is_saved_when_the_device_goes_away_and_when_whoever_started_it_is_killed(
    microphones: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / AUDIO_FOLDER
    abandoned = subprocess.Popen([*fake_recorder.command("abandoned"), str(tmp_path)])
    monkeypatch.setattr(record_audio, "RECORDER", fake_recorder.command("refused"))
    with pytest.raises(AudioProductionError) as refused:
        lib.record_audio(source="microphone", name="refused", workspace=tmp_path)
    monkeypatch.setattr(record_audio, "RECORDER", fake_recorder.command("unplugged"))
    unplugged = runner.invoke(app, ["record-audio", "--source", "microphone", "--workspace", str(tmp_path)])
    code = abandoned.wait(TIMEOUT_SECONDS)
    deadline = time.monotonic() + TIMEOUT_SECONDS
    # The recorder ends once its stdin closes, and then writes how long the audio is where a FLAC keeps it.
    while not int.from_bytes((root / "abandoned.flac").read_bytes()[21:26]) & 0xFFFFFFFFF:
        assert time.monotonic() < deadline
        time.sleep(0.05)

    assert refused.value.reason == "recording-failed"
    assert "could not be opened: AssertionError." in str(refused.value)
    assert (unplugged.exit_code, "0x88890004" in unplugged.stderr) == (1, True)
    assert unplugged.stdout.strip() == f"Saved recordings/Microphone 1.flac: {UNPLUGGED_SECONDS:.2f} s"
    assert code == 1
    assert [file.name for file in lib.list_audio(tmp_path).audio] == ["abandoned.flac", "recordings/Microphone 1.flac"]
    assert lib.view_audio("abandoned.flac", workspace=tmp_path).duration_seconds > 0


@pytest.mark.sound_card
@pytest.mark.skipif(sys.platform == "darwin", reason="macOS does not give what the computer plays")
def test_what_this_computer_plays_is_recorded_for_as_long_as_was_asked(tmp_path: Path) -> None:
    recording = lib.record_audio(source="computer", duration_seconds=0.5, workspace=tmp_path)
    assert recording.wait(TIMEOUT_SECONDS)
    duration = lib.view_audio(recording.name, workspace=tmp_path).duration_seconds
    # It is of whatever the person was playing.
    shutil.rmtree(tmp_path / AUDIO_FOLDER)

    assert (recording.stop().error, duration) == (None, pytest.approx(0.5, abs=0.01))
