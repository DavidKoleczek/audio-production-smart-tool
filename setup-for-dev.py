"""
Cross-platform script to set up a development environment for the project.
It assumes that you have installed all the prerequisites listed in CONTRIBUTING.md.
"""

import concurrent.futures
import datetime
import http.client
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time
import tomllib
import urllib.error
import urllib.request

REFERENCE_ROOT = Path(__file__).parent / "reference"
REFERENCES = [
    "https://github.com/microsoft/amplifier-smart-tools",
    "https://github.com/DavidKoleczek/image-design-smart-tool",
    "https://github.com/DavidKoleczek/3d-modeling-smart-tool",
    "https://github.com/microsoft/amplifier-smart-tool-creator",
    "https://github.com/microsoft/amplifier-smart-tool-reality-check",
    "https://github.com/DavidKoleczek/reference-store",
    "https://github.com/colombod/amplifier-smart-tools-audio",
    "https://github.com/DavidKoleczek/my-design-systems",
    "https://github.com/modelcontextprotocol/python-sdk",
    "https://github.com/modelcontextprotocol/ext-apps",
]
WINDOWS_LOCK = Path(__file__).parent / "windows" / "Cargo.lock"
# Crates the Windows app is built on. Each is cloned at the version `windows/Cargo.lock` has
CRATE_REFERENCES = {
    "tao": "https://github.com/tauri-apps/tao",
    "tray-icon": "https://github.com/tauri-apps/tray-icon",
    "wry": "https://github.com/tauri-apps/wry",
}
# How these repositories tag a release.
CRATE_TAG = "{crate}-v{version}"
# A tag is checked out with no branch, which git otherwise explains at length.
QUIET_GIT = ["git", "-c", "advice.detachedHead=false"]
# ElevenLabs' repositories are kept together under `reference/elevenlabs/`, beside the mirror of its documentation.
ELEVENLABS_ROOT = REFERENCE_ROOT / "elevenlabs"
ELEVENLABS_REFERENCES = [
    "https://github.com/elevenlabs/plugin",
    "https://github.com/elevenlabs/skills",
]
ELEVENLABS_DOCS_URL = "https://elevenlabs.io/docs/"
ELEVENLABS_DOCS_INDEX = ELEVENLABS_DOCS_URL + "llms.txt"
# Every `llms.txt` index links the Markdown pages of its section and the indexes of its subsections. Path segments are
# limited to the characters the site uses, so no link can name a file outside the mirror.
ELEVENLABS_DOCS_LINK = re.compile(r"\((https://elevenlabs\.io/docs/(?:[\w-]+/)*(?:[\w.-]+\.md|llms\.txt))\)")
ELEVENLABS_README = """# ElevenLabs reference

`uv run setup-for-dev.py` writes this README and keeps this directory current. It updates the clones on every run and downloads the documentation only when `docs/llms.txt` is absent, so delete `docs/` to fetch a fresh copy.

## Start here

- [ElevenLabs MCP server](docs/eleven-api/resources/mcp-server.md) covers creative tools, credit usage and generated file links.
- [Hosted MCP server](docs/eleven-agents/operate/hosted-mcp.md) covers authentication, permissions and agent management.
- [ElevenCreative Flows](docs/eleven-creative/products/flows.md) explains how to combine generation steps.

## Source repositories

Both directories are shallow clones of their repository's default branch at depth 1. No plugins or skills are installed.

{clones}

## Documentation

The [local index](docs/llms.txt) came from [ElevenLabs' public documentation index]({index}) on {fetched:%Y-%m-%d at %H:%M} UTC. It includes {indexes:,} indexes and the {pages:,} Markdown pages listed in them.

Paths mirror the source site. To find the original URL of any document, append its path relative to this README to `https://elevenlabs.io/`. For example, the [MCP overview](https://elevenlabs.io/docs/eleven-api/resources/mcp-server.md) is stored at `docs/eleven-api/resources/mcp-server.md`.

The snapshot includes text and Markdown only. Links and media references retain their original targets, so some require the live site.
"""
# What the Agent Skills specification, Anthropic, and OpenAI say about writing skills, together under `reference/agent-skills/`.
AGENT_SKILLS_ROOT = REFERENCE_ROOT / "agent-skills"
AGENT_SKILLS_REFERENCES = [
    "https://github.com/agentskills/agentskills",
    "https://github.com/anthropics/skills",
    "https://github.com/vercel-labs/skills",
]
# The directory of a clone whose repository has the name of another beside it.
CLONE_NAMES = {"https://github.com/vercel-labs/skills": "skills-cli"}
AGENT_SKILLS_PAGES = {
    "anthropic/best-practices.md": "https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices.md",
    "anthropic/overview.md": "https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview.md",
    "anthropic/claude-code-skills.md": "https://code.claude.com/docs/en/skills.md",
    "anthropic/how-we-use-skills.md": "https://claude.dev/blog/lessons-from-building-claude-code-how-we-use-skills.md",
    "anthropic/complete-guide.pdf": "https://resources.anthropic.com/hubfs/The-Complete-Guide-to-Building-Skill-for-Claude.pdf",
    "openai/build-skills.md": "https://learn.chatgpt.com/docs/build-skills.md",
    "openai/rethinking-skills.md": "https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra.md",
    "openai/eval-skills.md": "https://developers.openai.com/blog/eval-skills.md",
    # Codex's own copy, since the one in openai/skills is deprecated. One file, since the repository is large.
    "openai/skill-creator.md": "https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/skill-creator/SKILL.md",
}
AGENT_SKILLS_README = """# Agent Skills reference

`uv run setup-for-dev.py` writes this README, updates the clones, and downloads the pages again on every run.

## Specification

- [Specification](agentskills/docs/specification.mdx) defines the frontmatter fields, their limits, and the directory layout.
- [Optimizing descriptions](agentskills/docs/skill-creation/optimizing-descriptions.mdx) covers writing a description and testing when it triggers.
- [Best practices](agentskills/docs/skill-creation/best-practices.mdx) covers the scope and content of the body.

## Anthropic

- [Best practices](anthropic/best-practices.md) covers names, descriptions, and progressive disclosure.
- [Overview](anthropic/overview.md) covers how skills load and their limits.
- [Skills in Claude Code](anthropic/claude-code-skills.md) covers the frontmatter Claude Code reads and how it shortens the skill listing.
- [How we use skills](anthropic/how-we-use-skills.md) has lessons from the Claude Code team.
- [Complete guide](anthropic/complete-guide.pdf) has good and bad descriptions and trigger tests.
- [skill-creator](skills/skills/skill-creator/SKILL.md) writes skills, and its scripts test and improve descriptions.

## OpenAI

- [Build skills](openai/build-skills.md) covers how Codex selects skills, including when it leaves descriptions out.
- [Rethinking skills](openai/rethinking-skills.md) covers short descriptions and routers for GPT-6 Astra.
- [Testing skills with evals](openai/eval-skills.md) covers prompt sets that test triggering and results.
- [skill-creator](openai/skill-creator.md) is the skill Codex ships for writing skills.

## Skills CLI

- [CLI reference](skills-cli/docs/commands.md) covers the `npx skills` commands and their flags.
- [Supported agents](skills-cli/docs/agents.md) has each agent's ID and where it keeps its skills.
- [Programmatic API](skills-cli/docs/api.md) covers the library the Windows app installs the Agent Skill with.

## Sources

The directories are shallow clones of their repository's default branch at depth 1. No skills are installed.

{clones}

The pages were downloaded:

{pages}
"""


