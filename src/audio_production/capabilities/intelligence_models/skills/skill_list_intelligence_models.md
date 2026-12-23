`list-intelligence-models` lists the models a model-backed capability can run on. Pass the choice to the capability as
`--agent-provider`, `--model`, and `--reasoning-effort`. A capability also takes any other model its agent provider
knows by name.

```bash
audio-production list-intelligence-models
audio-production list-intelligence-models --json
```

```python
from audio_production.lib import list_intelligence_models

listing = list_intelligence_models()
```

## Arguments

- `--json` (library: the `IntelligenceModels` returned): the listing as JSON instead of text.

## Result

The default as flags, then one line per model of the installed agent providers: its agent provider, its ID, its label,
the reasoning efforts it takes, and `hearing` when it can listen to audio.

```
Default: --agent-provider codex --model gpt-6.3-astra --reasoning-effort medium

- codex gpt-6.3-astra (GPT-6.3 Astra): low, medium, high, xhigh, max, ultra, persistent; hearing
- claude claude-opus-5-6 (Claude Opus 5.6): low, medium, high, xhigh, max
```
