`view-audio` prints one audio file's duration. With `--json` it also prints the file's waveform as peaks: `--bins`
numbers from 0 to 1, each the loudest sample of one slice of the file, in order. The slices are all as long as each
other, so the peaks show where the file is loud and where it is silent.

```bash
audio-production view-audio --name footsteps/gravel.wav
audio-production view-audio --name music/theme.mp3 --bins 50 --json
audio-production view-audio --name "recordings/PC 1.flac" --track Spotify --json
```

```python
from audio_production.lib import view_audio

view = view_audio(name="music/theme.mp3", bins=50)
view.duration_seconds, view.peaks
```

## Arguments

- `--name`: The audio file's path in `.audio-production`.
- `--bins`: How many peaks the waveform has. Defaults to 200.
- `--track`: For a recording of the computer's audio, a program that played in it, as `list-audio` prints it, to view
  what that program played. It is as long as the recording, and silent where the program was. Defaults to the whole.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `AudioView` returned): the file's name, its duration in seconds, and its peaks as JSON
  instead of text.

## Result

The file's name and its duration in seconds.

```
music/theme.mp3: 94.37 s
```
