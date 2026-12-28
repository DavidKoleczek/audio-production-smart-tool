# Windows app

`AudioProductionSetup.exe` installs the tool on Windows and adds an app that serves the [app](features/app.md) from the tray and opens it in the browser. Everything is installed for the current user, so Windows does not ask for an administrator.

## Install

Download [AudioProductionSetup.exe](https://github.com/DavidKoleczek/audio-production-smart-tool/releases/latest/download/AudioProductionSetup.exe) and open it. The exe is not signed, so Windows warns first: choose More info, then Run anyway.

Setup asks for:

- First workspace: `Documents\Audio Production` by default. Not asked when the app has workspaces already.
- Agent providers: Codex, Claude, or both. Each comes with its own runtime. The other can be installed later from the app's settings.
- Desktop shortcut, Start menu shortcut, and Start when I sign in.
- Agent Skill: installed with the [skills CLI](https://github.com/vercel-labs/skills) in `~\.agents\skills` and for each agent chosen.

It installs [uv](https://docs.astral.sh/uv/) if missing, then installs the tool with `uv tool install`, replacing any manual install. `audio-production` is added to `PATH`. Running the installer again reinstalls with the options you choose.

The tool cannot be replaced or removed while a process is using it (such as a running agent or `audio-production mcp`). Setup and updates list what is running and can wait for it or stop it.

## Tray

Opening Audio Production serves the app, opens it in the browser, and adds an icon to the system tray. It serves at `http://127.0.0.1:8792` (or a remembered free port if 8792 is in use). Closing the browser tab leaves the server running, and global [hotkeys](features/app.md#recording-and-hotkeys) remain active.

Clicking the tray icon opens the app. Its menu includes:

- Stop recording: Shown while recording is active (indicated by a red dot on the tray icon).
- Open
- Start when I sign in: Starts the tray app with Windows without opening the browser.
- Check for updates
- Quit: Stops and saves active recordings and exits the server. Running agents continue in the background.

The app's settings also show version and updates, Start when I sign in, installed skill agents, and actions to install an agent provider or sign in to ElevenLabs.

## Updates

The app checks GitHub for the latest release on startup and once a day (sending only its name and version). Available updates appear in the tray menu, in settings, and as a dot on the tray icon.

Updating downloads the new exe, verifies its SHA-256 hash against the GitHub release, reinstalls with your previous options, and restarts the app. App settings refuse to update during an active recording, and the tray asks before stopping it.

Because the tool is bundled with the Windows app, `uv tool upgrade` finds nothing to upgrade.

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

- `--install`: Runs unattended with the given options. Installs both agent providers unless `--agent-provider` is specified. Updates the Agent Skill if already installed.
- `--uninstall`: Prompts to confirm unless `--quiet` is passed.
- `--install` and `--uninstall --quiet` fail if a tool process is running and list it.

In PowerShell, add `| Out-Host` to wait for the exe and see what it prints.
