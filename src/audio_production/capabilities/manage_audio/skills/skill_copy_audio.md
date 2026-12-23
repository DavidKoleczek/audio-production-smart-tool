`copy-audio` copies an audio file to another path in the workspace's audio. A copy of a sound is linked to the same chat
and prompt, and a copy of a recording has its tracks.

```bash
audio-production copy-audio --name doors/slam.mp3 --new-name doors/slam-trimmed.mp3
```

```python
from audio_production.lib import copy_audio

copied = copy_audio(name="doors/slam.mp3", new_name="doors/slam-trimmed")
copied.new_name
```

## Arguments

- `--name`: The audio file's path in `.audio-production`.
- `--new-name`: The copy's path. The extension stays the same and can be left out. A path that ends in a slash is a
  folder to copy it into. Folders that are not there are made.
- `--numbered`: When the name is taken, use the next free one, such as `slam (2).mp3`. It is refused otherwise.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.

## Result

The copy's path.

```
doors/slam-trimmed.mp3
```