def run(command: str) -> None:
    """Run a command, forwarding its output to this process's stdout and stderr."""
    subprocess.run(shlex.split(command), check=True)


def clone_name(repository: str) -> str:
    """The directory a repository is cloned into, which is its own name unless `CLONE_NAMES` has another."""
    return CLONE_NAMES.get(repository, repository.rsplit("/", 1)[-1])


def clone_or_update_references(repositories: list[str], root: Path) -> None:
    """Clone every reference repository that is absent, and move each present one to its branch's latest commit."""
    for repository in repositories:
        destination = root / clone_name(repository)
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["git", "clone", "--depth", "1", "--single-branch", repository, str(destination)], check=True
            )
            continue
        subprocess.run(["git", "-C", str(destination), "fetch", "--depth", "1"], check=True)
        # A shallow fetch leaves nothing to fast-forward from, so the clone is moved instead. `--keep` keeps any
        # local edits, and stops rather than overwrite one.
        subprocess.run(["git", "-C", str(destination), "reset", "--keep", "FETCH_HEAD"], check=True)


def clone_crate_references() -> None:
    """Clone each crate reference at its locked version, and move a clone left at another version to it."""
    lock = tomllib.loads(WINDOWS_LOCK.read_text(encoding="utf-8"))
    versions = {package["name"]: package["version"] for package in lock["package"]}
    for crate, repository in CRATE_REFERENCES.items():
        version = versions.get(crate)
        if version is None:
            print(f"{crate} is not in {WINDOWS_LOCK.name}; skipping its reference.")
            continue
        destination = REFERENCE_ROOT / crate
        tag = CRATE_TAG.format(crate=crate, version=version)
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [*QUIET_GIT, "clone", "--depth", "1", "--single-branch", "--branch", tag, repository, str(destination)],
                check=True,
            )
            continue
        git = [*QUIET_GIT, "-C", str(destination)]
        # The tag is missing from a clone of the default branch, or of another release.
        tagged = subprocess.run([*git, "rev-parse", "--verify", "--quiet", f"{tag}^{{commit}}"], capture_output=True)
        head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, check=True)
        if tagged.returncode != 0 or tagged.stdout != head.stdout:
            subprocess.run([*git, "fetch", "--depth", "1", "origin", "tag", tag], check=True)
            subprocess.run([*git, "checkout", tag], check=True)


