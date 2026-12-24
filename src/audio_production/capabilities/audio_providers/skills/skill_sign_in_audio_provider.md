`sign-in-audio-provider` signs an agent provider in to ElevenLabs, once for every workspace. It opens a browser and
returns once the user is done there. The agent provider's own runtime signs in, so its CLI does not have to be installed.

```bash
audio-production sign-in-audio-provider --agent-provider codex
```

```python
from audio_production.lib import sign_in_audio_provider

sign_in_audio_provider(agent_provider="codex")
```

Reach for it when `list-audio-providers` says an agent provider is not signed in. Ask the user to run it in a terminal,
since they sign in to their ElevenLabs account in the browser.

## Arguments

- `--agent-provider`: The agent provider to sign in, `codex` or `claude`. Defaults to the first installed one, in that
  order.
- `--audio-provider`: The service to sign in to. The default is `elevenlabs`. With `chatgpt` this checks the existing Codex connection. Sign in with `codex login` and enable the Sound plugin.

## Result

What the agent provider's runtime prints as it signs in, then which agent provider is signed in. Exits 1 when it was not.

```
codex is signed in to elevenlabs.
```
