"""
Cross-platform script to set up a development environment for the project.
It assumes that you have installed all the prerequisites listed in CONTRIBUTING.md.

Commands:
    uv run setup-for-dev.py                  Install every dependency, precommit hooks, `site/`, and `reference/`.
    uv run setup-for-dev.py --no-website     Same as above without mounting `site/` or installing website dependencies.
    uv run setup-for-dev.py --update         Only update `reference/`, both its repositories and its documentation.
    uv run setup-for-dev.py --update repos   Only update the repositories, which takes seconds.
    uv run setup-for-dev.py --update docs    Only download the documentation again, which takes a few minutes.
"""

import argparse
from collections.abc import Callable
import concurrent.futures
from dataclasses import dataclass
import datetime
from functools import partial
import http.client
from pathlib import Path
import re
import shutil
import subprocess
import time
import tomllib
import urllib.error
import urllib.request

ROOT = Path(__file__).parent
REFERENCE_ROOT = ROOT / "reference"
WEBSITE_BRANCH = "website"
WEBSITE_WORKTREE = ROOT / "site"
ELEVENLABS_ROOT = REFERENCE_ROOT / "elevenlabs"
AGENT_SKILLS_ROOT = REFERENCE_ROOT / "agent-skills"
PYTHON_LOCK = ROOT / "uv.lock"
APP_LOCK = ROOT / "app" / "pnpm-lock.yaml"
WINDOWS_LOCK = ROOT / "windows" / "Cargo.lock"

REFERENCE_WORKERS = 6
DOCS_WORKERS = 8
PAGE_WORKERS = 4


@dataclass(frozen=True)
class LockedPackage:
    """A package this project uses, the lock file with its version, and how its repository tags a release."""

    name: str
    lock: Path
    tag_format: str


@dataclass(frozen=True)
class Reference:
    """A GitHub repository, as `owner/name`, and the directory it is cloned into.

    The clone follows the default branch, or the locked version of `package` when there is one.
    """

    repository: str
    directory: Path
    package: LockedPackage | None = None

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repository}"


REFERENCES = [
    Reference("microsoft/amplifier-smart-tools", REFERENCE_ROOT / "amplifier-smart-tools"),
    Reference("DavidKoleczek/image-design-smart-tool", REFERENCE_ROOT / "image-design-smart-tool"),
    Reference("DavidKoleczek/3d-modeling-smart-tool", REFERENCE_ROOT / "3d-modeling-smart-tool"),
    Reference("microsoft/amplifier-smart-tool-creator", REFERENCE_ROOT / "amplifier-smart-tool-creator"),
    Reference("microsoft/amplifier-smart-tool-reality-check", REFERENCE_ROOT / "amplifier-smart-tool-reality-check"),
    Reference("DavidKoleczek/reference-store", REFERENCE_ROOT / "reference-store"),
    Reference("colombod/amplifier-smart-tools-audio", REFERENCE_ROOT / "amplifier-smart-tools-audio"),
    Reference("DavidKoleczek/my-design-systems", REFERENCE_ROOT / "my-design-systems"),
    Reference(
        "modelcontextprotocol/python-sdk",
        REFERENCE_ROOT / "python-sdk",
        LockedPackage("mcp", PYTHON_LOCK, "v{version}"),
    ),
    Reference(
        "modelcontextprotocol/ext-apps",
        REFERENCE_ROOT / "ext-apps",
        LockedPackage("@modelcontextprotocol/ext-apps", APP_LOCK, "v{version}"),
    ),
    Reference("tauri-apps/tao", REFERENCE_ROOT / "tao", LockedPackage("tao", WINDOWS_LOCK, "tao-v{version}")),
    Reference(
        "tauri-apps/tray-icon",
        REFERENCE_ROOT / "tray-icon",
        LockedPackage("tray-icon", WINDOWS_LOCK, "tray-icon-v{version}"),
    ),
    Reference("tauri-apps/wry", REFERENCE_ROOT / "wry", LockedPackage("wry", WINDOWS_LOCK, "wry-v{version}")),
]
ELEVENLABS_REFERENCES = [
    Reference("elevenlabs/plugin", ELEVENLABS_ROOT / "plugin"),
    Reference("elevenlabs/skills", ELEVENLABS_ROOT / "skills"),
]
AGENT_SKILLS_REFERENCES = [
    Reference("agentskills/agentskills", AGENT_SKILLS_ROOT / "agentskills"),
    Reference("anthropics/skills", AGENT_SKILLS_ROOT / "skills"),
    Reference("vercel-labs/skills", AGENT_SKILLS_ROOT / "skills-cli"),
]