def fetch(url: str) -> bytes | None:
    """Get a URL, or None when the site refuses it. Anything else that fails is tried twice more."""
    request = urllib.request.Request(url, headers={"User-Agent": "setup-for-dev"})
    error: Exception | None = None
    for delay in (0, 2, 5):
        time.sleep(delay)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read()
        except urllib.error.HTTPError as caught:
            # ElevenLabs answers 403, not 404, for a page it does not have.
            if caught.code in (403, 404):
                return None
            error = caught
        except (OSError, http.client.HTTPException) as caught:
            error = caught
    raise RuntimeError(f"Downloading {url} failed: {error}. Check the connection and run this script again.") from error


def mirror_elevenlabs_docs(destination: Path) -> None:
    """Download ElevenLabs' documentation into `destination`, only when `destination/llms.txt` is absent.

    The download follows every `llms.txt` index from the top one and takes a few minutes, so later runs keep the copy.
    Delete `destination` to fetch a fresh one. Nothing is written until every file is in, and the top index is written
    last, so an interrupted run starts over on the next.
    """
    if (destination / "llms.txt").exists():
        return
    print(f"Downloading ElevenLabs' documentation into {destination}. This takes a few minutes.")
    files: dict[str, bytes | None] = {}
    pending = [ELEVENLABS_DOCS_INDEX]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        while pending:
            files.update(zip(pending, pool.map(fetch, pending), strict=True))
            links = [
                link
                for url in pending
                if url.endswith("llms.txt") and (body := files[url]) is not None
                for link in ELEVENLABS_DOCS_LINK.findall(body.decode())
            ]
            pending = [link for link in dict.fromkeys(links) if link not in files]
    index = files.pop(ELEVENLABS_DOCS_INDEX)
    if index is None:
        raise RuntimeError(
            f"ElevenLabs refused {ELEVENLABS_DOCS_INDEX}. Check that it still exists, and update ELEVENLABS_DOCS_INDEX if it moved."
        )
    if destination.exists():
        shutil.rmtree(destination)
    for url, body in [*files.items(), (ELEVENLABS_DOCS_INDEX, index)]:
        if body is None:
            print(f"Skipping {url}: an index lists it, but the site does not serve it.")
            continue
        path = destination / url.removeprefix(ELEVENLABS_DOCS_URL)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)


