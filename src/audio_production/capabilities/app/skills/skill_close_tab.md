`close-tab` closes a tab in the app. Its audio files stay where they are. When the tab was the one shown, the tab
after it is shown, or the one before when it was the last. An app open on the workspace shows the change within a
second or so.

```bash
audio-production close-tab --tab 3
```

```python
from audio_production.lib import close_tab

closed = close_tab(tab="3")
```

## Arguments

- `--tab`: The tab's id, as `list-tabs` prints it.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `AppTab` returned): the tab closed as JSON instead of text.

## Result

The tab as it was: its id, its name, and its files.

```
3: Door slams: doors/slam-1.wav, doors/slam-2.wav
```
