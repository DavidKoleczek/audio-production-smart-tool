`list-audio` lists every audio file in a workspace's `.audio-production`, in name order, whoever put it there. Folders
are listed as well, in `--json` as `folders`. Hidden files and folders are left out. A workspace with no
`.audio-production` yet lists as empty.

```bash
audio-production list-audio
audio-production list-audio --workspace ~/projects/game --json
```

```python
from audio_production.lib import list_audio

listing = list_audio()
```

## Arguments

- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `AudioListing` returned): the listing as JSON instead of text, with each file's size in
  bytes, when it was last written, and its `tracks`, and every folder.

## Result

One line per audio file, with its size, and for a recording of the computer's audio, the programs that `save-track` and
`view-audio` take as `--track`. Then one line per folder with no audio in it.

```
- footsteps/gravel.wav: 212.4 KB
- music/theme.mp3: 3.1 MB
- recordings/PC 1.flac: 4.2 MB, tracks: Microsoft Edge, Spotify
- voice/: no audio
```
