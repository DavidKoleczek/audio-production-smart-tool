`move-folder` renames a folder of the workspace's audio, or moves it into another, with everything in it. What is kept
for each audio file in it goes with the file, as with `move-audio`.

```bash
audio-production move-folder --name doors --new-name props/doors
```

```python
from audio_production.lib import move_folder

move_folder(name="doors", new_name="props/doors")
```

## Arguments

- `--name`: The folder's path in `.audio-production`.
- `--new-name`: The path to give it.
- `--numbered`: When the name is taken, use the next free one, such as `doors (2)`. It is refused otherwise.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.

## Result

The path the folder has now.

```
props/doors
```
