"""The app's tabs, opened and closed from outside its view, as by an agent showing the audio it made.

They are kept with what the person picked in the app, so an app open on the workspace shows a change within a second
or so, and one opened later opens on it.
"""

from collections.abc import Callable, Generator
import contextlib
from datetime import UTC, datetime
import itertools
import os
from pathlib import Path
import uuid

from audio_production.capabilities.app.settings import change_app_state, read_app_state
from audio_production.schemas import (
    AppDraft,
    AppMaking,
    AppState,
    AppTab,
    AppTabs,
    AudioCall,
    AudioProductionError,
    SoundKind,
)
from audio_production.shared.audio.names import moved_path, within
from audio_production.shared.audio.store import audio_named, directories, found
from audio_production.shared.runs.store import alive

# Longer than any sound takes to make, so the process id of one kept for longer is another process's by now. Four takes
# of ChatGPT Sound, made one after another, can take over an hour.
MAKING_SECONDS = 90 * 60


def list_tabs(workspace: Path | None = None) -> AppTabs:
    """The tabs open in the app for the workspace's audio, and the one shown. Reads only."""
    _, data = directories(workspace)
    state = read_app_state(data)
    return AppTabs(tabs=state.tabs, active=_active(state))


def open_tab(
    audio: list[str] | None = None,
    name: str | None = None,
    tab: str | None = None,
    focus: bool = True,
    workspace: Path | None = None,
    add: bool = False,
) -> AppTab:
    """Open a tab on `audio`, or give the open tab `tab` these files or this name, and return it as kept. With `add`,
    the files go after the ones the tab has.

    Case is ignored in each of `audio`, a file named twice is in the tab once, and the names kept are the ones the
    files have.
    """
    root, data = directories(workspace)
    names = found(root, data).names if audio else []
    files = None if audio is None else list(dict.fromkeys(audio_named(each, names, root) for each in audio))
    title = (name or "").strip()

    def change(state: AppState) -> tuple[AppState, AppTab]:
        tabs = list(state.tabs)
        if tab is None:
            opened = _inserted(tabs, title, files or [], _active(state))
        else:
            at = _index(tabs, tab, root)
            kept = tabs[at]
            has = kept.audio if files is None or add else []
            opened = kept.model_copy(
                update={"name": title or kept.name, "audio": list(dict.fromkeys([*has, *(files or [])]))}
            )
            tabs[at] = opened
        active = opened.id if focus else state.active
        return state.model_copy(update={"tabs": tabs, "active": active}), opened

    return change_app_state(change, data)[1]


class Making:
    """One sound's way into the app: a place in a tab from when it is asked for, and its files there once it is made."""

    def __init__(self, tab: str | None, workspace: Path | None) -> None:
        self._tab = tab.strip() if tab is not None else None
        self._workspace = workspace
        self._id: str | None = None

    def begun(self, name: str, prompt: str | None, takes: int, files: list[str], kind: SoundKind = "sfx") -> None:
        """Bring the tab into view, opening it when none has its name, with a place in it for the sound `name`: after
        the last of `files`, which are the sound's earlier ones, or after every file."""
        if self._tab is None:
            return
        _, data = directories(self._workspace)
        title, making_id = self._tab, uuid.uuid4().hex

        def change(state: AppState) -> tuple[AppState, None]:
            tabs = list(state.tabs)
            tab, opened = _named(tabs, title, _active(state))
            making = AppMaking(
                id=making_id,
                tab=tab.id,
                after=_place(tab, files),
                kind=kind,
                name=name,
                prompt=prompt,
                takes=takes,
                started=datetime.now(UTC),
                pid=os.getpid(),
                opened=opened,
            )
            return state.model_copy(update={"tabs": tabs, "active": tab.id, "making": [*state.making, making]}), None

        change_app_state(change, data)
        self._id = making_id

    def drafted(self, call: AudioCall, takes: int, files: list[str]) -> AppTab:
        """Keep the sound as a form in its place in the tab, which comes into view and is returned: the tab named, or the
        one shown. A form there for the same sound gives way to it."""
        _, data = directories(self._workspace)

        def change(state: AppState) -> tuple[AppState, AppTab]:
            tabs = list(state.tabs)
            shown = next((each for each in tabs if each.id == _active(state)), None)
            if self._tab is not None:
                tab, _ = _named(tabs, self._tab, _active(state))
            else:
                tab = shown or _inserted(tabs, "", [], None)
            draft = AppDraft(tab=tab.id, after=_place(tab, files), takes=takes, call=call)
            drafts = list(state.drafts)
            at = next((at for at, each in enumerate(drafts) if _same_sound(each, draft)), None)
            if at is None:
                drafts.append(draft)
            else:
                drafts[at] = draft.model_copy(update={"after": drafts[at].after})
            return state.model_copy(update={"tabs": tabs, "active": tab.id, "drafts": drafts}), tab

        return change_app_state(change, data)[1]

    def made(self, audio: list[str]) -> AppTab | None:
        """Mark `audio`, the sound's files, as new in the app, and put them in its place in the tab, which is returned
        as kept. None when it has no tab, as when the person closed it meanwhile."""
        root, data = directories(self._workspace)
        names = found(root, data).names
        files = list(dict.fromkeys(audio_named(each, names, root) for each in audio))

        def change(state: AppState) -> tuple[AppState, str | None]:
            state, tab_id = _placed(state, self._id, files)
            # A sound saved over one that is open changes that one's tab too.
            tabs = [
                each if set(files).isdisjoint(each.audio) else each.model_copy(update={"new": True})
                for each in state.tabs
            ]
            # Without those since deleted, so what is never clicked does not pile up.
            new = [each for each in dict.fromkeys([*state.new_audio, *files]) if each in names]
            return state.model_copy(update={"tabs": tabs, "new_audio": new}), tab_id

        state, shown = change_app_state(change, data)
        self._id = None
        return next((each for each in state.tabs if each.id == shown), None)

    def drop(self) -> None:
        """Let go of the sound's place in the tab, unless its files took it."""
        if self._id is not None:
            _, data = directories(self._workspace)
            dropped, self._id = self._id, None
            # Why the sound was not made is what its caller hears, and not that the app could not be told.
            with contextlib.suppress(AudioProductionError):
                change_app_state(lambda state: (_without(state, {dropped}), None), data)


