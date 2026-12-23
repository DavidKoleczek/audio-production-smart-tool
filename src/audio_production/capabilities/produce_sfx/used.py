"""The files the agents that make a workspace's sound effects were given to work from."""

from pathlib import Path

from audio_production.capabilities.produce_sfx.store import located
from audio_production.shared.audio import moves
from audio_production.shared.audio.store import found
from audio_production.shared.runs import references, steering, store

# How many are returned, the latest.
USED = 50


def used_references(workspace: Path) -> list[Path]:
    """What the requests and messages in the workspace gave an agent, the latest first, each once, of what is still
    there."""
    place = located(workspace)
    names = found(place.root, place.data).names
    used: list[Path] = []
    copies: set[tuple[str, int]] = set()
    for run in reversed(store.load_runs(place.folder)):
        run_folder = store.run_folder(place.folder, run.id)
        told = [kept for message in steering.sent(run_folder) for kept in message.references]
        kept = [*run.request.get("references", []), *told]
        for path in reversed(references.files(run_folder, kept, place.workspace)):
            audio = references.audio_name(path, place.workspace)
            if audio is not None:
                now = audio if audio in names else moves.name_now(place.data, audio, names)
                if now is not None and place.root / now not in used:
                    used.append(place.root / now)
            elif path.is_file():
                # A file given to several runs is copied into each, so it counts once, by its name and size.
                copy = (path.name.lower(), path.stat().st_size)
                if copy not in copies:
                    copies.add(copy)
                    used.append(path)
        if len(used) >= USED:
            break
    return used[:USED]
