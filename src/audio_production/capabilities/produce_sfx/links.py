"""Keep each sound with what made it, which is its call to ElevenLabs, and through that its chat, and its record, as its
file is renamed, moved, copied, and deleted, by the tool or outside it."""

from collections import defaultdict
import contextlib
from pathlib import Path, PurePosixPath

from audio_production.capabilities.produce_sfx import calls, saving
from audio_production.capabilities.produce_sfx.calls import Content, content_of
from audio_production.capabilities.produce_sfx.store import Located, located
from audio_production.schemas import AudioMove, AudioProductionError, AudioRelinking, SfxRecord
from audio_production.shared.audio.names import moved_path, within
from audio_production.shared.audio.store import found
from audio_production.shared.files import replace, write_atomically


def follow_move(name: str, new_name: str, workspace: Path | None = None) -> None:
    """Link the sound that was at `name`, or those in the folder it was, to what made them, at `new_name`."""
    place = located(workspace)
    if not place.folder.is_dir():
        return
    calls.moved(place.folder, name, new_name)
    names = saving.recorded(place.folder)
    moving = [each for each in names if within(each, name)]
    if name.casefold() != new_name.casefold():
        # What was kept for files that had these names and are no longer there.
        _forget([each for each in names if within(each, new_name) and each not in moving], place.folder)
    for each in moving:
        to = moved_path(each, name, new_name)
        path, target = saving.record_path(place.folder, each), saving.record_path(place.folder, to)
        target.parent.mkdir(parents=True, exist_ok=True)
        replace(path, target)
        record = saving.record(place.folder, to)
        if record is not None:
            write_atomically(target, record.model_copy(update={"name": to}).model_dump_json(indent=2))
    _clear_empty(place.folder / saving.RECORDS)


def follow_copy(name: str, new_name: str, workspace: Path | None = None) -> None:
    """Link the copy `new_name` of the sound `name` to what made the sound."""
    place = located(workspace)
    if not place.folder.is_dir():
        return
    unlink(new_name, workspace)
    calls.copied(place.folder, name, new_name)
    record = saving.record(place.folder, name)
    if record is not None:
        saving.keep_record(place.folder, record.model_copy(update={"name": new_name}))


def unlink(name: str, workspace: Path | None = None) -> None:
    """Link what made the sound `name`, or those in the folder it was, to them no more, since they were deleted or are
    gone and other audio has the name. What their takes hold is kept, so one put back from the trash is known again."""
    place = located(workspace)
    if place.folder.is_dir():
        calls.unlinked(place.folder, name)
        _forget([each for each in saving.recorded(place.folder) if within(each, name)], place.folder)


def relink(likely: list[str] | None = None, workspace: Path | None = None) -> AudioRelinking:
    """Find the files of the sounds that have none where they were, by what the files hold, and link the files that
    hold what a sound does and are linked to nothing. The moves found are for the caller to follow."""
    place = located(workspace)
    if not place.folder.is_dir():
        return AudioRelinking()
    names = found(place.root, place.data).names
    there = {name.casefold() for name in names}
    generations = _generations(place)
    ledger = calls.load(place.folder)
    contents = {**ledger.contents, **_unread_contents(place, generations, there, set(ledger.contents))}
    if len(contents) > len(ledger.contents):
        calls.read_contents(place.folder, contents)
    known = {name.casefold() for name in generations}
    gone = sorted((name for name in generations if name.casefold() not in there), key=str.casefold)
    free = [name for name in names if name.casefold() not in known]
    holding = _holding(place, free, contents)
    relinking = AudioRelinking()
    for generation, files in holding.items():
        left = [name for name in gone if generations[name] == generation]
        # The files all hold the same, so which had which name matters only where one kept its own.
        for name, new_name in _paired(left, files):
            relinking.relinked.append(AudioMove(name=name, new_name=new_name))
            files.remove(new_name)
            gone.remove(name)
        for name in files:
            if _link(place, name, generation, contents[generation]):
                relinking.linked.append(name)
    taken = {name for files in holding.values() for name in files} | {move.new_name for move in relinking.relinked}
    maybe = _by_file_name(gone, [name for name in free if name not in taken])
    wanted = {name.replace("\\", "/").casefold() for name in likely or []}
    unknown = wanted - {name.casefold() for name in maybe}
    if unknown:
        raise AudioProductionError(
            f"{', '.join(sorted(unknown))} has no likely file to take. The sounds that have one: "
            f"{', '.join(maybe) or 'none'}.",
            "no-such-audio",
        )
    for name, new_name in maybe.items():
        move = AudioMove(name=name, new_name=new_name)
        (relinking.relinked if name.casefold() in wanted else relinking.likely).append(move)
    relinking.gone = [name for name in gone if name not in maybe]
    return relinking


