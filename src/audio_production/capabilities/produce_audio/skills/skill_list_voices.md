`list-voices` lists the user's voices in ElevenLabs, for `create-elevenlabs-speech`: those they made, then those they
saved from its library. ElevenLabs's other voices are left out. It reads them from ElevenLabs each time, so a voice made
or saved there is in the next listing. It needs an ElevenLabs API key with access to Voices, in `ELEVENLABS_API_KEY` or
saved in the app settings, and costs nothing.

```bash
audio-production list-voices
```

```python
from audio_production.lib import list_voices

voices = list_voices()
```

When the user wants a voice they do not have, they save it from the library in ElevenLabs with its + button, or make one
there.

## Arguments

- `--json` (library: the `Voices` returned): the voices as JSON instead of text.

## Result

A line for each voice, with its name, its ID, whether the user made it or saved it, and what it is like. It says when a
voice takes `--clone-strength`, when it costs more than usual, and when its owner withdraws it.

```
- Harbor Master (Ab1Cd2Ef3Gh4Ij5Kl6Mn, made): An old sailor with a slow, gravelly voice. male, old, en-british.
- Ada - Warm and Clear (Op7Qr8St9Uv0Wx1Yz2Ab, saved): Made for audiobooks. female, en-american. Takes --clone-strength.
```

With `--json`, each also has its `preview_url`, a clip of the voice.
