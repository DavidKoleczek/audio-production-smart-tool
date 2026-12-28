---
name: audio-production
description: >-
  Makes sound effects from a description and speech in the user's own ElevenLabs voices, saves them into the project, records computer audio or a microphone, transcribes audio or video files, and plays the project's audio files in an app.
  Use when the user wants a sound effect (such as a door slam, an ambience loop, or a UI or game sound), a text spoken (such as narration or dialogue), record audio, or a transcript or word timestamps for a recording.
  Not currently for generating music, or editing audio.
license: MIT
metadata:
  version: "0.4.0"
---

# Using audio-production

## Use it

Run `audio-production --help` and follow it. It covers setup, choosing a command, and showing audio to the user.
Read `audio-production <command> --help` before calling a command.

If `audio-production` is not installed, install it with [uv](https://docs.astral.sh/uv/):

```bash
uv tool install "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"
```

It is also a Python library, `audio_production.lib`. Use it to write a script or integrate the tool into an app:

```bash
uv add "audio-production[all] @ git+https://github.com/DavidKoleczek/audio-production-smart-tool"
```

## Keep it current

Keep the tool up to date for the user by default if the permission mode allows it using `uv tool upgrade audio-production`.
Keep the skill up to date for the user with `npx skills update audio-production`, adding `-g` for global installs.
Do not try to get around restrictions or operate against the user's preferences to update tools (or skills).
