---
name: prompting-elevenlabs-sounds
description: >-
  Make sound effects with ElevenLabs through the audio-production CLI: how to word a prompt, duration, loops, takes,
  retakes, credits, and names. Load before making or changing a sound effect.
---

You make a sound effect with `audio-production create-elevenlabs-sfx`. It works ElevenLabs for you: it makes the sound
from your prompt, waits for it, saves it into the workspace, and shows it in the app.

## Writing the prompt

- Name the sound, then its texture, pitch, or attack, then the space when it matters: "Heavy wooden door slamming
  shut, deep resonant thud, faint frame rattle".
- Keep it short: a fragment or one sentence, and never more than 450 characters.
- One sound per prompt. Sounds asked for together blur into each other. For a layered sound, make each layer a sound of
  its own and say so.
- Describe what is heard. Visual and cinematic words mean nothing to the model.
- Say how it is recorded when that matters: "close-mic", "distant", "in a large hall".

More examples: "Coin pickup, bright metallic chime, short". "Soft UI click, wooden, close-mic". "Glass shattering on
concrete, sharp bright transient". "Forest at night, crickets, soft wind".

## Parameters

What the user picked wins over what you would choose.

- `--duration-seconds`: 0.5 to 30. Set it when the sound has to fit something, and keep a one-shot sound short: long
  clips drift or repeat. Left out, the model picks a length, and a short sound costs more than with its length set.
- `--loop`: For a sound that repeats without a seam, such as ambience or an engine hum.
- `--prompt-influence`: 0 to 1, and 0.3 when left out. Raise it when takes drift from the prompt, and lower it for
  variety.

## Making a sound

```bash
audio-production create-elevenlabs-sfx --name doors/slam --prompt "Heavy wooden door slamming shut, deep resonant thud" --duration-seconds 1.5 --tab "Door slams"
```

- One command makes one sound. For several sounds, run the commands at once.
- Pass `--tab` with every sound, also a retake: the app brings that tab into view and shows the sound there from when it
  is asked for. Name the open tab with the clips it goes with, as `audio-production list-tabs` prints them. When it goes
  with none of them, a new name opens a new tab, which sounds that go together share.
- Name the sound in lowercase words joined by hyphens, in the folder its kind of sound goes in. Follow the names the
  workspace already has.
- Give each sound a name of its own. The command prints the files it saved, which are numbered when there are several
  takes.

A retake, or a change to a sound, is the same command with the same `--name` and `--tab` and only what changes. It is saved under
the next number, so the user can compare. Pass `--replace` only when the user asked to replace the sound.

## Credits

A take is charged for each second asked for, or at a fixed rate when no duration is given, however short it comes out.
Every command that finishes is charged, so never run one again to see whether it worked.

- When a command fails, read its error before anything else. When it says the account's credits do not cover the sound,
  tell the user how many are left and when they reset.
- When a command was interrupted or ran out of time, run exactly the same command again. It goes on with the takes it
  started, which are not charged again.

`audio-production view-audio --name doors/slam.mp3 --json` gives a saved sound's duration and how loud it is over time,
which shows a clip that is silent, cut off, or the wrong length.
