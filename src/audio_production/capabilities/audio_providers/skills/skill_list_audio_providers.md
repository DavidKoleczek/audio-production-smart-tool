`list-audio-providers` checks access to ElevenLabs through each agent provider and to the ChatGPT Sound plugin through Codex. The Codex connection serves both agents.

```bash
audio-production list-audio-providers
audio-production list-audio-providers --json
```

```python
from audio_production.lib import list_audio_providers

providers = list_audio_providers()
```

Reach for it when a run fails because its agent provider is not signed in to a service, or before the first run on a
machine. The person runs the sign-in command in a terminal, once, since it opens a browser. See `sign-in-audio-provider`.

## Arguments

- `--json` (library: the `AudioProviders` returned): the audio providers as JSON instead of text.

## Result

One line per audio provider with its MCP server, then one per agent provider: signed in, the command that signs it in,
or why it was not asked.

```
- chatgpt: MCP server connector_openai_audiogen
  - codex: signed in
- elevenlabs: MCP server https://api.elevenlabs.io/v1/mcp
  - codex: signed in
  - claude: not signed in. Sign in with `audio-production sign-in-audio-provider --audio-provider elevenlabs --agent-provider claude`
```