def describe_clones(repositories: list[str], root: Path) -> str:
    """A Markdown list of the clones under `root`, each with the commit it is at."""
    clones = []
    for repository in repositories:
        name = clone_name(repository)
        commit = subprocess.run(
            ["git", "-C", str(root / name), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()
        owner_and_name = repository.removeprefix("https://github.com/")
        clones.append(
            f"- [{name}]({name}/) is [{owner_and_name}]({repository}) at [{commit[:7]}]({repository}/commit/{commit})."
        )
    return "\n".join(clones)


def write_elevenlabs_readme(root: Path) -> None:
    """Describe the clones and the documentation under `root` as they are now, in `root/README.md`."""
    docs = root / "docs"
    readme = ELEVENLABS_README.format(
        clones=describe_clones(ELEVENLABS_REFERENCES, root),
        index=ELEVENLABS_DOCS_INDEX,
        fetched=datetime.datetime.fromtimestamp((docs / "llms.txt").stat().st_mtime, datetime.UTC),
        indexes=len(list(docs.rglob("llms.txt"))),
        pages=len(list(docs.rglob("*.md"))),
    )
    (root / "README.md").write_text(readme, encoding="utf-8", newline="\n")


def download_agent_skills_pages(root: Path) -> None:
    """Download every page about writing skills into `root`, keeping the copy it has of one the site no longer serves."""
    for name, url in AGENT_SKILLS_PAGES.items():
        body = fetch(url)
        if body is None:
            print(f"Skipping {url}: the site does not serve it. Update AGENT_SKILLS_PAGES if it moved.")
            continue
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)


def write_agent_skills_readme(root: Path) -> None:
    """Describe the clones and the pages under `root` as they are now, in `root/README.md`."""
    pages = []
    for name, url in AGENT_SKILLS_PAGES.items():
        path = root / name
        if path.exists():
            fetched = datetime.datetime.fromtimestamp(path.stat().st_mtime, datetime.UTC)
            pages.append(f"- [{name}]({name}) from <{url}> on {fetched:%Y-%m-%d}")
    readme = AGENT_SKILLS_README.format(clones=describe_clones(AGENT_SKILLS_REFERENCES, root), pages="\n".join(pages))
    (root / "README.md").write_text(readme, encoding="utf-8", newline="\n")


def install_app_dependencies() -> None:
    """Only when pnpm is present; the compiled app is committed, so Node is needed only to change it."""
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        print("pnpm not found; skipping the app's dependencies. Install Node 22+ and pnpm to change the frontend.")
        return
    subprocess.run([pnpm, "--dir", "app", "install", "--frozen-lockfile"], check=True)


def fetch_windows_crates() -> None:
    """Only when cargo is present; Rust is needed only to change the Windows app."""
    cargo = shutil.which("cargo")
    if cargo is None:
        print("cargo not found; skipping the Windows app's crates. Install Rust to change the Windows app.")
        return
    subprocess.run([cargo, "fetch", "--locked"], cwd=WINDOWS_LOCK.parent, check=True)


def main() -> None:
    run("uv --version")
    run("prek --version")
    run("uv sync --frozen --all-groups")
    run("prek install")
    clone_or_update_references(REFERENCES, REFERENCE_ROOT)
    clone_crate_references()
    clone_or_update_references(ELEVENLABS_REFERENCES, ELEVENLABS_ROOT)
    mirror_elevenlabs_docs(ELEVENLABS_ROOT / "docs")
    write_elevenlabs_readme(ELEVENLABS_ROOT)
    clone_or_update_references(AGENT_SKILLS_REFERENCES, AGENT_SKILLS_ROOT)
    download_agent_skills_pages(AGENT_SKILLS_ROOT)
    write_agent_skills_readme(AGENT_SKILLS_ROOT)
    install_app_dependencies()
    fetch_windows_crates()


if __name__ == "__main__":
    main()
