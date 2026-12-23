from pathlib import Path

from conftest import tone
import pytest
from typer.testing import CliRunner

from audio_production import lib
from audio_production.cli import app
from audio_production.schemas import AUDIO_FOLDER, DEFAULT_BINS, AudioImports, AudioProductionError, AudioRelinking
from audio_production.shared.audio.store import DATA_FOLDER
from audio_production.shared.audio.tracks import FOLDER, RecordingTracks, Track, write_index

runner = CliRunner()


def recorded(root: Path, name: str, folder: str, seconds: float) -> Path:
    """A recording of the computer named `name`, with a track of what one program played, whose folder is returned."""
    recording = tone(root / name, seconds=seconds)
    tracks = root / DATA_FOLDER / FOLDER / folder
    tone(tracks / "1.flac", seconds=seconds)
    track = Track(program="Spotify", file="1.flac", start_seconds=0, end_seconds=seconds)
    write_index(tracks, RecordingTracks(recording=name, size_bytes=recording.stat().st_size, tracks=[track]))
    return tracks


def test_a_workspace_lists_the_audio_put_in_it_and_a_file_is_viewed_as_its_duration_and_peaks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    root = tmp_path / AUDIO_FOLDER
    empty = lib.list_audio()
    read_only = not root.exists()
    # The tone ends partway through a slice of the view, so the slices after it are silent at any sample rate.
    step = tone(root / "foot steps" / "Step.wav", seconds=1, silence=1.2)
    tone(root / "theme.aiff")
    (root / "voice").mkdir()
    # None is audio of the directory: one is hidden, one is the tool's own, and the others are not audio.
    tone(root / ".drafts" / "hidden.wav")
    tone(root / DATA_FOLDER / "kept.wav")
    (root / "notes.txt").write_text("", encoding="utf-8")
    (root / "broken.wav").write_text("Not audio.", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("", encoding="utf-8")

    listing = lib.list_audio()
    given_its_audio = lib.list_audio(workspace=root)
    view = lib.view_audio("FOOT STEPS/step.wav", bins=4)
    whole = lib.view_audio("theme.aiff")
    listed = runner.invoke(app, ["list-audio"]).output
    viewed = runner.invoke(app, ["view-audio", "--name", "foot steps/Step.wav"]).output
    with pytest.raises(AudioProductionError) as gone:
        lib.view_audio("notes.txt")
    with pytest.raises(AudioProductionError) as unreadable:
        lib.view_audio("broken.wav")
    with pytest.raises(AudioProductionError) as not_a_folder:
        lib.list_audio(workspace=tmp_path / "notes.txt")

    assert (empty.audio, empty.folders, read_only) == ([], [], True)
    assert (listing.workspace, listing.directory, listing.data_directory) == (tmp_path, root, root / DATA_FOLDER)
    assert [file.name for file in listing.audio] == ["broken.wav", "foot steps/Step.wav", "theme.aiff"]
    assert listing.audio[1].size_bytes == step.stat().st_size
    assert listing.folders == ["foot steps", "voice"]
    assert given_its_audio == listing
    # Case is ignored in a name, and the view has the name the file has.
    assert (view.name, view.duration_seconds) == ("foot steps/Step.wav", pytest.approx(2.2, abs=0.01))
    assert view.peaks == [pytest.approx(0.125, abs=0.01), pytest.approx(0.125, abs=0.01), 0, 0]
    assert (whole.duration_seconds, len(whole.peaks)) == (pytest.approx(1, abs=0.01), DEFAULT_BINS)
    assert all(name in listed for name in ("foot steps/Step.wav", "theme.aiff", "voice"))
    assert "foot steps/Step.wav" in viewed
    assert (gone.value.reason, unreadable.value.reason, not_a_folder.value.reason) == (
        "no-such-audio",
        "not-audio",
        "no-such-workspace",
    )


def test_audio_and_folders_are_renamed_copied_and_deleted_with_the_tracks_and_tabs_of_a_recording(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trashed: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    root = tmp_path / AUDIO_FOLDER
    tracks = recorded(root, "recordings/PC 1.flac", "20260101-000000-aaaaaa", seconds=1)
    others = recorded(root, "recordings/PC 2.flac", "20260102-000000-bbbbbb", seconds=2)
    tone(root / "theme.wav")
    tab = lib.open_tab(audio=["recordings/PC 1.flac", "theme.wav"])

    def names() -> dict[str, list[str]]:
        return {audio.name: audio.tracks for audio in lib.list_audio().audio}

    renamed = lib.move_audio("RECORDINGS/pc 1.flac", "interview")
    # Only its case changes, which is no other file's name.
    lib.move_audio("interview.flac", "Interview.flac")
    into = runner.invoke(app, ["move-audio", "--name", "Interview.flac", "--new-name", "talks/day 1/"]).output
    copied = lib.copy_audio("talks/day 1/Interview.flac", "talks/day 1/Interview.flac", numbered=True)
    folder = lib.create_folder("talks/empty")
    second = lib.create_folder("talks/empty", numbered=True)
    moved = lib.move_folder("TALKS", "Podcast")
    followed = names()
    in_tab = lib.list_tabs().tabs[0].audio
    refused = {}
    for asked, attempt in {
        "taken": lambda: lib.move_audio("theme.wav", "Podcast/day 1/../../theme.wav"),
        "in use": lambda: lib.copy_audio("theme.wav", "theme.wav"),
        "extension": lambda: lib.move_audio("theme.wav", "theme.mp3"),
        "stream": lambda: lib.move_audio("theme.wav", "theme: final.wav"),
        "hidden": lambda: lib.create_folder(".agents/mine"),
        "into itself": lambda: lib.move_folder("Podcast", "Podcast/old"),
        "no folder": lambda: lib.delete_folder("talks"),
        "no audio": lambda: lib.delete_audio("interview.flac"),
    }.items():
        with pytest.raises(AudioProductionError) as error:
            attempt()
        refused[asked] = error.value.reason
    lib.delete_audio("Podcast/day 1/Interview.flac")
    copy_has_them = tracks.is_dir()
    (root / "Podcast" / "notes.txt").write_text("Mine.", encoding="utf-8")
    left = runner.invoke(app, ["delete-folder", "--name", "Podcast"])
    whole = lib.delete_folder("recordings")
    after = lib.list_tabs().tabs[0].audio

    assert (renamed.name, renamed.new_name) == ("recordings/PC 1.flac", "interview.flac")
    assert into == "talks/day 1/Interview.flac\n"
    assert copied.new_name == "talks/day 1/Interview (2).flac"
    assert (folder, second, moved.new_name) == ("talks/empty", "talks/empty (2)", "Podcast")
    # The recording keeps its track wherever it goes, and so does a copy.
    assert followed == {
        "Podcast/day 1/Interview (2).flac": ["Spotify"],
        "Podcast/day 1/Interview.flac": ["Spotify"],
        "recordings/PC 2.flac": ["Spotify"],
        "theme.wav": [],
    }
    assert (tab.audio[0], in_tab) == ("recordings/PC 1.flac", ["Podcast/day 1/Interview.flac", "theme.wav"])
    assert refused == {
        "taken": "invalid-request",
        "in use": "already-exists",
        "extension": "invalid-request",
        "stream": "invalid-request",
        "hidden": "invalid-request",
        "into itself": "invalid-request",
        "no folder": "no-such-folder",
        "no audio": "no-such-audio",
    }
    # Everything deleted is in the trash. The tracks go with the last file that has them, and what is not audio stays.
    assert copy_has_them
    assert (tracks.exists(), others.exists(), whole) == (False, False, [])
    assert left.stdout == "Podcast/notes.txt\n"
    assert [path.name for path in (root / "Podcast").iterdir()] == ["notes.txt"]
    assert {path.name for path in trashed.iterdir()} == {
        "Interview.flac",
        "Interview (2).flac",
        "recordings",
        tracks.name,
        others.name,
    }
    assert (names(), after) == ({"theme.wav": []}, ["theme.wav"])


def test_audio_and_folders_of_it_come_in_from_outside_and_a_recording_moved_there_is_found_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, outside = tmp_path / "game", tmp_path / "outside"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    untouched = (lib.relink_audio(), list(workspace.iterdir()))
    root = workspace / AUDIO_FOLDER
    rain = tone(outside / "rain.wav")
    tone(outside / "samples" / "doors" / "creak.ogg")
    tone(outside / "samples" / ".hidden" / "no.wav")
    (outside / "samples" / "readme.txt").write_text("", encoding="utf-8")
    (outside / "samples" / "broken.mp3").write_text("Not audio.", encoding="utf-8")
    # As a video is: no name a listing shows, with audio in it.
    tone(outside / "clip.mka")
    recorded(root, "recordings/PC 1.flac", "20260101-000000-aaaaaa", seconds=1)
    lib.open_tab(audio=["recordings/PC 1.flac"])

    paths = [str(outside / name) for name in ("rain.wav", "samples", "clip.mka", "samples/readme.txt", "gone.wav")]
    first = AudioImports.model_validate_json(runner.invoke(app, ["import-audio", *paths, "--json"]).output)
    again = lib.import_audio([rain, outside / "samples"], folder="new/ambience")
    numbered = lib.import_audio([rain, root / "rain.wav"])
    nothing = runner.invoke(app, ["import-audio", str(outside / "gone.wav")])
    (root / "recordings" / "PC 1.flac").rename(root / "Interview.flac")
    found = lib.relink_audio()

    assert untouched == (AudioRelinking(), [])
    assert first.audio == ["rain.wav", "samples/doors/creak.ogg", "clip.flac"]
    assert first.folders == ["samples", "samples/doors"]
    assert [(refusal.name, refusal.reason) for refusal in first.refused] == [
        ("samples/broken.mp3", "not-audio"),
        ("readme.txt", "not-audio"),
        ("gone.wav", "no-such-file"),
    ]
    assert again.audio == ["new/ambience/rain.wav", "new/ambience/samples/doors/creak.ogg"]
    # One that is there already stays as it is, and nothing is overwritten.
    assert numbered.audio == ["rain (2).wav", "rain.wav"]
    assert (root / "rain (2).wav").read_bytes() == rain.read_bytes()
    assert nothing.exit_code == 1
    assert [(move.name, move.new_name) for move in found.relinked] == [("recordings/PC 1.flac", "Interview.flac")]
    assert next(audio.tracks for audio in lib.list_audio().audio if audio.name == "Interview.flac") == ["Spotify"]
    assert lib.list_tabs().tabs[0].audio == ["Interview.flac"]
    assert not [path for path in root.rglob(".*") if path.is_file() and DATA_FOLDER not in path.parts]
