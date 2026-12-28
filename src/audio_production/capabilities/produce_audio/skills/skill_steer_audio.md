`steer-audio` sends a message to an agent `produce-audio` started in a workspace while it works, from any process, such
as for a run started with `--detach`. The process running the agent delivers it within a second or so. It cannot
change a call already sent to the audio provider. Once the run has ended, send the message as the prompt of `produce-audio`,
which goes on in the same session.

```bash
audio-production steer-audio --message "Make the second one shorter."
audio-production steer-audio --message "Make the second one shorter." --run 20261221-142301-a1b2c3
```

```python
from audio_production.lib import steer_audio

steer_audio(message="Make the second one shorter.")
```

## Arguments

- `--message`: What the agent should do.
- `--reference` (library: the list `references`): A file for the agent to work from, as `produce-audio` takes it. Repeat it
  for each file.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.
- `--origin`: Who asked, such as `app`.
- `--run` (library: `run_id`): The run's ID, which `produce-audio` and `read-audio-activity` print. Needed only when
  several agents are working in the workspace.

## Result

Prints nothing and exits 0 once the message is left for the run. The run's events then have a `steered` event, which
says whether it was delivered. Exits 1 when the run is not going.