ELEVENLABS_DOCS = ELEVENLABS_ROOT / "docs"
ELEVENLABS_DOCS_URL = "https://elevenlabs.io/docs/"
ELEVENLABS_DOCS_INDEX = ELEVENLABS_DOCS_URL + "llms.txt"
# Every `llms.txt` index links the Markdown pages of its section and the indexes of its subsections. Path segments are
# limited to the characters the site uses, so no link can name a file outside the mirror.
ELEVENLABS_DOCS_LINK = re.compile(r"\((https://elevenlabs\.io/docs/(?:[\w-]+/)*(?:[\w.-]+\.md|llms\.txt))\)")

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


def main() -> None:
    parser = argparse.ArgumentParser(description="Set up a development environment for the project.")
    parser.add_argument(
        "--update",
        nargs="?",
        choices=["all", "repos", "docs"],
        const="all",
        help="only update reference/: its repositories, its downloaded documentation, or all of it, the default",
    )
    parser.add_argument(
        "--no-website",
        action="store_true",
        help="skip mounting the `website` branch worktree at `site/` and installing its dependencies",
    )
    args = parser.parse_args()
    update = args.update
    if update is None:
        install_python_environment()
        update_references(documentation_tasks(refresh=False) | repository_tasks())
        install_app_dependencies()
        fetch_windows_crates()
        if not args.no_website:
            setup_website_worktree()
    elif update == "repos":
        update_references(repository_tasks())
    elif update == "docs":
        update_references(documentation_tasks(refresh=True))
    else:
        # The documentation is first, since it takes the longest.
        update_references(documentation_tasks(refresh=True) | repository_tasks())


def install_python_environment() -> None:
    run("uv", "--version")
    run("prek", "--version")
    run("uv", "sync", "--frozen", "--all-groups")
    # Allow missing precommit config so commits inside the `site/` worktree work without error.
    run("prek", "install", "--allow-missing-config")


def install_app_dependencies() -> None:
    """Only when pnpm is present; the compiled app is committed, so Node is needed only to change it."""
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        print("pnpm not found; skipping the app's dependencies. Install Node 22+ and pnpm to change the frontend.")
        return
    run(pnpm, "--dir", "app", "install", "--frozen-lockfile")


def fetch_windows_crates() -> None:
    """Only when cargo is present; Rust is needed only to change the Windows app."""
    cargo = shutil.which("cargo")
    if cargo is None:
        print("cargo not found; skipping the Windows app's crates. Install Rust to change the Windows app.")
        return
    run(cargo, "fetch", "--locked", directory=WINDOWS_LOCK.parent)


def setup_website_worktree() -> None:
    """Mount the orphan `website` branch at `site/` and install its dependencies when pnpm is present."""
    if not WEBSITE_WORKTREE.exists():
        has_branch = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{WEBSITE_BRANCH}"],
            cwd=ROOT,
            capture_output=True,
        )
        if has_branch.returncode != 0:
            fetched = subprocess.run(
                ["git", "fetch", "origin", f"{WEBSITE_BRANCH}:{WEBSITE_BRANCH}"],
                cwd=ROOT,
                capture_output=True,
            )
            if fetched.returncode != 0:
                print(f"Branch `{WEBSITE_BRANCH}` not found locally or on origin; skipping `site/` worktree.")
                return
        run("git", "worktree", "add", str(WEBSITE_WORKTREE), WEBSITE_BRANCH)

    website_dir = WEBSITE_WORKTREE / "website"
    if not (website_dir / "package.json").is_file():
        return
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        print("pnpm not found; skipping the website's dependencies. Install Node 22+ and pnpm to build the website.")
        return
    run(pnpm, "--dir", str(website_dir), "install", "--frozen-lockfile")


def run(*command: str, directory: Path = ROOT) -> None:
    """Run a command, forwarding its output to this process's stdout and stderr."""
    subprocess.run(command, cwd=directory, check=True)


def repository_tasks() -> dict[str, Callable[[], str]]:
    """What updates each repository, by its directory under `reference/`."""
    return {
        reference.directory.relative_to(REFERENCE_ROOT).as_posix(): partial(update_clone, reference)
        for reference in (*REFERENCES, *ELEVENLABS_REFERENCES, *AGENT_SKILLS_REFERENCES)
    }


def documentation_tasks(refresh: bool) -> dict[str, Callable[[], str]]:
    """What updates the downloaded documentation. ElevenLabs' is kept when it is present, unless `refresh`."""
    return {
        "elevenlabs/docs": partial(update_elevenlabs_docs, refresh),
        "agent-skills pages": download_agent_skills_pages,
    }


def update_references(tasks: dict[str, Callable[[], str]]) -> None:
    """Run the tasks that update `reference/`, then describe what is there now in its READMEs."""
    report(f"Updating {len(tasks)} references in {REFERENCE_ROOT}")
    failed = run_tasks(tasks)
    if failed:
        raise SystemExit(f"Could not update {', '.join(failed)}. Fix what is named above and run this script again.")
    write_elevenlabs_readme()
    write_agent_skills_readme()
    report("The references are up to date.")


