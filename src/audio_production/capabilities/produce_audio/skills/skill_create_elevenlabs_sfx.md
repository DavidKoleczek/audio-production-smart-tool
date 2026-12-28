`create-elevenlabs-sfx` makes one sound effect in ElevenLabs from the prompt you give it, and saves it into the
workspace's audio. It places the sound's node on the workspace's flow, runs it, waits for the takes, and saves each. It
takes about ten seconds, and several can run at once. It needs the `codex` or `claude` extra, and that agent provider
signed in to ElevenLabs: see `list-audio-providers`. To have an agent write the prompts, use `produce-audio`.

Every take is charged to the ElevenLabs account, for each second asked for, or at a fixed rate when no duration is.

```bash
audio-production create-elevenlabs-sfx --name doors/slam --prompt "Heavy wooden door slamming shut, deep resonant thud, faint frame rattle" --duration-seconds 1.5 --tab "Door slams"
audio-production create-elevenlabs-sfx --name doors/slam --prompt "Heavy oak door slamming shut, low boomy thud" --takes 2 --tab "Door slams"
```

```python
from audio_production.lib import create_elevenlabs_sfx

created = await create_elevenlabs_sfx(
    name="doors/slam", prompt="Heavy wooden door slamming shut, deep resonant thud", duration_seconds=1.5
)
```

A name is one sound. The same name again retakes it: the sound's own node changes to what you pass, keeps what you leave
out, and runs again beside its earlier takes. A sound renamed with `move-audio` goes by its new name, and its old name is
free for another sound.

## Arguments

- `--name`: The sound's name, which is the path in `.audio-production` it is saved at, such as `doors/slam`. The `.mp3`
  can be left out. The name of a file a sound was saved as, such as `doors/slam-2`, stands for that sound.
- `--prompt`: What ElevenLabs makes the sound from, at most 450 characters. Can be left out of a retake.
- `--duration-seconds`: From 0.5 to 30. ElevenLabs picks a length when a new sound has none.
- `--loop`, `--no-loop`: Whether the sound loops seamlessly. A new sound does not unless asked.
- `--prompt-influence`: How closely the sound follows the prompt, from 0 to 1. 0.3 for a new sound.
- `--takes`: How many takes to make, from 1 to 4. 1 when omitted.
- `--sfx-model`: The ElevenLabs model. `eleven_text_to_sound_v3` is the only one, and the default.
- `--tab`: Show the takes in the app's tab of this name, as `list-tabs` prints them, or in a new one when there is
  none. Pass the tab with the clips the sound goes with, also for a retake. The tab comes into view at once, with a
  player for each take that is on its way, after the sound's other takes or else after what the tab has. When the sound
  cannot be made they go, and so does a tab opened for it. Without `--tab` the sound shows in no tab.
- `--replace`: Save over the file `--name` names, with 1 take.
- `--new-flow`: Make a new flow in ElevenLabs, for this sound and those after it.
- `--defaults`: Give a retake ElevenLabs's default for each parameter left out, in place of its own, such as to have
  ElevenLabs pick the length of a sound that had one.
- `--draft`: Fill the sound in without making it. It is kept as a form in the tab, or in the one shown without `--tab`, for
  the user to look over and have made in the app. Nothing is sent or charged.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--agent-provider`: `codex` or `claude`, whose sign-in to ElevenLabs is used. Defaults to the first installed. No
  model runs on it.
- `--json` (library: the `AudioCreated` returned): everything that was made as JSON instead of text.

In a command run by the agent of `produce-audio`, what the user picked for the request stands in for what is omitted, and
the agent provider is the agent's.

## Result

A line for each take saved, and what the takes cost. A sound's first and only take is saved under its name, and any
others under the name and the next number.

```
Saved doors/slam-2.mp3: 1.52 s
Saved doors/slam-3.mp3: 1.49 s
Used <n> credits.
```

When it stops before the takes are saved, as when it is interrupted, run the same command again: it goes on with the
takes already started, which are not charged again. Exits 1 when nothing was made, as when the account's credits do not
cover the sound.

With `--json`: `call`, with the `prompt`, the `parameters`, the `node_url`, and the `takes`; `saved`, the record of each
file; `credits`, the account's before the sound was made; and `tab`.
