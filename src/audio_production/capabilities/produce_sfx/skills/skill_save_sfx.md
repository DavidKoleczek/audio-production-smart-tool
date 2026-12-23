`save-sfx` saves one take ElevenLabs made into the workspace's audio, and keeps a record of what made it.
`create-elevenlabs-sfx` saves the takes it makes, so this is for a take made another way, such as in ElevenLabs itself,
or to save one again. The file is downloaded and decoded before it is kept, so only audio is saved.

```bash
audio-production save-sfx --take Ab1Cd2Ef3Gh4Ij5Kl6Mn --name doors/slam.mp3
audio-production save-sfx --take Ab1Cd2Ef3Gh4Ij5Kl6Mn --name doors/slam.mp3 --replace
```

```python
from audio_production.lib import save_sfx

record = save_sfx(name="doors/slam.mp3", take="Ab1Cd2Ef3Gh4Ij5Kl6Mn")
```

## Arguments

- `--name`: The path in `.audio-production` to save it at, with forward slashes. It ends in the take's own extension,
  which is `.mp3`.
- `--take`: The take's `generation_id`, for one `create-elevenlabs-sfx` made in the workspace, as
  `read-sfx-activity --json` lists it. It is downloaded from the link ElevenLabs gave then, which stops working after a
  day or two.
- `--url`: In place of `--take`, for a take made another way: its `download_url` or `fallback_download_url` from
  ElevenLabs, whole. Links to anywhere else are refused. In a shell, quote it so that its `&` are not read as the
  shell's own. Windows' `cmd.exe` reads them so even in quotes when the tool is run through a `.cmd` file.
- `--replace`: Save over audio that has the name. Without it a name that exists is refused.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `SfxRecord` returned): the record as JSON instead of text.

## Result

The name it was saved under and its duration.

```
Saved doors/slam.mp3: 1.52 s
```

The record is kept in `.audio-production/.agents/sfx/records/<name>.json`, which a project commits. It has the take's
ids, the duration, and, when `create-elevenlabs-sfx` made the take, the prompt, the parameters, the model, the flow,
the node, and the credits it cost.
