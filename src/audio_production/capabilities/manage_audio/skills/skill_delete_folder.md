`delete-folder` moves a folder of the workspace's audio to the system's trash, the Recycle Bin on Windows, with the audio
in it. A file in it that is not audio is never deleted, and the folder then stays to hold it. Delete only what the user
asked for.

```bash
audio-production delete-folder --name doors
```

```python
from audio_production.lib import delete_folder

left = delete_folder(name="doors")
```

## Arguments

- `--name`: The folder's path in `.audio-production`.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.

## Result

The path of each file that was left, or nothing when the folder is gone.

```
doors/notes.txt
```
