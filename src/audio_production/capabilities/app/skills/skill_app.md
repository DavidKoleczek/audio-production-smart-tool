`app` serves the app, named Audio Production, in a browser page on this machine, prints its URL, and keeps serving until interrupted. Only this machine can reach it.

The app's view is an MCP App. The page hosts it the way Claude or VS Code would inline, for agents that cannot. `mcp`'s `open_app` tool serves the same app from inside a session.

`app` starts from any directory. It opens on the workspace opened last in an app, and when there is none the user picks one first: an existing project's top-level folder, or a new folder made for one. The top bar names the workspace, and the user switches to another there.

In the app the user browses the audio files and folders of one workspace as they are on disk, and plays them. A file opened with a click joins the tab shown. Each tab is a named set of audio files, listed as players with a waveform and a duration, and one file plays at a time. A file put in `.audio-production` outside the app shows in it within a second or so, and so does a tab opened with `open-tab`. A sound just made has an orange dot after its name, and so does its tab, until the user clicks it or leaves the tab.

A sound made for a tab shows there from when it is asked for, whether an agent, a command, or the user asked: its tab comes into view, with a player for each take that says how long it has been at it. The files take that place once they are saved, and it goes when the sound cannot be made. A sound made with ChatGPT Sound or ElevenLabs has the prompt it was last made from along the bottom of its player, which opens to change the prompt, sound model and parameters. Generate makes it again with them at once, with no agent, and Insert into chat puts them in the chat for the agent to make.

The user organizes the files there as in a file manager. Files and folders are renamed in place, dragged to another folder, cut, copied, pasted, and deleted to the system's trash, one or several at once. Audio files, and folders of them, come in when they are dropped on the list or chosen with Import, which in a tab with no files adds them to the tab too. A renamed or moved sound stays in its tabs and linked to the conversation that made it, also when it was renamed outside the app. A deleted sound leaves its tabs, and its card leaves the conversation until the file is put back.

With Record PC and Record mic, beside the tabs, the user records everything the computer plays, or the microphone picked in the settings. On Windows, hotkeys do the same in any program while the app runs, and one stops every recording: Ctrl+Alt+F8, Ctrl+Alt+F9, and Ctrl+Alt+F10, unless the user set others in the settings. A recording is an entry in the tab shown, with its waveform as it comes and buttons that pause and stop it, and its file is in `.audio-production/recordings`. It goes on while the user is in another tab or workspace, and when the page closes, and the top bar shows it and leads back to it. When the app itself ends, its recordings end and are saved.

On Windows, a recording of the computer lists the programs that played in it along the bottom of its player. It opens to a waveform for each program under the recording's own. The user plays one in place of the whole, from where the recording is, and saves it as a file of its own, which joins the tab.

In the chat the user asks for sound effects, and an agent makes them as `produce-sfx` does, in a process of its own that goes on when the app closes. Several conversations can have an agent at work, one in each. A session goes on only with the agent provider it started on, so picking a model of the other one goes on in the same conversation with a new session, whose agent is told what was said and made in it. The conversation says where a new session starts. New chat, over the list of the audio or the conversations, beside the name of the conversation shown, and in a tab with no files, starts another conversation. It opens on a form with the agent, the sound's parameters, the prompt, which can be loaded from an earlier request or sound, and the files to attach. The pane on the left lists the audio or the conversations, each with the sounds it made, by name or the latest first, and a sound links to the conversation that made it. An agent names its conversation as it starts. Until then the conversation goes by the first line of its first request. The user can rename it there or over the conversation. The chat shows what each agent says, reasons, and does, each provider call with its prompt, parameters, takes, available credits, and how long it took. The settings show the account's credits, open the workspace's flow in ElevenLabs, and say whether each agent provider is signed in. The user attaches files of any kind to a message, for the agent to work from. Attach files opens a window, which can be resized, with the workspace's audio, what was attached before, and the files and folders pinned there, and opens the file dialog for any other. The audio is organized in it as in the pane on the left. Files dropped on the chat or pasted into the message are attached too. The user picks the agent's model and the sound's parameters, tells a working agent something, stops it, and changes a call's prompt and parameters to make the sound again or send them back to the agent. Runs started with `produce-sfx` outside the app show in it too.

```bash
# on a free port, on the workspace opened last; prints the URL, then blocks until Ctrl+C
audio-production app

# on a fixed port, so a bookmark keeps working
audio-production app --port 8792

# on the audio of a workspace
audio-production app --workspace ~/projects/game
```

```python
from pathlib import Path

from audio_production.lib import app_server, app_view

app = app_server(workspace=Path.home() / "projects" / "game")
app.open().url  # the browser host page, which reaches app.server at its own /mcp
app.close()
app_view()  # the view's HTML, the MCP App resource
```

`open` returns once the page is listening, so the URL answers at once, and serves from daemon threads until `close` or the process exits. The hotkeys work for as long.

When the app stops, an open page says that it is not running, and keeps what the user changes in it. It goes on by itself once the app runs on the same port again, so pass `--port` to have a page outlast a restart.

The app keeps its theme, the sizes of its panes and of the window of Attach files, what its lists show and in what order, the microphone it records, and its hotkeys in `audio-production/app-settings.json` in the user's config folder, the same for every workspace, and the workspaces opened in it in `app-workspaces.json` beside that. What was last picked for a workspace's audio, such as its tabs, the files in each, and what a request from the chat is sent with, is kept in `.audio-production/.agents/app/app.json` in the workspace, and what is pinned for Attach files in `references.json` beside that.

## Arguments

- `--port N`: The port to bind on `127.0.0.1`. A free one is chosen when omitted.
- `--workspace`: The top-level directory of the user's project, whose `.audio-production` holds the audio to show. Defaults to the workspace opened last that is still a folder; with none, the user picks one in the app.

## Result

The URL on stdout, `http://127.0.0.1:<port>`, then nothing more while it serves. Uvicorn writes only warnings and errors to stderr.
