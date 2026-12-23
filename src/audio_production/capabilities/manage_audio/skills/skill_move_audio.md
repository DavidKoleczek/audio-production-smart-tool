`move-audio` renames an audio file, or moves it to another folder of the workspace's audio. Use it in place of a shell
command, so what is kept for the file goes with it: the chat and the prompt a sound was made with, its record, the
tracks of a recording, and the app's tabs it is in.

```bash
audio-production move-audio --name doors/slam.mp3 --new-name doors/heavy-slam.mp3
audio-production move-audio --name doors/slam.mp3 --new-name archive/
```

```python
from audio_production.lib import move_audio

moved = move_audio(name="doors/slam.mp3", new_name="doors/heavy-slam")
moved.new_name
```

## Arguments

- `--name`: The audio file's path in `.audio-production`.
- `--new-name`: The path to give it. The extension stays the same and can be left out. A path that ends in a slash is
  a folder to move it into. Folders that are not there are made.
- `--numbered`: When the name is taken, use the next free one, such as `slam (2).mp3`. It is refused otherwise.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.

## Result

The path the file has now. The next take of a renamed sound is saved under its new name.

```
doors/heavy-slam.mp3
```
