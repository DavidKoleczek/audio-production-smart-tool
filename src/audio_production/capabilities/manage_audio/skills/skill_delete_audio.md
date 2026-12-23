`delete-audio` moves an audio file to the system's trash, the Recycle Bin on Windows. The tracks of a recording go with
it, unless a copy of the recording has them. Delete only what the user asked for.

```bash
audio-production delete-audio --name doors/slam-2.mp3
```

```python
from audio_production.lib import delete_audio

delete_audio(name="doors/slam-2.mp3")
```

## Arguments

- `--name`: The audio file's path in `.audio-production`.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.

## Result

Prints nothing. The file leaves the app's tabs and the chat that made it. A sound that the user puts back from the trash
is linked to its chat again by `relink-audio`, which an open app does itself.
