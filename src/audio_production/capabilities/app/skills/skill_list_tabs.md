`list-tabs` lists the tabs open in the app for a workspace's audio, in the order they show. A tab is a named set of
audio files, played from one list. The tabs are kept for the workspace, so they list whether or not an app is open on
it.

```bash
audio-production list-tabs
audio-production list-tabs --workspace ~/projects/game --json
```

```python
from audio_production.lib import list_tabs

tabs = list_tabs()
tabs.active, [(tab.id, tab.name, tab.audio) for tab in tabs.tabs]
```

## Arguments

- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `AppTabs` returned): the tabs as JSON instead of text, each with its `id`, its `name`, its
  `audio`, and in `new` whether a sound was made for it since the user last clicked or left it, and in `active` the id
  of the tab shown.

## Result

One line per tab: its id, its name, and its files. The tab shown is marked. `open-tab` and `close-tab` take the id.

```
- 1: Footsteps (shown): footsteps/gravel.wav, footsteps/grass.wav
- 2: Tab 2: no audio
```
