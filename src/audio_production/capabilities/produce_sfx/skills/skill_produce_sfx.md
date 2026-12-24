`produce-sfx` makes sound effects with an agent and ElevenLabs or ChatGPT. The agent writes each prompt, calls
`create-elevenlabs-sfx` or `create-chatgpt-sfx`, and checks the saved sounds. Each sound appears in an app tab
as it is requested. Check setup with `list-audio-providers`.

A request goes on in the last chat unless told otherwise. Any number of agents work in a workspace at once, each in a
chat of its own, and a chat takes one request at a time. ElevenLabs charges its account
for each second asked for, or at a fixed rate when no duration is.

```bash
audio-production produce-sfx "A heavy wooden door slamming shut, for the cellar." --duration-seconds 1.5
audio-production produce-sfx "Deeper, with less rattle. Two takes." --takes 2
audio-production produce-sfx "A rotary telephone ringing twice." --audio-provider chatgpt --duration-seconds 10
audio-production produce-sfx "Footsteps on gravel, four variations." --resume-session false --detach
audio-production produce-sfx "The door in this picture, creaking like the clip." --reference door.png --reference creak.wav
```

```python
from audio_production.lib import produce_sfx

run = await produce_sfx(prompt="A heavy wooden door slamming shut, for the cellar.", duration_seconds=1.5)
result = await run.result()
```

## Arguments

- `PROMPT`: What you want, for the agent.
- `--workspace`: The top-level directory of the user's project, where the agent runs and whose `.audio-production`
  holds the audio. Defaults to the working directory.
- `--reference` (library: the list `references`): A file for the agent to work from, such as an image, a script, or a
  clip. Repeat it for each file. The agent decides how to use each. The audio provider receives the agent's prompt and settings. An agent whose model does not hear cannot listen to a clip.
- `--audio-provider`: `elevenlabs` or `chatgpt`. Defaults to the last audio provider in the chat or ElevenLabs for a new chat. The agent also uses the other one when the request asks for it. ChatGPT requires Codex signed in with ChatGPT and Sound enabled, even when Claude directs the work. ChatGPT saves WAV files. Duration is 0.1 to 180 seconds in steps of 0.1. Looping is a prompt instruction. Leave out `--sfx-model`, `--prompt-influence` and `--new-flow` for ChatGPT.
- `--sfx-model`: The ElevenLabs model each sound is made with. `eleven_text_to_sound_v3` is the only one, and the
  default.
- `--duration-seconds`, `--loop`, `--prompt-influence`: What each sound of the request is made with: its length, from
  0.5 to 30 for ElevenLabs, whether it loops seamlessly, and how closely it follows its prompt, from 0 to 1. The agent's own choice
  when omitted.
- `--takes`: How many takes of each sound to make, from 1 to 4. 1 when omitted, unless the prompt asks for more.
- `--new-flow`: Make a new flow in ElevenLabs and work on it from now on. The workspace's first flow is made without
  it, named after the workspace's folder.
- `--chat`: The ID of any run in the chat to go on in. Defaults to the last chat. A chat whose agent is at work is
  refused.
- `--resume-session`: `true` to go on in the chat's last session, so the agent remembers the conversation, `false` to
  start a new one, or a session ID. `true` by default, which starts a session when there is none. Without `--chat`,
  `false` starts a new chat, also beside an agent at work.
- `--agent-provider`: `codex` or `claude`. Defaults to the resumed session's, else the first installed. Naming
  another than the last session's starts a new session in the chat, whose agent is told what was said and made there.
- `--model`, `--reasoning-effort`: The agent's model and its effort. See `audio-production list-intelligence-models`,
  which also says which models hear what they made.
- `--timeout-seconds`: How long the agent may work. No limit when omitted.
- `--origin`: Who asked, such as `app`.
- `--detach`: Leave the agent going in a process of its own once it starts, and print its run's ID. Follow it with
  `read-sfx-activity`, message it with `steer-sfx`, and stop it with `cancel-sfx`.
- `--json`: Print each event of the run as a line of JSON instead of text.

## Result

What the agent said last, then the path of each file it saved. What it says and the tools it calls go to stderr. The
command exits 0 when the run is done and 1 when it failed, timed out, or was cancelled. Ctrl+C cancels it.

```
I made a 1.5 second door slam with a deep thud and saved it as doors/cellar-slam.mp3.
.audio-production/doors/cellar-slam.mp3
```

With `--json`, each event is a line of JSON: `started`, whose `data` has the request, an `agent` event for each thing
the agent does, a `steered` for each message sent to it, and last `finished` or `failed`, whose `data` is the result.
The result has the run's `status`, the agent's last `message`, its `session_id`, and its `usage`: the agent's tokens,
and their cost in US dollars when the agent provider reports it. `read-sfx-activity` has the provider calls and
their credits.