def _generations(place: Located) -> dict[str, str | None]:
    """Each sound's file, there or not, with the generation id of the take it was saved from, when that is known."""
    generations: dict[str, str | None] = {}
    for name in saving.recorded(place.folder):
        record = saving.record(place.folder, name)
        generations[name] = record.generation_id if record is not None else None
    for call in calls.load(place.folder).calls:
        for take in call.takes:
            generations.update(dict.fromkeys(take.files, take.generation_id))
    return generations


def _unread_contents(
    place: Located, generations: dict[str, str | None], there: set[str], read: set[str]
) -> dict[str, Content]:
    """What the files of the takes not `read` hold, for takes saved in another clone."""
    contents: dict[str, Content] = {}
    for name, generation in generations.items():
        if generation is not None and generation not in read and name.casefold() in there:
            with contextlib.suppress(OSError):
                contents.setdefault(generation, content_of(place.root / name))
    return contents


def _holding(place: Located, free: list[str], contents: dict[str, Content]) -> dict[str, list[str]]:
    """The files among `free` that hold what a take does, by the take's generation id. Only one of the size of a take is
    read."""
    by_size: dict[int, dict[str, str]] = defaultdict(dict)
    for generation, content in contents.items():
        by_size[content.size_bytes][content.sha256] = generation
    holding: dict[str, list[str]] = defaultdict(list)
    for name in free:
        with contextlib.suppress(OSError):
            same = by_size.get((place.root / name).stat().st_size)
            generation = same.get(content_of(place.root / name).sha256) if same else None
            if generation is not None:
                holding[generation].append(name)
    return holding


def _paired(gone: list[str], files: list[str]) -> list[tuple[str, str]]:
    """Each of `gone` with one of `files`, the one with its file name first, for as long as there are both."""
    pairs = list(_by_file_name(gone, files).items())
    left = [name for name in gone if all(name != paired for paired, _ in pairs)]
    spare = [name for name in files if all(name != paired for _, paired in pairs)]
    return [*pairs, *zip(left, spare, strict=False)]


def _by_file_name(gone: list[str], files: list[str]) -> dict[str, str]:
    """Each of `gone` with the one of `files` that has its file name, where one of each has it."""
    named: dict[str, list[str]] = defaultdict(list)
    wanting: dict[str, list[str]] = defaultdict(list)
    for name in files:
        named[PurePosixPath(name).name.casefold()].append(name)
    for name in gone:
        wanting[PurePosixPath(name).name.casefold()].append(name)
    return {
        waiting[0]: named[file_name][0]
        for file_name, waiting in wanting.items()
        if len(waiting) == 1 and len(named[file_name]) == 1
    }


def _link(place: Located, name: str, generation: str, content: Content) -> bool:
    """Link the file `name` to the take it holds, with a record of its own, and return whether what made the take is
    known here."""
    made = calls.saved(place.folder, generation, name, content)
    if made is not None:
        record = saving.record_of(name, made.take.duration_seconds or 0, made, made.take.session_id, generation)
    else:
        record = _recorded_as(place, generation)
    if record is None:
        return False
    saving.keep_record(place.folder, record.model_copy(update={"name": name}))
    return True


def _recorded_as(place: Located, generation: str) -> SfxRecord | None:
    """The record of another file of the take."""
    records = (saving.record(place.folder, name) for name in saving.recorded(place.folder))
    return next((record for record in records if record is not None and record.generation_id == generation), None)


def _forget(names: list[str], folder: Path) -> None:
    for name in names:
        saving.record_path(folder, name).unlink(missing_ok=True)
    _clear_empty(folder / saving.RECORDS)


def _clear_empty(records: Path) -> None:
    for folder, _, _ in records.walk(top_down=False):
        with contextlib.suppress(OSError):
            folder.rmdir()
