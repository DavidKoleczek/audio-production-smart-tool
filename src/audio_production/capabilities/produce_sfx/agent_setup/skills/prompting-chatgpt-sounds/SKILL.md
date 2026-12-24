---
name: prompting-chatgpt-sounds
description: Write a sound effect prompt for ChatGPT Sound.
---

Describe the source, action, surroundings and listening distance. Give events in order with times in seconds when timing matters. Leave time for the last sound to decay. For an isolated effect ask for the source alone.

Pick a duration in tenths of a second. For a loop, describe the sound at the seam and pass `--loop`. Check that the end joins the beginning.

For example, for a rotary telephone, ask for two bursts of mechanical twin bells at 0 and 6 seconds, each lasting 2 seconds, with the bells ringing out into a quiet room. Ask for 10 seconds.

Make the sound with `audio-production create-chatgpt-sfx`. A sound can take several minutes. When the command says a take is still being made, or that some takes are left, run exactly the same command again to go on with them. Reword the prompt when Sound blocked it.
