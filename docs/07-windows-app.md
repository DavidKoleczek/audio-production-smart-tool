# Windows app

`AudioProductionSetup.exe` installs the tool on Windows and adds an app that serves the [app](features/app.md) from the tray and opens it in the browser. Everything is installed for the current user, so Windows does not ask for an administrator.

## Install

Download [AudioProductionSetup.exe](https://github.com/DavidKoleczek/audio-production-smart-tool/releases/latest/download/AudioProductionSetup.exe) and open it. The exe is not signed, so Windows warns first: choose More info, then Run anyway.

Setup asks for:

- First workspace: `Documents\Audio Production` by default. Not asked when the app has workspaces already.
- Agent providers: Codex, Claude, or both. Each comes with its own runtime. The other can be installed later from the app's settings.
- Desktop shortcut, Start menu shortcut, and Start when I sign in.
- Agent Skill: installed with the [skills CLI](https://github.com/vercel-labs/skills) in `~\.agents\skills` and for each agent chosen.

It installs [uv](https://docs.astral.sh/uv/) when it is missing, then the tool with `uv tool install`, replacing one installed by hand. `audio-production` is on `PATH`. Opening the exe again installs again with what is chosen then.

The tool cannot be replaced or removed while something runs from it, such as an agent making sounds or an agent session's `audio-production mcp`. Setup and updates say what does, and wait for it or stop it.

## Tray

Opening Audio Production serves the app, opens it in the browser, and puts its icon in the tray. It is served at `http://127.0.0.1:8792`, or at a free port, which is remembered, when another program has that one. Closing the browser tab does not stop it, and the [hotkeys](features/app.md#recording-and-hotkeys) work for as long as it runs.

Clicking the icon opens the app. Its menu has:

- Stop recording: While something is being recorded, which a red dot on the icon shows.
- Open
- Start when I sign in: Starts it with Windows, without opening the browser.
- Check for updates
- Quit: Saves what is being recorded and stops serving the app. Agents started from it go on.

The app's settings also have the version and updates, Start when I sign in, the agents the skill is installed for, and buttons that install an agent provider and sign one in to ElevenLabs.

## Updates

The app asks GitHub for the latest release when it starts and once a day, and sends only its own name and version. A newer one is offered in the tray's menu and the app's settings, and puts a dot on the icon.

Updating downloads the new exe, checks it against the SHA-256 GitHub publishes for it, installs it over the app as it was set up, and starts the app again. The app's settings refuse to update while something is being recorded, and the tray asks first.

The tool's version comes with the app, so `uv tool upgrade` finds nothing to upgrade.

## Files and registry

- `%LOCALAPPDATA%\Programs\Audio Production\AudioProduction.exe`: The app, which is the same exe as setup.
- `%LOCALAPPDATA%\Audio Production`: The tool's wheel, downloaded updates, the setup window's browser data, and where the skill went.
- `%APPDATA%\audio-production\windows-app.json`: The app's port, beside the tool's own settings.
- `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\AudioProduction`: Lists it in Windows' installed apps.
- `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, value `AudioProduction`: Only while Start when I sign in is on.

## Uninstall

Uninstall Audio Production from Windows' installed apps. It keeps the workspaces and their audio, the tool's settings and state, the sign-ins, and uv.

## Command line

```text
AudioProductionSetup.exe --install [--workspace <dir>] [--agent-provider codex|claude]... [--desktop-shortcut]
                                   [--start-menu-shortcut] [--start-at-sign-in]
AudioProductionSetup.exe --uninstall [--quiet]
```

- `--install`: Installs what the options name, and asks nothing. Both agent providers are installed unless `--agent-provider` names some. The Agent Skill is updated where it is installed, and is not installed otherwise.
- `--uninstall`: Asks first, unless `--quiet`.
- `--install` and `--uninstall --quiet` fail while something runs from the tool, and list it.

In PowerShell, add `| Out-Host` to wait for the exe and see what it prints.
