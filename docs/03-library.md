# Library overview

Every capability of Audio Production lives in `audio_production.lib`. The CLI and the stdio MCP adapter (`audio_production.adapters.mcp`) are thin wrappers over it.

## Conventions

- `workspace: Path | None = None`: Accepted by every function that works on project audio. Defaults to the current working directory (except `app_server`, which defaults to the last opened workspace). Passing a path to `.audio-production` resolves to its parent workspace. See [Workspaces](features/workspaces.md).
- `AudioProductionError` (from `audio_production.schemas`): Raised on recoverable failures with a message and a stable `reason: str | None` attribute. A workspace path that is not a directory raises `no-such-workspace`.

## Capabilities

Detailed signatures, return fields, and error reasons are on each feature page:

- [Producing audio](features/produce-audio.md#python-api): `produce_audio`, `Run`, `steer_audio`, `cancel_audio`, `read_audio_activity`, `rename_chat`, `stopped_by_signals`.
- [Sound effects](features/sound-effects.md#python-api): `create_elevenlabs_sfx`, `create_chatgpt_sfx`, `save_sfx`.
- [Speech](features/speech.md#python-api): `list_voices`, `create_elevenlabs_speech`.
- [Recording](features/recording.md#python-api): `record_audio`, `Recording`, `save_track`, `list_recording_devices`.
- [Speech to text](features/speech-to-text.md#python-api): `speech_to_text`.
- [App](features/app.md#python-api): `app_server`, `AppServer`, `app_view`, and `audio_production.adapters.mcp.run_stdio`.
- [Tabs](features/tabs.md#python-api): `open_tab`, `list_tabs`, `close_tab`.
- [Audio management](features/audio-management.md#python-api): `list_audio`, `view_audio`, `import_audio`, `move_audio`, `copy_audio`, `delete_audio`, `create_folder`, `move_folder`, `delete_folder`, `relink_audio`.
- [Providers](features/providers.md#python-api): `list_agent_providers`, `list_audio_providers`, `sign_in_audio_provider`, `list_intelligence_models`, `elevenlabs_api_key_status`, `save_elevenlabs_api_key`, `clear_elevenlabs_api_key`.

## Manifest, skill, and version

Smart Tool metadata and self-documentation helpers in `audio_production.lib`:

```python
def load_manifest() -> Manifest: ...
def skill(capability: str | None = None) -> str: ...
def version() -> str: ...
```

- `load_manifest` parses the packaged `SMART_TOOL.md` into `Manifest` (`smart_tool_format`, `name`, `version`, `description`, `use_cases`, `platforms`, `requires`, and Markdown `body`).
- `skill` returns the rendered tool skill (manifest body, `requires` prerequisites, capability list, package path, repository URL, and version), or one capability's skill when `capability` is named. Raises `no-such-capability` for unknown names.
- `version` returns the installed package version string from package metadata.

Capabilities are registered in `CAPABILITIES` in `audio_production.core.skill` as `Capability` named tuples:

```python
class Capability(NamedTuple):
    name: str
    summary: str
    model_backed: bool
    skill: str
    resources: tuple[str, ...] = ()
```

- `name` and `summary`: Command name and one-line summary in the tool's capability list.
- `model_backed`: Whether the capability calls an AI model (`model-backed` vs `deterministic`).
- `skill`: Package-relative path to the capability's Markdown skill body (without frontmatter, title, or kind line).
- `resources`: Package-relative paths listed under `<skill_resources>` when non-empty.
