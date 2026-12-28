---
smart_tool_format: 1
name: audio-production
version: 0.4.0
description: >-
  Audio creation and editing workspace
use_cases:
  - >-
    Make sound effects from a description, with an agent that uses ElevenLabs or ChatGPT and saves them into the project
  - >-
    Make speech from a script or a description, in the user's own ElevenLabs voices
  - >-
    Play a project's audio, such as music, voice, and sound effects, several files side by side
  - >-
    Record everything the computer plays, or a microphone, into the project
  - >-
    Transcribe audio or video files with word-level timestamps
  - >-
    Read an audio file's duration and waveform
platforms:
  - linux
  - macos
  - windows
requires:
  - name: codex-sign-in
    purpose: >-
      The Codex CLI signed in with ChatGPT or an API key, and audio-production installed with the codex extra, for the
      codex agent provider. Without it, model-backed capabilities cannot run through codex.
    optional: true
    install: https://developers.openai.com/codex/auth
  - name: claude-credentials
    purpose: >-
      ANTHROPIC_API_KEY, or a cloud provider's credentials, and audio-production installed with the claude extra, for
      the claude agent provider. Without them, model-backed capabilities cannot run through claude.
    optional: true
    install: https://code.claude.com/docs/en/agent-sdk/quickstart
  - name: chatgpt-sound
    purpose: >-
      The codex extra, Codex signed in with ChatGPT and the Sound plugin enabled, for making WAV sound effects.
    optional: true
    install: https://developers.openai.com/codex/plugins/
  - name: elevenlabs-sign-in
    purpose: >-
      Each agent provider signed in once to ElevenLabs's MCP server, for making sound effects with ElevenLabs.
      `audio-production list-audio-providers` says which are, and `sign-in-audio-provider` signs one in.
    optional: true
    install: https://elevenlabs.io/docs/eleven-api/resources/mcp-server
  - name: elevenlabs-api-key
    purpose: >-
      ELEVENLABS_API_KEY, or a key saved in the app settings, with Text to Speech and Voices access for speech, and
      Speech to Text access for speech-to-text.
    optional: true
    install: https://elevenlabs.io/app/developers/api-keys
---

Makes sound effects from a description and speech in the user's own voices, records computer audio or a microphone, transcribes audio or video files, and plays a project's audio files in an app.

## When to use it

- The user wants sound effects made and saved into their project.
- The user wants a text spoken, such as narration, dialogue, or an announcement.
- The user wants to record what their computer plays, or a microphone.
- The user wants to transcribe an audio or video file, or get word timestamps (such as for captions).
- The user wants to see, listen to, or compare the audio files in a project.
- The user wants to rename, move, copy, delete, or bring in audio files.

It does not currently make music, or edit audio.

## Setup

Before the first sound effect on a machine, run `list-agent-providers` and `list-audio-providers`.
For ElevenLabs the user runs `sign-in-audio-provider` once per agent provider.
For ChatGPT, install the codex extra, sign in to Codex with ChatGPT and enable the Sound plugin.
For speech, the user sets an ElevenLabs API key in `ELEVENLABS_API_KEY` or in the app settings. Never ask them to paste it into the chat.

## Making sound effects and speech

Use `produce-audio`. Describe the sound the user wants and any details, such as its duration, in plain words. 
The agent writes the prompts, makes the sounds and checks them. For sound effects, use `--audio-provider chatgpt` for Sound or `--audio-provider elevenlabs` for ElevenLabs.
Pass each file the user gives for it, such as an image, a script, or a clip, with `--reference`.
One request can ask for several sounds. To change a sound, run `produce-audio` again and say what to change: its agent remembers the conversation.

When the user gives the exact words to speak, pass them in a file with `--transcript-file`, so nothing else is said.
Speech is in a voice the user made or saved in ElevenLabs. `list-voices` prints them.

When the user gives the exact prompt or asks for no agent, use `create-chatgpt-sfx` for WAV or `create-elevenlabs-sfx` for MP3, and `create-elevenlabs-speech` for speech.
When the user wants to look over the settings before anything is charged, pass `--draft`. It fills the sounds in as forms in the app.

ElevenLabs charges for each take. Do not run a request again that may have been charged, and do not resubmit a failed, blocked or unconfirmed Sound generation.

## Recording

Use `record-audio`, and `list-recording-devices` for the microphones it can record. Record only when the user asked for it.
On Windows, a recording of the computer has a track for each program that played in it. `save-track` saves one as a file.
The user can also record in the app, with the buttons beside its tabs or its hotkeys.

## Speech to text

Use `speech-to-text` on an audio or video file. It prints timestamped lines by default, or word-level JSON with `--json`. Pass provider options with `--option` (such as `diarize=true`).
Requires an ElevenLabs API key (`ELEVENLABS_API_KEY` or saved in the app settings). Each call is billed (~18 credits/min), so save the output rather than re-running.

## Organizing audio

Use `move-audio`, `copy-audio`, `delete-audio`, and the folder commands in place of the shell's own.
They keep a sound linked to the chat and the prompt that made it, so the user can still have it changed. What they delete goes to the system's trash.
If files were moved without them, run `relink-audio`.

## Showing audio to the user

`app` serves the app in a browser, and `mcp` serves it in a host that renders MCP Apps.
`open-tab` chooses what the app shows. It does not open the app.

`produce-audio` shows each sound it makes in a tab. Do the same with other audio you make, bring in, or change for the user:

- `list-tabs` prints the open tabs and the audio in each.
- When the audio goes with the clips of an open tab, add it there with `open-tab --tab <id> --add --audio <name>`.
- When it goes with none of them, open a new tab named for what it is.

## Where the audio is

Every capability works in a workspace, the top-level directory of the user's project: the working directory, or the one `--workspace` names. 
The audio is kept in its `.audio-production`, and the tool's data for it in `.audio-production/.agents`. 
An audio file is named by its path in `.audio-production`, such as `footsteps/gravel.wav`.

The tool reads `.wav`, `.mp3`, `.flac`, `.ogg`, `.oga`, `.opus`, `.m4a`, `.aac`, `.aiff`, `.aif`, and `.wma` files.
It decodes them with ffmpeg, which comes with the tool, so there is nothing to install.

## Using it as a library

Use the Python library, `audio_production.lib`, instead of the CLI to write a script, such as one that makes many sounds, or to integrate the tool into an app. 
It has every capability except `mcp`, and returns typed results.
Each capability's `--help` has a Python example, and `lib.py` has the signatures.
