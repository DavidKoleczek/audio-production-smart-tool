`create-chatgpt-sfx` makes a sound effect with the ChatGPT Sound plugin and saves each take as a WAV file.
It needs the `codex` extra, Codex signed in with ChatGPT and the Sound plugin enabled. Check with
`list-audio-providers`. It runs no agent. Use `produce-audio --audio-provider chatgpt` for an agent to write the prompt.

```bash
audio-production create-chatgpt-sfx --name phones/desk --prompt "Rotary telephone ringing twice in a quiet room" --duration-seconds 10 --tab Phones
```

```python
from audio_production.lib import create_chatgpt_sfx

created = await create_chatgpt_sfx(
    name="phones/desk", prompt="Rotary telephone ringing twice in a quiet room", duration_seconds=10, tab="Phones"
)
```

## Arguments

- `--name`: Path under `.audio-production`, with or without `.wav`. The same name retakes the sound.
- `--prompt`: What to make. Required for a new sound.
- `--duration-seconds`: From 0.1 to 180 in steps of 0.1. Defaults to 5 for a new sound.
- `--loop`, `--no-loop`: Ask for a seamless loop in the prompt or leave that instruction out.
- `--takes`: From 1 to 4. Defaults to 1. Each take is a separate request.
- `--tab`: Show the takes in this app tab while they are being made.
- `--replace`: Overwrite the named file with a single take. Otherwise further takes are numbered.
- `--defaults`: Give a retake 5 seconds and no loop when those are left out, in place of its own.
- `--draft`: Fill the sound in without making it. It is kept as a form in the tab, or in the one shown without `--tab`, for
  the user to look over and have made in the app. Nothing is sent or charged.
- `--workspace`: The project directory. Defaults to the working directory.
- `--json`: Print the call and saved records as JSON.

A retake inherits the prompt, length and loop setting when omitted. A blocked or failed take stops the ones after it.

When it stops before every take is saved, as when it is interrupted, run the same command again: it goes on with the
takes already started and makes those that are left. In a command run by the agent of `produce-audio`, it waits about 90
seconds for the takes before it stops this way.

## Result

```
Saved phones/desk.wav: 10.00 s
```

The library returns `AudioCreated` with the call, records of saved takes and the tab when requested.
