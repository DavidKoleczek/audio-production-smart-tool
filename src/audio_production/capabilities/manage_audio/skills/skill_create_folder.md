`create-folder` makes a folder in the workspace's audio, and any above it that is not there. The commands that save,
move, and import audio make the folders they need, so this is for an empty one.

```bash
audio-production create-folder --name doors/heavy
```

```python
from audio_production.lib import create_folder

create_folder(name="doors/heavy")
```

## Arguments

- `--name`: The folder's path in `.audio-production`.
- `--numbered`: When the name is taken, use the next free one, such as `heavy (2)`. It is refused otherwise.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.

## Result

The folder's path.

```
doors/heavy
```
