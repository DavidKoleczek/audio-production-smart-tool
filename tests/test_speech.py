"""Speech in the user's own voices, with ElevenLabs's API a server on this machine."""

import asyncio
from collections.abc import Iterator
import json
from pathlib import Path
from typing import Any

from fake_sfx import FakeSfxRun, fake_elevenlabs, fake_provider
from fake_speech import ADA, ADA_TOO, BORROWED, HARBOR, KEY, FakeSpeech, fake_speech, voice
import pytest
from typer.testing import CliRunner

from audio_production import lib
from audio_production.capabilities.app import tabs as app_tabs
from audio_production.capabilities.app.settings import read_app_state
from audio_production.capabilities.produce_audio.agent_setup import prompting
from audio_production.capabilities.produce_audio.providers import elevenlabs_speech
from audio_production.capabilities.produce_audio.storage import calls, records, transcripts
from audio_production.capabilities.produce_audio.storage.files import located
from audio_production.cli import app
from audio_production.schemas import SFX_MODELS, AudioCreated, AudioProductionError, AudioRecord, Speech, Voices
from audio_production.shared.elevenlabs import ELEVENLABS
from audio_production.shared.runs import store

runner = CliRunner()


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A workspace, which is also the working directory."""
    folder = tmp_path / "my-game"
    folder.mkdir()
    monkeypatch.chdir(folder)
    return folder


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> Iterator[FakeSpeech]:
    with fake_speech(monkeypatch, tmp_path_factory.mktemp("speech")) as server:
        yield server


def test_the_user_s_own_voices_speak_a_text_and_its_name_makes_it_again_with_what_changes(
    api: FakeSpeech, workspace: Path
) -> None:
    place = located(workspace)
    script = workspace / "welcome.txt"
    script.write_bytes("\ufeffWelcome to the harbor.\r\n".encode())

    def speak(*options: str) -> AudioCreated:
        made = runner.invoke(app, ["create-elevenlabs-speech", *options, "--json"])
        assert made.exit_code == 0, made.exception
        return AudioCreated.model_validate_json(made.stdout)

    # Those they made and those they saved, and not one they only used.
    listed = Voices.model_validate_json(runner.invoke(app, ["list-voices", "--json"]).stdout)
    assert [(each.id, each.made, each.takes_clone_strength, each.price) for each in listed.voices] == [
        (HARBOR, True, False, 1),
        (ADA, False, True, 2.5),
    ]
    printed = runner.invoke(app, ["list-voices"]).stdout
    assert f"- Harbor Master ({HARBOR}, made): What Harbor Master is like. female, en-british.\n" in printed
    assert printed.endswith(
        "Takes --clone-strength. Costs 2.5 times the usual. Its owner withdraws it on 2027-12-28.\n"
    )
    assert api.keys == {KEY}

    first = runner.invoke(
        app,
        [
            *("create-elevenlabs-speech", "--name", "harbor/welcome", "--text-file", "welcome.txt"),
            *("--voice", "harbor master", "--tab", "Harbor"),
        ],
    )
    assert first.output.startswith("Saved harbor/welcome.mp3: 1.")
    assert first.output.endswith(" s\nUsed 11 credits.\n")
    [(voice_id, output_format, sent)] = api.asked
    assert (voice_id, output_format) == (HARBOR, "mp3_44100_192")
    assert sent == {
        "text": "Welcome to the harbor.",
        "model_id": "eleven_v4",
        "seed": sent["seed"],
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
    }
    [tab] = lib.list_tabs().tabs
    assert (tab.name, tab.audio) == ("Harbor", ["harbor/welcome.mp3"])
    # The record says all it was made with, for a project to commit.
    record = AudioRecord.model_validate_json(
        records.record_path(place.folder, "harbor/welcome.mp3").read_text(encoding="utf-8")
    )
    assert (record.kind, record.model, record.prompt) == ("speech", "eleven_v4", "Welcome to the harbor.")
    assert (record.credits, record.seed) == (11, sent["seed"])
    assert record.speech == Speech(
        voice_id=HARBOR, voice="Harbor Master", stability=0.5, similarity=0.75, output_format="mp3_44100_192"
    )

    # With only effects changed the delivery is asked for again, and what is left out stays.
    radio = speak("--name", "harbor/welcome", "--filter", "old_radio", "--room", "hall", "--position", "-0.5")
    body = api.asked[-1][2]
    assert (body["seed"], body["text"]) == (sent["seed"], sent["text"])
    assert body["audio_effects"] == {
        "filter_preset_id": "old_radio",
        "environment_id": "hall",
        "send_level": 1,
        "pan": -0.5,
    }
    assert [each.name for each in radio.saved] == ["harbor/welcome-2.mp3"]
    # The extension picks the format, the numbered take stands for itself, and none takes an effect off.
    wav = speak("--name", "harbor/welcome-2.wav", "--room", "none")
    assert api.asked[-1][1] == "wav_48000"
    assert api.asked[-1][2]["audio_effects"] == {"filter_preset_id": "old_radio", "pan": -0.5}
    assert [each.name for each in wav.saved] == ["harbor/welcome.wav"]
    assert (place.root / "harbor/welcome.wav").read_bytes()[:4] == b"RIFF"

    # Another delivery, or the same one again, is a new one, and each take is its own.
    api.asked.clear()
    again = speak("--name", "harbor/welcome", "--takes", "2")
    changed = speak(
        *("--name", "harbor/welcome", "--text", "[whispers] Bienvenue.", "--voice", "ada", "--clone-strength", "0.4"),
        *("--language", "FR", "--stability", "0.2", "--defaults"),
    )
    assert len({sent["seed"], *(body["seed"] for _, _, body in api.asked)}) == 4
    assert sorted(each.name for each in again.saved) == ["harbor/welcome-2.wav", "harbor/welcome-3.wav"]
    voice_id, output_format, body = api.asked[-1]
    assert (voice_id, output_format, body["language_code"]) == (ADA, "mp3_44100_192", "fr")
    assert body["voice_settings"] == {"stability": 0.2, "similarity_boost": 0.75, "clone_strength": 0.4}
    assert "audio_effects" not in body
    assert [each.name for each in changed.saved] == ["harbor/welcome-3.mp3"]

    # It is followed under a new name, and its records alone are enough to make it again, as in another clone.
    lib.move_audio("harbor/welcome-3.mp3", "harbor/bienvenue.mp3")
    (place.folder / calls.CALLS).unlink()
    moved = speak("--name", "harbor/bienvenue", "--replace")
    assert (moved.saved[0].name, api.asked[-1][2]["text"]) == ("harbor/bienvenue.mp3", "[whispers] Bienvenue.")
    [call] = lib.read_audio_activity().calls
    assert (call.kind, call.label, call.status, call.takes[0].files) == (
        "speech",
        "harbor/bienvenue",
        "completed",
        ["harbor/bienvenue.mp3"],
    )


def test_speech_that_cannot_be_made_says_why_and_is_asked_for_again_only_when_nothing_was_made_of_it(
    api: FakeSpeech, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(elevenlabs_speech, "BUSY_WAITS", (0, 0))
    line: dict[str, Any] = {"name": "line", "text": "Good evening.", "voice": HARBOR}

    def speak(**changed: Any) -> AudioCreated:
        asked: dict[str, Any] = {**line, **changed}
        return asyncio.run(lib.create_elevenlabs_speech(**asked))

    def refused(**changed: Any) -> tuple[str | None, str]:
        with pytest.raises(AudioProductionError) as error:
            speak(**changed)
        return error.value.reason, str(error.value)

    api.voices["non-community"].append(voice(ADA_TOO, "ADA"))
    api.voices["non-community"].append(voice("ADA3", "Ada"))
    before_sending = {
        "no voice": refused(voice=None),
        "no text": refused(text=" "),
        "unknown voice": refused(voice="Borrowed Once"),
        "two of a name": refused(voice="Ada"),
        "clone strength": refused(clone_strength=0.5),
        "echo of nothing": refused(echo=0.5),
        "language": refused(language="xx"),
        "extension": refused(name="line.flac"),
        "two formats": refused(name="line.wav", output_format="opus_48000_192"),
        "takes to replace with": refused(takes=2, replace=True),
        "too long": refused(text="x" * (elevenlabs_speech.MAX_TEXT_CHARACTERS + 1)),
        "outside": refused(name="../line"),
    }
    assert api.asked == []
    assert {name: reason for name, (reason, _) in before_sending.items()} == {
        **dict.fromkeys(before_sending, "invalid-request"),
        "unknown voice": "no-such-voice",
        "two of a name": "ambiguous-voice",
    }
    assert all(told in before_sending["unknown voice"][1] for told in ("Harbor Master", ADA))
    assert BORROWED not in before_sending["unknown voice"][1]
    assert all(told in before_sending["two of a name"][1] for told in (ADA_TOO, "ADA3"))

    # Refused before it is made of anything, it waits for its turn, and is given up after a few tries.
    busy = (429, {"code": "concurrent_limit_exceeded", "message": "Too many requests are going."})
    api.refusals = [busy, busy]
    made = speak()
    assert ([each.name for each in made.saved], len(api.said())) == (["line.mp3"], 3)
    api.refusals = [busy] * 3
    assert refused()[0] == "provider-busy"
    api.asked.clear()

    # Of several takes, those that are made are kept.
    poor = (402, {"code": "quota_exceeded", "message": f"The key {KEY} has 3 credits left."})
    api.refusals = [poor]
    some = speak(takes=2)
    assert (len(some.saved), some.call.status, len(api.said())) == (1, "failed", 2)
    assert some.call.error == "ElevenLabs did not make the speech: The key [key] has 3 credits left."
    assert sorted(str(take.credits) for take in some.call.takes) == ["6.5", "None"]

    # One that may have been charged is not asked for again, and neither is anything else that failed.
    api.short = 100
    cut_off = refused()
    api.short = 0
    api.refusals = [(500, {"message": "Something broke."})]
    broken = refused()
    api.refusals = [(401, {"code": "missing_permissions", "message": "The key is missing a permission."})]
    not_allowed = refused()
    assert (cut_off[0], broken[0], len(api.said())) == ("generation-unknown", "generation-unknown", 3)
    assert all("may have been charged" in why for _, why in (cut_off, broken))
    assert (not_allowed[0], "has access to Text to Speech" in not_allowed[1]) == ("generation-failed", True)
    assert [call.status for call in lib.read_audio_activity().calls[-3:]] == ["unknown", "unknown", "failed"]
    assert not calls.load(located(workspace).folder).unsaved

    # The command says so too, and both need a key.
    monkeypatch.setattr(elevenlabs_speech, "URL", "http://127.0.0.1:1")
    away = runner.invoke(app, ["create-elevenlabs-speech", "--name", "line"])
    assert isinstance(away.exception, AudioProductionError)
    assert away.exception.reason == "transfer-failed"
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    assert refused()[0] == "no-api-key"
    with pytest.raises(AudioProductionError) as no_key:
        lib.list_voices()
    assert "access to Voices" in str(no_key.value)
    assert json.dumps([audio.name for audio in lib.list_audio().audio]) == '["line-2.mp3", "line.mp3"]'


def test_an_agent_makes_speech_and_a_sound_effect_of_one_request_and_only_the_transcript_s_words_are_spoken(
    api: FakeSpeech, workspace: Path, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    agent = fake_elevenlabs(monkeypatch, tmp_path_factory.mktemp("elevenlabs"))
    transcript = "Welcome to the harbor.\n\nMind the gulls \u2014 they \u201cbite\u201d. [laughs] Good night!"
    refused: list[str | None] = []

    async def reads_it_out(fake: FakeSfxRun) -> None:
        await fake.speaks("harbor/all", tab="Harbor")
        await fake.speaks("harbor/one", "[whispers] Welcome to  the harbor.", takes=1)
        for text in ("Welcome to the port.", "Welcome to the harbor. Good night!", "[laughs]"):
            with pytest.raises(AudioProductionError) as error:
                await fake.speaks("harbor/two", text)
            refused.append(error.value.reason)
        # Its shell can write quotes and dashes its own way, and a passage stays the one the speech has.
        await fake.speaks("harbor/two", 'Mind the gulls -- they "bite".', takes=1)
        await fake.speaks("harbor/one", filter="phone", room="none", takes=1)
        await fake.speaks("harbor/two", voice=HARBOR, takes=1)
        await fake.creates("harbor/horn", "Ship horn, deep and distant", takes=1)
        fake.finishes("A welcome, line by line, and a horn.")

    agent.behavior = reads_it_out
    script = workspace / "script.txt"
    script.write_text(transcript, encoding="utf-8")
    fake_provider(monkeypatch, agent)
    made = runner.invoke(
        app,
        [
            *("produce-audio", "--kind", "speech", "--transcript-file", "script.txt", "--voice", "ada"),
            *("--clone-strength", "0.3", "--room", "hall", "--takes", "2", "--duration-seconds", "1"),
        ],
    )
    assert made.exit_code == 0, made.output
    activity = lib.read_audio_activity()
    [run] = activity.runs
    request = agent.runs[0].request

    # The agent is told the words, what was picked, and the user's voices.
    assert (run.prompt, run.request["kind"], run.request["transcript"]) == ("Speak the transcript.", "speech", True)
    for told in (
        f"<transcript>\n{transcript}\n</transcript>",
        prompting.KIND_PICKED["speech"],
        "\n   - ".join(
            [
                *("", "--duration-seconds 1", '--voice "Ada - Warm and Clear"', "--clone-strength 0.3"),
                *("--room hall", "--takes 2\n"),
            ]
        ),
        *(f"    {line}\n" for line in lib.list_voices().describe().splitlines()[:1]),
        "Make speech with `audio-production create-elevenlabs-speech`",
    ):
        assert told in request.prompt
    # What was picked goes for each sound the agent says nothing else for, as far as it fits the voice.
    spoken = [(voice_id, body["text"], body["voice_settings"].get("clone_strength")) for voice_id, _, body in api.asked]
    assert spoken == [
        *[(ADA, transcript, 0.3)] * 2,
        (ADA, "[whispers] Welcome to  the harbor.", 0.3),
        (ADA, 'Mind the gulls -- they "bite".', 0.3),
        (ADA, "[whispers] Welcome to  the harbor.", 0.3),
        (HARBOR, 'Mind the gulls -- they "bite".', None),
    ]
    assert [body.get("audio_effects") for _, _, body in api.asked][3:5] == [
        {"environment_id": "hall", "send_level": 1},
        {"filter_preset_id": "phone"},
    ]
    assert refused == ["not-in-transcript"] * 3
    # Each is a call of the run, under the command that made it.
    commands = [
        event.data["data"]["tool_call_id"]
        for event in activity.events
        if event.kind == "agent" and event.data["kind"] == "tool_call"
    ]
    assert [(call.kind, call.label, call.run_id) for call in activity.calls] == [
        ("speech", "harbor/all", run.id),
        *[("speech", "harbor/one", run.id), ("speech", "harbor/two", run.id)] * 2,
        ("sfx", "harbor/horn", run.id),
    ]
    assert [call.tool_call_id for call in activity.calls] == [*commands[:2], *commands[5:]]

    # Another agent in the chat is told what was said, and one with no transcript can say anything.
    async def says_more(fake: FakeSfxRun) -> None:
        await fake.speaks("harbor/more", "All aboard.", voice="Harbor Master")
        fake.finishes("One more.")

    agent.behavior = says_more
    assert runner.invoke(app, ["produce-audio", "Another line.", "--agent-provider", "claude"]).exit_code == 0
    told = agent.runs[1].request.prompt
    assert '  - harbor/one, said by Ada - Warm and Clear: "[whispers] Welcome to  the harbor."\n' in told
    kept = store.run_folder(located(workspace).folder, run.id) / transcripts.TRANSCRIPT
    assert f"  - {prompting.TRANSCRIPT_BEFORE.format(path=kept)}\n" in told
    assert (kept.read_text(encoding="utf-8"), "<transcript>" in told) == (transcript, False)
    assert api.asked[-1][2]["text"] == "All aboard."

    # What cannot be is refused before anything of the request is kept.
    requests: list[tuple[str, dict[str, Any]]] = [
        ("no-such-voice", {"voice": "Nobody"}),
        ("invalid-request", {"voice": "Harbor Master", "clone_strength": 0.5}),
        ("invalid-request", {"transcript": " \n"}),
        ("invalid-request", {"stability": 2}),
    ]
    for reason, asked in requests:
        with pytest.raises(AudioProductionError) as error:
            asyncio.run(lib.produce_audio(prompt="A line.", intelligence=agent, **asked))
        assert error.value.reason == reason
    assert len(lib.read_audio_activity().runs) == 2


def test_a_sound_is_filled_in_as_a_form_in_a_tab_and_not_made_when_asked_and_in_all_of_a_run_that_was(
    api: FakeSpeech, workspace: Path, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    agent = fake_elevenlabs(monkeypatch, tmp_path_factory.mktemp("elevenlabs"))
    fake_provider(monkeypatch, agent)
    data = located(workspace).data

    def forms() -> list[tuple[str | None, str | None, str | None, int]]:
        """Each form's name, its tab's name, the file it goes after, and its takes."""
        state = read_app_state(data)
        names = {tab.id: tab.name for tab in state.tabs}
        return [(each.call.label, names.get(each.tab), each.after, each.takes) for each in state.drafts]

    slam = ["create-elevenlabs-sfx", "--name", "doors/slam", "--duration-seconds", "1", "--tab", "Doors"]
    assert runner.invoke(app, [*slam, "--prompt", "Heavy door slam"]).exit_code == 0
    assert (
        runner.invoke(
            app,
            ["create-elevenlabs-speech", *("--name", "sign", "--text", "Shut."), *("--voice", "ada", "--tab", "Doors")],
        ).exit_code
        == 0
    )
    made = [call.id for call in lib.read_audio_activity().calls]
    api.asked.clear()
    agent.elevenlabs.tools()

    # Each kind is filled in with all it would be made with, after its own files, in the tab named or the one shown.
    printed = runner.invoke(app, [*slam, "--takes", "3", "--prompt-influence", "0.7", "--draft"]).output
    assert printed == "Filled in doors/slam in the tab Doors. Nothing was made.\n"
    knock = ["create-chatgpt-sfx", "--name", "doors/knock", "--prompt", "Three knocks", "--draft"]
    assert runner.invoke(app, knock).exit_code == 0
    spoken = runner.invoke(
        app, ["create-elevenlabs-speech", "--name", "sign", "--filter", "phone", "--draft", "--json"]
    )
    created = AudioCreated.model_validate_json(spoken.stdout)
    assert (created.call.status, created.saved, created.tab and created.tab.name) == ("draft", [], "Doors")
    slammed, knocked, said = read_app_state(data).drafts
    assert (slammed.call.prompt, slammed.call.model) == ("Heavy door slam", SFX_MODELS[0])
    assert slammed.call.parameters.model_dump() == {"duration_seconds": 1, "prompt_influence": 0.7, "loop": False}
    assert (knocked.call.audio_provider, knocked.call.parameters.duration_seconds) == ("chatgpt", 5)
    assert (said.call, said.call.prompt, said.call.speech and said.call.speech.filter) == (
        created.call,
        "Shut.",
        "phone",
    )
    assert forms() == [
        ("doors/slam", "Doors", "doors/slam.mp3", 3),
        ("doors/knock", "Doors", "sign.mp3", 1),
        ("sign", "Doors", "sign.mp3", 1),
    ]

    # The agent of a run that only fills in makes nothing, whatever it passes, and gets none of ElevenLabs's own tools.
    async def forgets(fake: FakeSfxRun) -> None:
        await fake.creates("doors/slam", "Deeper slam", tab="Doors")
        await fake.creates("doors/bell", "A bell", provider="chatgpt", takes=2, tab="Bells")
        await fake.speaks("welcome", "Come in.", voice="ada", tab="Bells")
        fake.finishes("Filled in three.")

    agent.behavior = forgets
    assert runner.invoke(app, ["produce-audio", "Fill in a bell and a welcome.", "--draft"]).exit_code == 0
    request = agent.runs[0].request
    assert (ELEVENLABS in request.mcp_servers, request.denied_mcp_servers) == (False, [ELEVENLABS])
    assert all(told in request.prompt for told in (prompting.DRAFT, prompting.DRAFTED))
    assert prompting.CANNOT_LISTEN not in request.prompt
    # A form for the same sound in the tab gives way to the new one.
    assert forms() == [
        ("doors/slam", "Doors", "doors/slam.mp3", 1),
        *forms()[1:3],
        ("doors/bell", "Bells", None, 2),
        ("welcome", "Bells", None, 1),
    ]
    assert (api.said(), agent.elevenlabs.tools()) == ([], [])
    activity = lib.read_audio_activity()
    assert ([call.id for call in activity.calls], activity.runs[0].request["draft"]) == (made, True)

    # They stay with the tab and the files they are among, and go when the tab closes.
    lib.move_audio("doors/slam.mp3", "doors/thud.mp3")
    assert forms()[0][2] == "doors/thud.mp3"
    [doors] = [tab.id for tab in lib.list_tabs().tabs if tab.name == "Doors"]
    lib.close_tab(doors)
    assert [name for name, *_ in forms()] == ["doors/bell", "welcome"]
    # A tab opened for a sound that is then not made stays for the forms in it.
    with app_tabs.making("Knocks", workspace) as shown:
        shown.begun("gone", None, 1, [])
        assert runner.invoke(app, [*knock, "--tab", "Knocks"]).exit_code == 0
    assert sorted(tab.name for tab in lib.list_tabs().tabs) == ["Bells", "Knocks"]
