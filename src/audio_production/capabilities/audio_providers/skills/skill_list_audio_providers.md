`list-audio-providers` lists the services agents make audio with, which is ElevenLabs, and whether each agent provider
is signed in to each. Agents reach a service only through its MCP server. It connects to each to ask, so it takes a few
seconds.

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
- elevenlabs: MCP server https://api.elevenlabs.io/v1/mcp
  - codex: signed in
  - claude: not signed in. Sign in with `audio-production sign-in-audio-provider --audio-provider elevenlabs --agent-provider claude`
```
