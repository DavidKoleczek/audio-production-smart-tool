# Contributing to Audio Production

## Development Setup

### Prerequisites

Install:

- [Git](https://git-scm.com/)
- [uv](https://docs.astral.sh/uv/getting-started/installation/): Manages Python environments
- [prek](https://github.com/j178/prek): Used for precommit hooks. Recommended to install through PyPI/uv with `uv tool install prek`. Use `uv tool upgrade prek` to update it.
- [Node.js](https://nodejs.org/) 22+ and [pnpm](https://pnpm.io/installation), optional: needed for `app/` and `site/website/`.
- [Rust](https://rustup.rs/), optional for the Windows app.
- [Codex CLI](https://github.com/openai/codex) [signed in](https://developers.openai.com/codex/auth) with ChatGPT or an API key, for model-backed features through the `codex` agent provider.
- [`ANTHROPIC_API_KEY` or a cloud provider's credentials](https://code.claude.com/docs/en/agent-sdk/quickstart), for model-backed features through the `claude` agent provider.
- An [ElevenLabs](https://elevenlabs.io) account, signed in to from each agent provider once, to make sound effects with ElevenLabs. `uv run audio-production sign-in-audio-provider --agent-provider codex` signs one in.
- An [ElevenLabs API key](https://elevenlabs.io/app/developers/api-keys) in `ELEVENLABS_API_KEY`, for speech and speech to text.

### Initial Setup

1. Clone this repository and change into it.

1. Run the development installation script (sets up the uv env, precommit hooks, the app's dependencies, the Windows app's crates, the `reference/` clones, and the `site/` worktree for the `website` branch):

   ```bash
   uv run setup-for-dev.py
   ```

   Pass `--no-website` to skip mounting `site/` and installing website dependencies.

### Essential Development Commands

*Commands should be run from the repository root, unless otherwise specified.*

#### Precommit hooks

Setup precommit hooks (`--allow-missing-config` lets commits inside the `site/` worktree succeed while keeping hooks active on `main`):

```bash
prek install --allow-missing-config
```

Run precommit hooks manually:

```bash
prek run --all-files
```

#### Python Library Development

Create uv virtual environment and install dependencies:

```bash
uv sync --frozen --all-groups
```

To update dependencies and the lock file:

```bash
uv sync -U --all-groups
```

Lint code:

```bash
uv run ruff check --fix --config pyproject.toml
```

Format code (also formats code blocks in .md files):

```bash
uv run ruff format --config pyproject.toml
```

Type check:

```bash
uv run ty check .
```

Run tests:

```bash
uv run pytest
```

They run in parallel. A new test that starts a process or waits out real time gets a marker registered in `pyproject.toml` with the code it covers, and that marker goes in the `-m "not (...)"` of `addopts`, so it runs only when named:

```bash
uv run pytest -m <marker>              # one marker's tests
uv run pytest -m ""                    # every test
uv run pytest -n 0 tests/test_skill.py # in one process, as for a debugger
```

The `detached` marker's tests start a run in a process of its own, and the `mcp_process` marker's start one of the tool's servers as a process.

The `recorder` marker's tests make recordings in a process of their own, from a fake source. The `sound_card` marker's test records what the computer plays for half a second, and deletes it. The `system_hotkeys` marker's test takes the F24 key from Windows for a moment, and presses it. In every other test the hotkeys are faked.

The `powershell` marker's test runs the command an agent is given from Windows PowerShell and PowerShell 7, on Windows only.

The `browser` marker has one test. It opens the compiled app in Chrome, which must be installed, and checks that the committed build starts, reaches its server, and plays a file. It is a smoke test and stays one test: the view's behavior is not tested there.

#### App Development

`app/` holds the app's frontend, Vite, TypeScript, React, and Tailwind, in two builds:

- The MCP App view, entry `mcp_app.html`, compiled to the single file `src/audio_production/capabilities/app/static/view/mcp_app.html`, which hosts load as one resource.
- The browser host page and its sandbox proxy, plain TS in `app/host/`, compiled to `src/audio_production/capabilities/app/static/host/`. They render the view the way any MCP Apps host does, for agents that can't embed it.

Both are vendored, so the tool installs and runs with no Node present.
The `app-lint`, `app-format`, `app-typecheck`, and `app-build` precommit hooks each run one step through `uv run build-app.py` whenever `app/` changes: with pnpm present it installs and runs that step; without pnpm it says so and passes.

The tools the view calls are the rows of `VIEW_TOOLS` in `src/audio_production/capabilities/app/view_tools.py`, each with what it takes and returns. The `app-types` hook writes the view's TypeScript types for them to `app/src/connection/api.gen.ts` whenever they or `schemas.py` change, and needs no Node. Change a tool in `view_tools.py`, never in the generated file.

The design tokens, light and dark, live in `app/src/styles/theme.css`, and `app/src/styles/index.css` maps them into Tailwind, so classes name only tokens.

Install dependencies (also done by `setup-for-dev.py` when pnpm is present):

```bash
pnpm --dir app install --frozen-lockfile
```

Serve the app on its own, then rebuild whichever side changed and reload the browser, since the server reads both on every request:

```bash
uv run audio-production app --port 5199

# Host page or sandbox
pnpm --dir app build

# View
pnpm --dir app build:view
```

Lint, format, and type check:

```bash
pnpm --dir app check
```

Write the view's types again after changing a tool it calls:

```bash
uv run build-app.py types
```

Check and compile both into the package, then commit them:

```bash
uv run build-app.py
```

#### Sample audio

The repository is its own workspace for trying the app: put audio files in `.audio-production/` at its root, which is gitignored, and open the app on the repository:

```bash
uv run audio-production app --port 5199 --workspace .
```

#### Windows App

`windows/` holds the Windows installer and app described in [docs/07-windows-app.md](docs/07-windows-app.md).

Format, lint, test, and build `windows/target/release/AudioProductionSetup.exe`:

```bash
uv run build-windows.py
```

To try the exe without installing anything for real, use `--sandbox` and everything will be installed into that folder instead. The registry entries go to `HKCU\Software\AudioProductionSandbox`, which Windows ignores. uv's cache and Pythons are shared with the machine, so the tool isn't downloaded again.

```powershell
# Open setup
windows\target\release\AudioProductionSetup.exe --sandbox temp\windows-sandbox
# Or install without the window. `| Out-Host` makes PowerShell wait for the exe and show what it prints
windows\target\release\AudioProductionSetup.exe --sandbox temp\windows-sandbox --install --workspace temp\windows-sandbox\workspace --desktop-shortcut | Out-Host
# Open the app, which stays in the tray until Quit
temp\windows-sandbox\install\AudioProduction.exe --sandbox temp\windows-sandbox
# Uninstall
windows\target\release\AudioProductionSetup.exe --sandbox temp\windows-sandbox --uninstall --quiet | Out-Host
```

Without `--sandbox`, the same commands install and uninstall for real.

The app looks for a newer version on GitHub. To try an update in the sandbox, set `AUDIO_PRODUCTION_SANDBOX_RELEASE` to an address that answers as GitHub's API does for a repository's latest release. It is read only in a sandbox.

In VS Code, the `Windows app (sandbox)` launch configuration debugs setup in the sandbox, and `Windows app tray (sandbox)` debugs the app once it is installed there.

#### Website

The website (`site/website/`) lives on the orphan `website` branch rather than `main`, keeping media and website assets out of tool installs. Locally, `website` is mounted as a gitignored worktree at `site/`.

`uv run setup-for-dev.py` mounts `site/` by default. To mount it manually:

```bash
git fetch origin website:website
git worktree add site website
```

`site/website/` is a standalone [Astro](https://docs.astro.build) site for GitHub Pages. Use its npm scripts rather than invoking `astro` directly:

```bash
pnpm --dir site/website install --frozen-lockfile

# Serve locally at http://localhost:4321/audio-production-smart-tool/
pnpm --dir site/website dev

# Build to site/website/dist/ and preview
pnpm --dir site/website build
pnpm --dir site/website preview
```

Pushing to the `website` branch builds and deploys `website/dist/` via `site/.github/workflows/website.yml` (with GitHub Pages source set to GitHub Actions and `website` allowed in the `github-pages` environment). The workflow can also be triggered manually from the GitHub Actions tab.

Commit and push website changes from inside `site/` so they go to the `website` branch:

```bash
git -C site status
git -C site add .
git -C site commit -m "update website"
git -C site push origin website
```

#### Releases

A release is made when the version changes on main. Bump it, set the same version in `src/audio_production/SMART_TOOL.md` and in `metadata.version` of `skills/audio-production/SKILL.md`, commit those with `pyproject.toml` and `uv.lock`, and push:

```bash
uv version --bump patch
```

The Release workflow checks that `uv.lock`, the view's types, and the app's committed build are current, builds `AudioProductionSetup.exe`, and publishes it as the release `v<version>`. It doesn't run the tests or the other checks, so run those before pushing. Installed apps offer the update within a day.

#### Dependencies

`.agents/skills/dependency-update/SKILL.md` updates the Python, app, and Windows app dependencies, the pnpm the app pins, and the release workflow's actions, within their cooldown and caps. Ask an agent to run the dependency-update skill. It is marked internal, so `npx skills add` leaves it out for people installing the tool's skill.

#### References

`reference/` holds gitignored clones of the repositories worth reading while developing this tool. `uv run setup-for-dev.py` clones any that are missing and moves the rest to the latest commit of their branch, keeping local edits. The repositories of packages the project uses are kept at the versions in its lock files instead.

Update only the references which takes a few minutes:

```bash
# Add `repos` or `docs` to only update that
uv run setup-for-dev.py --update
```

#### Conformance

Run the spec's [conformance kit](https://github.com/microsoft/amplifier-smart-tools/tree/main/conformance) against this repository.
The outer `uv run` puts this project's `audio-production` on `PATH` for the kit to invoke; the inner one runs the kit with its own inline dependencies:

```bash
uv run -- uv run --no-project https://raw.githubusercontent.com/microsoft/amplifier-smart-tools/main/conformance/run.py .
```
