# CLI overview

The `audio-production` CLI is a thin wrapper over the [Python library](03-library.md): one command per capability, using dashes in place of underscores for command and option names.

## Help and version

```text
audio-production --version          print distribution name and installed version (-V)
audio-production -h                 terse summary of commands
audio-production --help             the tool's skill (same output as lib.skill())
audio-production <command> -h       terse summary of one command
audio-production <command> --help   that command's skill (same output as lib.skill("<command>"))
```

## Conventions

- `--workspace <dir>`: Available on every command that operates on a workspace. Defaults to the current working directory (except `app`, which defaults to the last opened workspace).
- `--name` and audio paths: Paths inside `.audio-production/` using forward slashes, such as `footsteps/gravel.wav`.
- `--json`: Prints structured JSON to stdout instead of plain text.
- Exit codes: `0` on success, `1` when the library raises `AudioProductionError` (error message printed to stderr) or a command-specific failure occurs, and `2` for invalid CLI syntax.

## Commands

Full flags, output behavior, and command-specific exit codes live on each feature page:

- [Producing audio](features/produce-audio.md#cli): `produce-audio`, `steer-audio`, `cancel-audio`, `read-audio-activity`, `rename-chat`.
- [Sound effects](features/sound-effects.md#cli): `create-elevenlabs-sfx`, `create-chatgpt-sfx`, `save-sfx`.
- [Speech](features/speech.md#cli): `list-voices`, `create-elevenlabs-speech`.
- [Recording](features/recording.md#cli): `record-audio`, `save-track`, `list-recording-devices`.
- [Speech to text](features/speech-to-text.md#cli): `speech-to-text`.
- [App](features/app.md#cli): `app`, `mcp`.
- [Tabs](features/tabs.md#cli): `open-tab`, `list-tabs`, `close-tab`.
- [Audio management](features/audio-management.md#cli): `list-audio`, `view-audio`, `import-audio`, `move-audio`, `copy-audio`, `delete-audio`, `create-folder`, `move-folder`, `delete-folder`, `relink-audio`.
- [Providers](features/providers.md#cli): `list-agent-providers`, `list-audio-providers`, `sign-in-audio-provider`, `list-intelligence-models`.

## Metadata

### `manifest`

Prints the tool's `SMART_TOOL.md` manifest as JSON.

```bash
audio-production manifest
```
