`list-agent-providers` says which agent providers the model-backed capabilities can run through on this machine:
whether each is installed, whether it is signed in, and how. It starts each one's runtime to ask, so it takes a second
or two.

```bash
audio-production list-agent-providers
audio-production list-agent-providers --json
```

```python
from audio_production.lib import list_agent_providers

providers = list_agent_providers()
```

Reach for it when a run fails because its agent provider has no credentials, or before the first run on a machine.

## Arguments

- `--json` (library: the `AgentProviders` returned): the agent providers as JSON instead of text.

## Result

One line per agent provider: how it is signed in, in the runtime's own words and never the account's email, or what
keeps it from running and how to fix that.

```
- codex: signed in with ChatGPT
- claude: installed, not signed in. The Claude Agent SDK has no credentials. Set ANTHROPIC_API_KEY ...
```
