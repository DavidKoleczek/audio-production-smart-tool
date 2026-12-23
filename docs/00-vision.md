# Vision

Audio Production is a [Smart Tool](https://github.com/microsoft/amplifier-smart-tools) that lets you create and edit audio (music, voice, sound effects, etc.).

## Goals

- Workspace layout:
  - A "workspace" is the top-level directory of the user's project. 
  - `.audio-production/` in it is the directory for everything related to what you do within this tool and app
    - Rest of the files and directories underneath are the final audio files
    - Except `.agents/` is special in that it holds the data associated with the audio. Chat logs, history, metadata, etc. Everything except what's needed to reproduce audio is gitignored by default. 
- There is a panel on the side that is like a file/directory explorer that lets you see all the audio files in the workspace and it is reflective of the actual file layout.
- You can open multiple audio files at once together and play them. 
  - A top level view that is relatively simple.
  - Then you have different views that let you see the audio in different ways.
- You can record the audio on your PC, or a microphone.
- There are basic edit capabilities.
- You can give feedback directly on the audio in any view
- An agent can control key elements of the UX to show things like audio that was just generated.
- There is a chat where you can specify what you want generated or edited, and it sees your feedback.
  - ElevenLabs through their MCP is one of the ways to generate audio
  - Generating audio through code might be another (TBD details)

## Non-Goals


## Principles

- The library is the tool. The CLI and any other surface are thin wrappers over it.
  