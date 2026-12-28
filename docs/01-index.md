# Documentation

Documentation for Audio Production, an audio creation and editing workspace exposed as a Python library, CLI, and MCP App.

- [Vision](00-vision.md): What Audio Production is, its goals, and its principles.
- [Getting started](02-getting-started.md): Install the tool, sign in to providers, open the app, and make your first sound.

## Features

Each feature page covers behavior, Python library API, and CLI commands for that area.

- [Producing audio](features/produce-audio.md): Sound effects and speech made by an agent, transcripts, drafts, chats, steering, and references.
- [Sound effects](features/sound-effects.md): Direct generation with ElevenLabs or ChatGPT, flows, retakes, and credits.
- [Speech](features/speech.md): Direct speech generation in your ElevenLabs voices, effects, and formats.
- [Recording](features/recording.md): Recording computer audio and microphones, per-program tracks on Windows, and saving tracks.
- [Speech to text](features/speech-to-text.md): Transcribing audio and video files with word-level timestamps.
- [App](features/app.md): Browser and MCP App views, playback, workspace switching, chat references, hotkeys, and shortcuts.
- [Tabs](features/tabs.md): Organizing audio in tabs, programmatic tab control, new marks, and live sync.
- [Audio management](features/audio-management.md): Listing, waveforms, importing, moving, copying, deleting, folders, and relinking.
- [Workspaces](features/workspaces.md): How projects store audio in `.audio-production/`, supported formats, and decoding.
- [Providers](features/providers.md): Agent providers (Codex and Claude), intelligence models, hearing, and audio provider setup.

## Interfaces and internals

- [Library overview](03-library.md): Python conventions (`audio_production.lib`), error handling, function directory, and manifest/skill helpers.
- [CLI overview](04-cli.md): Help, version, shared flags, exit codes, and command directory.
- [MCP App reference](05-mcp-app.md): The app's MCP server tools, view-only tools, chunked audio resources, and error reasons.
- [Storage](06-storage.md): Every file and directory written in a workspace, user config, state, and temp folders.
- [Windows app](07-windows-app.md): The installer, the tray icon, and updates.

## Development

- [Contributing](../CONTRIBUTING.md): Development setup, test markers, frontend and Windows app builds, releases, and conformance checks.
