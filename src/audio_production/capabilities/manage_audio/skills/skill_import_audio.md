`import-audio` copies audio files, and folders of them, from anywhere on the machine into the workspace. The files stay
where they were as well.

```bash
audio-production import-audio ~/Downloads/rain.wav ~/samples/doors --folder ambience
audio-production import-audio trailer.mp4
```

```python
from pathlib import Path

from audio_production.lib import import_audio

imports = import_audio(paths=[Path("rain.wav")], folder="ambience")
imports.audio, imports.refused
```

## Arguments

- The files and folders to bring in. A folder comes in under its own name with the folders in it, and of its files only
  the audio. A file of another kind that has audio in it, such as a video, comes in as a FLAC when it is named itself.
- `--folder`: The folder in `.audio-production` to put them in. Defaults to its top.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `AudioImports` returned): the new audio files, the folders made, and what was refused with why.

## Result

The path of each new audio file. A name that was taken is numbered. What was left out is on stderr with why. Exits 1 when
nothing came in.

```
ambience/rain.wav
ambience/doors/creak.wav
```
