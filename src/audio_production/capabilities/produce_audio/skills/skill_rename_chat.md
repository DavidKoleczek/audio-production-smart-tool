`rename-chat` gives a chat in the app another name. A chat is a `produce-audio` request and those that went on from it. Its
agent names it as it starts. Until then it goes by the first line of its first prompt.

```bash
audio-production rename-chat --name "Menu clicks" --run 20261221-142301-a1b2c3
```

```python
from audio_production.lib import rename_chat

rename_chat(name="Menu clicks", run_id="20261221-142301-a1b2c3")
```

## Arguments

- `--name`: What to call the chat.
- `--run` (library: `run_id`): The ID of any run in the chat, which `produce-audio` and `read-audio-activity` print. An
  agent `produce-audio` started can leave it out for its own chat, which then keeps a name it already has. When the user
  asks that agent for another name, pass it.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio. Defaults
  to the working directory.

## Result

Prints the name the chat goes by, and exits 0. The app shows it within a second or so, and `read-audio-activity --json`
has it in `chat_names`. It can be renamed while its agent works. Exits 1 when the workspace has no such run.
