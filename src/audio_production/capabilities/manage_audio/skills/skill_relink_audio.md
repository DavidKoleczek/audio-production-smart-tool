`relink-audio` finds the sounds and recordings that were renamed or moved outside the tool, as in a file manager or with
`git mv`, and links each to its chat, its record, its tracks, and the app's tabs again. An open app does this itself.

```bash
audio-production relink-audio
audio-production relink-audio --likely doors/slam.mp3
```

```python
from audio_production.lib import relink_audio

found = relink_audio()
found.relinked, found.likely
```

## Arguments

- `--likely`: A sound to link to the likely file an earlier call printed for it. Repeat it for each sound.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `AudioRelinking` returned): the result as JSON instead of text.

## Result

A sound is found by what its file holds, and a recording that has tracks by its size. A sound whose file was moved and
also changed is only likely to be the file with its file name, so it is linked when you pass it as `--likely`.

```
doors/slam.mp3 is now archive/heavy-slam.mp3
ui/coin.mp3 may be ui/final/coin.mp3. If it is, pass --likely "ui/coin.mp3"
```
