"""Files that several processes read and write at once, such as two apps open on one workspace."""

from collections.abc import AsyncGenerator, Callable, Generator
import contextlib
from pathlib import Path
import tempfile
import time

from audio_production.schemas import AudioProductionError

# Windows refuses to replace a file another process has open, and to open one being replaced; both are brief.
REPLACE_ATTEMPTS = 20
REPLACE_WAIT_SECONDS = 0.05
LOCK_SECONDS = 10


@contextlib.contextmanager
def locked(path: Path) -> Generator[None]:
    """Holds the lock beside `path` while the block runs, so what one process reads there and then replaces, no other
    changes in between. The folder `path` is in must exist."""
    # Deferred so short-lived processes like the recorder do not pay filelock's asyncio import when only writing files.
    from filelock import FileLock, Timeout

    lock = FileLock(path.with_name(f"{path.name}.lock"))
    try:
        lock.acquire(timeout=LOCK_SECONDS)
    except Timeout:
        raise AudioProductionError(
            f"Another process has been changing {path} for over {LOCK_SECONDS} seconds. Try again once it is done."
        ) from None
    try:
        yield
    finally:
        lock.release()


@contextlib.asynccontextmanager
async def held(path: Path, seconds: float) -> AsyncGenerator[None]:
    """`locked` for a block that awaits, waiting up to `seconds` for the lock while the event loop goes on."""
    from filelock import AsyncFileLock, Timeout

    lock = AsyncFileLock(path.with_name(f"{path.name}.lock"), timeout=seconds)
    try:
        await lock.acquire()
    except Timeout:
        raise AudioProductionError(
            f"Other processes have been using {path} for over {seconds:g} seconds. Try again once they are done."
        ) from None
    try:
        yield
    finally:
        await lock.release()


def read_atomically(path: Path) -> str:
    # Windows refuses to open a file in the moment another process replaces it, as write_atomically does.
    for _ in range(REPLACE_ATTEMPTS - 1):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(REPLACE_WAIT_SECONDS)
    return path.read_text(encoding="utf-8")


def write_atomically(path: Path, content: str) -> None:
    # Written aside and renamed, because other processes read it while this one writes it. Each write has a file of its
    # own to rename, so two at once never take each other's.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as file:
        partial = Path(file.name)
        file.write(content.encode("utf-8"))
    try:
        replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)


def replace(partial: Path, path: Path) -> None:
    """Move the file at `partial` to `path`, over what is there, which every reader then sees whole."""
    _once_let_go(lambda: partial.replace(path))


def rename(path: Path, to: Path) -> None:
    """Move the file or the folder at `path` to `to`, which nothing has yet."""
    _once_let_go(lambda: path.rename(to))


def _once_let_go(move: Callable[[], object]) -> None:
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            move()
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(REPLACE_WAIT_SECONDS)
