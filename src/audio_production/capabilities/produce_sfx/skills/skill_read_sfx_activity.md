`read-sfx-activity` reads what the agents `produce-sfx` runs in a workspace did: each request, what its agent said
and called, and how each run ended. Use it to follow runs started with `--detach`, passing the cursor it prints to
read only what came since.

```bash
audio-production read-sfx-activity
audio-production read-sfx-activity --after 20261221-142301-a1b2c3:5120
```

```python
from audio_production.lib import read_sfx_activity

activity = read_sfx_activity()
later = read_sfx_activity(after=activity.cursor)
```

## Arguments

- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--after`: The cursor an earlier call printed, to read only the events since.
- `--json` (library: the `SfxActivity` returned): everything below as JSON instead of text.

## Result

A line for each event that has text, with its run's ID, each run's together. Then the runs going and the cursor to
pass next.

```
2026-12-21 14:23:01 20261221-142301-a1b2c3 started: Making sound effects with gpt-6.3-astra, as run 20261221-142301-a1b2c3.
2026-12-21 14:23:09 20261221-142301-a1b2c3 tool_call: Bash {"command": "audio-production create-elevenlabs-sfx --name doors/slam --prompt \"Heavy wooden door slamming shut\" --duration-seconds 1.5"}
2026-12-21 14:23:31 20261221-142301-a1b2c3 message: I made a 1.5 second door slam and saved it as doors/slam.mp3.
2026-12-21 14:23:31 20261221-142301-a1b2c3 finished: Done. Used 1,204 output tokens.
Runs going: none. To read only what comes next, pass --after 20261221-142301-a1b2c3:5120
```

With `--json`:

- `runs`: every run, oldest first, with its prompt, its `request`, its `session_id`, its `chat`, which is the ID of
  the first run of the chat it is in, its `status`, and its `usage`.
  Several are `running` when several agents work at once.
- `events`: the events `produce-sfx --json` prints as a run goes, for every run, or those after `--after`. Each has
  its `run_id`.
- `calls`: every ElevenLabs call `create-elevenlabs-sfx` made, each one run of one node of the flow. It has the
  `prompt`, the `parameters`, the `model`, the sound's name as `label`, the `node_url`, the `run_id` and `tool_call_id` it came
  from when an agent made it, `resumed_by`, the later tool calls that went on with it, its `status`, when ElevenLabs was
  asked, as `time`, and was `finished`, and its `takes`, of which it has none until ElevenLabs starts them. A take has
  its `status`, its `credits`, its `duration_seconds`, the `files` saved from it, and whether they were all `deleted`.
- `chat_names`: the name of each chat that was given one, by the ID of its first run.
- `flow`: the flow new sounds go on, with its `url` in ElevenLabs.
- `credits`: the account's credits `used` and `limit`, as they were before the last sound, and when.
- `cursor`.
