`cancel-audio` stops an agent `produce-audio` started in a workspace, from any process. The process running the agent
stops it within a second or so, and the run ends as `cancelled`. What the agent saved is kept. Takes ElevenLabs already
started are still made and charged, and stay on their nodes. Sound may also finish a submitted take.

```bash
audio-production cancel-audio
audio-production cancel-audio --run 20261221-142301-a1b2c3
```

```python
from audio_production.lib import cancel_audio

cancel_audio()
```

## Arguments

- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--run` (library: `run_id`): The run's ID, which `produce-audio` and `read-audio-activity` print. Needed only when
  several agents are working in the workspace.

## Result

Prints nothing and exits 0 once the run is asked to stop. `read-audio-activity` shows when it has. Exits 1 when the run
is not going.
