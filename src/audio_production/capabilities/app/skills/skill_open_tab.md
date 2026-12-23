`open-tab` opens a tab in the app on some of a workspace's audio, and shows it. Use it to show the user audio, such as
the files just made, side by side. With `--tab` it changes a tab that is open instead: its files, its name, or
whether it is the one shown. Add a file to the open tab that has the clips it goes with, as `list-tabs` prints them, and
open a new one when it goes with none. `create-elevenlabs-sfx` does the same for the sound it makes with its `--tab`.

An app open on the workspace shows the change within a second or so, and one opened later opens on it. `open-tab`
opens no app: `app` and `mcp`'s `open_app` tool do. The app shows one workspace, which the user can switch, so the tab
shows only while the app is on this one.

The user changes the same tabs in the app. A change of theirs made at the same time as this one is kept, on top of it.

```bash
# a new tab on two files, which the app shows
audio-production open-tab --name "Door slams" --audio doors/slam-1.wav --audio doors/slam-2.wav

# add a file to the tab with the id 3, after the ones it has
audio-production open-tab --tab 3 --add --audio doors/slam-3.wav

# replace the files of the tab with the id 3, and leave the tab the user is on in view
audio-production open-tab --tab 3 --audio doors/slam-3.wav --no-focus

# show the tab with the id 3 as it is
audio-production open-tab --tab 3
```

```python
from audio_production.lib import open_tab

tab = open_tab(audio=["doors/slam-1.wav", "doors/slam-2.wav"], name="Door slams")
open_tab(tab=tab.id, audio=["doors/slam-3.wav"], add=True, focus=False)
```

## Arguments

- `--audio`: An audio file's path in `.audio-production`, as `list-audio` prints it. Repeat it for each file, in the
  order they show. With `--tab`, the files replace the ones the tab has, and omitting it leaves them. The library takes
  a list as `audio`.
- `--add`: Put the files after the ones `--tab` has, in place of replacing them.
- `--name`: The tab's name. When omitted, a new tab is named `Tab` and its number, and `--tab` keeps its name.
- `--tab`: The id of an open tab to change, as `list-tabs` prints it. When omitted, a new tab opens after the one
  shown.
- `--focus`: Whether the tab becomes the one shown, which is the default. Pass `--no-focus` to leave the one shown in
  view.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--json` (library: the `AppTab` returned): the tab as JSON instead of text, with its `id`, its `name`, its `audio`,
  and in `new` whether a sound was made for it since the user last clicked or left it.

## Result

The tab as kept: its id, its name, and its files. Keep the id to change or close the tab later.

```
3: Door slams: doors/slam-1.wav, doors/slam-2.wav
```