@contextlib.contextmanager
def making(tab: str | None, workspace: Path | None = None) -> Generator[Making]:
    """Shows the sound the block makes in the app's tab named `tab`, when one is named, and lets go of its place there
    when the block ends without it."""
    shown = Making(tab, workspace)
    try:
        yield shown
    finally:
        shown.drop()


def drop_gone(workspace: Path | None = None) -> None:
    """Let go of the sounds whose process ended without letting go of them, as one that was killed does."""
    _, data = directories(workspace)

    def gone(state: AppState) -> set[str]:
        now = datetime.now(UTC)
        return {
            each.id
            for each in state.making
            if not alive(each.pid) or (now - each.started).total_seconds() > MAKING_SECONDS
        }

    if gone(read_app_state(data)):
        change_app_state(lambda state: (_without(state, gone(state)), None), data)


def _named(tabs: list[AppTab], title: str, shown: str | None) -> tuple[AppTab, bool]:
    """The tab named `title`, opened in `tabs` when there is none, and whether it was."""
    named = [each for each in tabs if each.name.casefold() == title.casefold()]
    # Of several with the name, the person means the one they are on.
    tab = next((each for each in named if each.id == shown), named[0] if named else None)
    return (tab, False) if tab is not None else (_inserted(tabs, title, [], shown), True)


def _place(tab: AppTab, files: list[str]) -> str | None:
    """The audio file of the tab a sound goes after: the last of its own `files` there, or else the last there is."""
    return next((each for each in reversed(tab.audio) if each in files), next(reversed(tab.audio), None))


def _same_sound(draft: AppDraft, other: AppDraft) -> bool:
    def sound(each: AppDraft) -> tuple[str, str, str]:
        return each.tab, each.call.kind, (each.call.label or "").casefold()

    return sound(draft) == sound(other)


def _placed(state: AppState, making_id: str | None, files: list[str]) -> tuple[AppState, str | None]:
    """`state` with `files` in the place of the sound `making_id`, which they are, and the id of the tab that is in."""
    tabs, making = list(state.tabs), list(state.making)
    mine = next((at for at, each in enumerate(making) if each.id == making_id), None)
    if mine is None:
        return state, None
    place = making.pop(mine)
    at = next((at for at, each in enumerate(tabs) if each.id == place.tab), None)
    if at is None:
        return state.model_copy(update={"making": making}), None
    has = tabs[at].audio
    added = [each for each in files if each not in has]
    index = 0 if place.after is None else has.index(place.after) + 1 if place.after in has else len(has)
    tabs[at] = tabs[at].model_copy(update={"audio": [*has[:index], *added, *has[index:]]})
    # Those asked for later in the same place stay after it.
    making = [
        each.model_copy(update={"after": added[-1]})
        if added and later >= mine and (each.tab, each.after) == (place.tab, place.after)
        else each
        for later, each in enumerate(making)
    ]
    return state.model_copy(update={"tabs": tabs, "making": making}), place.tab


def _without(state: AppState, dropped: set[str]) -> AppState:
    """`state` without the sounds `dropped`, by their ids, of which nothing came. A tab opened for them that is left
    with nothing closes, and the one it opened from is shown again."""
    tabs, active = list(state.tabs), _active(state)
    left = [each for each in state.making if each.id not in dropped]
    filled = {each.tab for each in state.drafts}
    for tab_id in {each.tab for each in state.making if each.id in dropped and each.opened}:
        other = next((at for at, each in enumerate(left) if each.tab == tab_id), None)
        if other is not None:
            left[other] = left[other].model_copy(update={"opened": True})
            continue
        at = next((at for at, each in enumerate(tabs) if each.id == tab_id and not each.audio), None)
        if at is not None and tab_id not in filled:
            del tabs[at]
            if active == tab_id:
                active = tabs[max(at - 1, 0)].id if tabs else None
    return state.model_copy(update={"tabs": tabs, "active": active, "making": left})