def run_tasks(tasks: dict[str, Callable[[], str]]) -> list[str]:
    """Run named tasks several at a time, reporting what each returns. Returns the names of those that failed.

    One that fails does not stop the others.
    """
    failed = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=REFERENCE_WORKERS) as pool:
        names = {pool.submit(task): name for name, task in tasks.items()}
        for done, future in enumerate(concurrent.futures.as_completed(names), start=1):
            name = names[future]
            try:
                outcome = future.result()
            except (RuntimeError, OSError) as error:
                failed.append(name)
                outcome = f"FAILED: {error}"
            report(f"[{done}/{len(names)}] {name}: {outcome}")
    return failed


def report(message: str) -> None:
    """Print a line in one write, so lines from different threads do not run together."""
    print(f"{message}\n", end="", flush=True)


def update_clone(reference: Reference) -> str:
    """Clone a repository, or move its clone to where it should be. Returns what was done."""
    if reference.package is None:
        return update_to_latest(reference)
    return update_to_locked(reference, reference.package)


def update_to_latest(reference: Reference) -> str:
    clone = reference.directory
    if not clone.exists():
        git("clone", "--quiet", "--depth", "1", "--single-branch", reference.url, str(clone))
        return f"cloned at {commit_of(clone)[:7]}"
    before = commit_of(clone)
    git("fetch", "--quiet", "--depth", "1", clone=clone)
    # A shallow fetch leaves nothing to fast-forward from, so the clone is moved instead. `--keep` keeps any
    # local edits, and stops rather than overwrite one.
    git("reset", "--quiet", "--keep", "FETCH_HEAD", clone=clone)
    after = commit_of(clone)
    if before == after:
        return f"already current at {after[:7]}"
    return f"updated from {before[:7]} to {after[:7]}"


def update_to_locked(reference: Reference, package: LockedPackage) -> str:
    clone = reference.directory
    tag = package.tag_format.format(version=locked_version(package))
    if not clone.exists():
        git("clone", "--quiet", "--depth", "1", "--single-branch", "--branch", tag, reference.url, str(clone))
        return f"cloned at {tag}, the version in {package.lock.name}"
    # The tag is missing from a clone of the default branch, or of another release.
    has_tag = git("tag", "--list", tag, clone=clone) != ""
    if has_tag and commit_of(clone, tag) == commit_of(clone):
        return f"already at {tag}, the version in {package.lock.name}"
    git("fetch", "--quiet", "--depth", "1", "origin", "tag", tag, clone=clone)
    git("checkout", "--quiet", tag, clone=clone)
    return f"moved to {tag}, the version in {package.lock.name}"


def locked_version(package: LockedPackage) -> str:
    """The version of a package in its `uv.lock`, `Cargo.lock`, or `pnpm-lock.yaml`."""
    text = package.lock.read_text(encoding="utf-8")
    if package.lock.suffix == ".yaml":
        match = re.search(rf"^  '?{re.escape(package.name)}@([^'(:]+)", text, re.MULTILINE)
        version = match and match[1]
    else:
        version = {entry["name"]: entry["version"] for entry in tomllib.loads(text)["package"]}.get(package.name)
    if version is None:
        raise RuntimeError(f"{package.name} is not in {package.lock.name}. Update REFERENCES if it is no longer used.")
    return version


def commit_of(clone: Path, revision: str = "HEAD") -> str:
    return git("rev-parse", f"{revision}^{{commit}}", clone=clone)


def git(*arguments: str, clone: Path = ROOT) -> str:
    """Run git in a clone, and return what it printed. A failure carries git's own message."""
    result = subprocess.run(["git", *arguments], cwd=clone, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(arguments)} failed")
    return result.stdout.strip()


def update_elevenlabs_docs(refresh: bool) -> str:
    """Mirror ElevenLabs' documentation, when its top index is absent or on `refresh`. Returns what was done.

    Nothing is written until every file is in, and the top index is written last, so an interrupted run starts over on
    the next.
    """
    if (ELEVENLABS_DOCS / "llms.txt").exists() and not refresh:
        return "kept the downloaded copy; `--update docs` downloads a fresh one"
    report("elevenlabs/docs: downloading, which takes a few minutes")
    files = crawl_elevenlabs_docs()
    index = files.pop(ELEVENLABS_DOCS_INDEX)
    if index is None:
        raise RuntimeError(
            f"ElevenLabs refused {ELEVENLABS_DOCS_INDEX}. Check that it still exists, and update ELEVENLABS_DOCS_INDEX if it moved."
        )
    served = {url: body for url, body in files.items() if body is not None}
    missing = len(files) - len(served)
    served[ELEVENLABS_DOCS_INDEX] = index

    if ELEVENLABS_DOCS.exists():
        shutil.rmtree(ELEVENLABS_DOCS)
    for url, body in served.items():
        write_file(ELEVENLABS_DOCS / url.removeprefix(ELEVENLABS_DOCS_URL), body)
    skipped = f", without {missing:,} that are listed but not served" if missing else ""
    return f"downloaded {len(served):,} files{skipped}"


def crawl_elevenlabs_docs() -> dict[str, bytes | None]:
    """Download every file the `llms.txt` indexes lead to from the top one, by URL. One the site refuses is None."""
    files: dict[str, bytes | None] = {}
    pending = [ELEVENLABS_DOCS_INDEX]
    with concurrent.futures.ThreadPoolExecutor(max_workers=DOCS_WORKERS) as pool:
        while pending:
            found = len(files) + len(pending)
            links: list[str] = []
            for url, body in zip(pending, pool.map(download, pending), strict=True):
                files[url] = body
                if body is not None and url.endswith("llms.txt"):
                    links += ELEVENLABS_DOCS_LINK.findall(body.decode())
                if len(files) % 100 == 0:
                    report(f"elevenlabs/docs: {len(files):,} of {found:,} files found so far")
            pending = [link for link in dict.fromkeys(links) if link not in files]
    return files


def download_agent_skills_pages() -> str:
    """Download every page about writing skills, keeping the copy there is of one the site no longer serves.

    Returns what was done.
    """
    downloaded = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=PAGE_WORKERS) as pool:
        bodies = pool.map(download, AGENT_SKILLS_PAGES.values())
        for (name, url), body in zip(AGENT_SKILLS_PAGES.items(), bodies, strict=True):
            if body is None:
                report(f"Skipping {url}: the site does not serve it. Update AGENT_SKILLS_PAGES if it moved.")
                continue
            write_file(AGENT_SKILLS_ROOT / name, body)
            downloaded += 1
    return f"downloaded {downloaded} of {len(AGENT_SKILLS_PAGES)} pages"


def download(url: str) -> bytes | None:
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


def write_file(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)


def write_elevenlabs_readme() -> None:
    """Describe the clones and the documentation as they are now, once all of them are present."""
    if not all(path.exists() for path in (ELEVENLABS_DOCS, *(each.directory for each in ELEVENLABS_REFERENCES))):
        return
    readme = ELEVENLABS_README.format(
        clones=describe_clones(ELEVENLABS_REFERENCES),
        index=ELEVENLABS_DOCS_INDEX,
        fetched=modified_at(ELEVENLABS_DOCS / "llms.txt"),
        indexes=len(list(ELEVENLABS_DOCS.rglob("llms.txt"))),
        pages=len(list(ELEVENLABS_DOCS.rglob("*.md"))),
    )
    write_file(ELEVENLABS_ROOT / "README.md", readme.encode())


def write_agent_skills_readme() -> None:
    """Describe the clones and the pages as they are now, once every clone is present."""
    if not all(each.directory.exists() for each in AGENT_SKILLS_REFERENCES):
        return
    pages = [
        f"- [{name}]({name}) from <{url}> on {modified_at(AGENT_SKILLS_ROOT / name):%Y-%m-%d}"
        for name, url in AGENT_SKILLS_PAGES.items()
        if (AGENT_SKILLS_ROOT / name).exists()
    ]
    readme = AGENT_SKILLS_README.format(clones=describe_clones(AGENT_SKILLS_REFERENCES), pages="\n".join(pages))
    write_file(AGENT_SKILLS_ROOT / "README.md", readme.encode())


def describe_clones(references: list[Reference]) -> str:
    """A Markdown list of clones, each with the commit it is at."""
    lines = []
    for reference in references:
        name = reference.directory.name
        commit = commit_of(reference.directory)
        lines.append(
            f"- [{name}]({name}/) is [{reference.repository}]({reference.url}) at [{commit[:7]}]({reference.url}/commit/{commit})."
        )
    return "\n".join(lines)


def modified_at(path: Path) -> datetime.datetime:
    return datetime.datetime.fromtimestamp(path.stat().st_mtime, datetime.UTC)


# The READMEs are down here to keep their text out of the way of the code.
ELEVENLABS_README = """# ElevenLabs reference

`uv run setup-for-dev.py` writes this README and keeps this directory current. It updates the clones on every run and downloads the documentation only when `docs/llms.txt` is absent. `uv run setup-for-dev.py --update docs` downloads a fresh copy.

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

AGENT_SKILLS_README = """# Agent Skills reference

`uv run setup-for-dev.py` writes this README, updates the clones, and downloads the pages again. `--update repos` updates only the clones.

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


if __name__ == "__main__":
    main()