def show_recording(name: str, workspace: Path) -> None:
    """Put a recording just started, whose file is `name`, at the end of the tab shown."""
    _, data = directories(workspace)

    def change(state: AppState) -> tuple[AppState, None]:
        tabs = list(state.tabs)
        active = _active(state)
        at = next((at for at, each in enumerate(tabs) if each.id == active), None)
        if at is None:
            active = _inserted(tabs, "", [name], None).id
        else:
            tabs[at] = tabs[at].model_copy(update={"audio": list(dict.fromkeys([*tabs[at].audio, name]))})
        return state.model_copy(update={"tabs": tabs, "active": active}), None

    change_app_state(change, data)


def follow_move(name: str, new_name: str, workspace: Path | None = None) -> None:
    """Keep what the app has for the audio file or the folder `name` under `new_name`."""
    _rename(lambda path: moved_path(path, name, new_name), workspace)


def follow_delete(name: str, workspace: Path | None = None) -> None:
    """Take the audio file `name`, or those in the folder it was, out of every tab."""
    _rename(lambda path: None if within(path, name) else path, workspace)


def _rename(after: Callable[[str], str | None], workspace: Path | None) -> None:
    """Keep each path the app has as what `after` makes of it, and leave out those it makes None. Changes nothing when
    that changes no path, so a view that is open does not read the state again."""
    _, data = directories(workspace)

    def renamed(paths: list[str]) -> list[str]:
        return list(dict.fromkeys(path for path in map(after, paths) if path is not None))

    def follow(state: AppState) -> AppState:
        new = renamed(state.new_audio)
        tabs = []
        for tab in state.tabs:
            audio = renamed(tab.audio)
            # As once the person has seen what was new in it.
            still_new = tab.new and (audio == tab.audio or not set(new).isdisjoint(audio))
            tabs.append(tab.model_copy(update={"audio": audio, "new": still_new}))
        making = [
            each if each.after is None else each.model_copy(update={"after": after(each.after) or each.after})
            for each in state.making
        ]
        drafts = [
            each if each.after is None else each.model_copy(update={"after": after(each.after) or each.after})
            for each in state.drafts
        ]
        return state.model_copy(
            update={
                "tabs": tabs,
                "new_audio": new,
                "closed_folders": renamed(state.closed_folders),
                "closed_reference_folders": renamed(state.closed_reference_folders),
                "making": making,
                "drafts": drafts,
            }
        )

    kept = read_app_state(data)
    if follow(kept) != kept:
        change_app_state(lambda state: (follow(state), None), data)


def close_tab(tab: str, workspace: Path | None = None) -> AppTab:
    """Close the tab `tab`, leaving its files where they are, and return it as it was."""
    root, data = directories(workspace)

    def change(state: AppState) -> tuple[AppState, AppTab]:
        tabs = list(state.tabs)
        at = _index(tabs, tab, root)
        active = _active(state)
        closed = tabs.pop(at)
        if closed.id == active:
            # As in the view: the tab after it comes into view, or the one before when it was the last.
            active = tabs[min(at, len(tabs) - 1)].id if tabs else None
        making = [each for each in state.making if each.tab != closed.id]
        drafts = [each for each in state.drafts if each.tab != closed.id]
        return state.model_copy(update={"tabs": tabs, "active": active, "making": making, "drafts": drafts}), closed

    return change_app_state(change, data)[1]


def _inserted(tabs: list[AppTab], title: str, files: list[str], shown: str | None) -> AppTab:
    """A new tab, put in `tabs` after the one `shown`."""
    # Numbered as the view numbers a tab it opens: the first number no tab has in its id or its name.
    number = next(
        number
        for number in itertools.count(1)
        if all(each.id != str(number) and each.name != f"Tab {number}" for each in tabs)
    )
    opened = AppTab(id=str(number), name=title or f"Tab {number}", audio=files)
    tabs.insert(next((at + 1 for at, each in enumerate(tabs) if each.id == shown), len(tabs)), opened)
    return opened


def _active(state: AppState) -> str | None:
    """The id of the tab the view shows for `state`: the one kept as active, or the first when that one is not open."""
    if any(each.id == state.active for each in state.tabs):
        return state.active
    return state.tabs[0].id if state.tabs else None


def _index(tabs: list[AppTab], tab: str, root: Path) -> int:
    for at, each in enumerate(tabs):
        if each.id == tab:
            return at
    known = ", ".join(f"{each.id} ({each.name})" for each in tabs) or "none"
    raise AudioProductionError(
        f"There is no tab with the id {tab!r} open in the app for {root}. The tabs open: {known}. Pass the id of one "
        "of them, as `list-tabs` prints it, or the --workspace it is in.",
        "no-such-tab",
    )
