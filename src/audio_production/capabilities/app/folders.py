"""Asking the person for files or a folder, in a window of their own machine apart from the app's view, and showing them
one in their file manager."""

import json
from pathlib import Path
import subprocess
import sys

from audio_production.schemas import AudioProductionError

# Python's own Tk, run apart from the server: it shows the platform's native dialog on Windows and macOS, and a process
# of its own gives Tk the main thread macOS requires. The hidden window it hangs from stays on top, so the dialog shows
# above the browser that asked for it.
CHOOSE_SCRIPT = """
import json
import sys
import tkinter
from tkinter import filedialog

directory, title, kind = sys.argv[1:4]
root = tkinter.Tk()
root.withdraw()
root.attributes("-topmost", True)
root.update()
if kind == "files":
    chosen = list(filedialog.askopenfilenames(parent=root, initialdir=directory, title=title))
else:
    folder = filedialog.askdirectory(parent=root, initialdir=directory, title=title, mustexist=kind == "folder")
    chosen = [folder] if folder else []
print(json.dumps(chosen))
"""


def choose_files(directory: Path, title: str, instead: str) -> list[Path]:
    """Ask the person for files in their platform's file dialog, opened at `directory`; none when they cancel.

    `instead` says what to do when the dialog cannot show.
    """
    return _choose(directory, title, "files", instead)


def choose_folder(directory: Path, title: str, instead: str, must_exist: bool) -> Path | None:
    """Ask the person for a folder in their platform's folder dialog, opened at `directory`; None when they cancel.

    `instead` says what to do when the dialog cannot show. Unless `must_exist`, the folder may be one named in the
    dialog that is not there yet, where the platform's dialog takes a name.
    """
    return next(iter(_choose(directory, title, "folder" if must_exist else "new-folder", instead)), None)


def show_in_file_manager(path: Path) -> None:
    """Show `path` in the platform's file manager: a folder opened, and a file selected in the folder it is in, where the
    file manager can select one."""
    folder = path.is_dir()
    try:
        if sys.platform == "win32":
            # Explorer takes `/select,` and the path as one argument, which a list of arguments would quote apart.
            subprocess.Popen(f'explorer "{path}"' if folder else f'explorer /select,"{path}"')
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)] if folder else ["open", "-R", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path if folder else path.parent)])
    except OSError as error:
        raise AudioProductionError(
            f"The file manager could not be opened: {error}. Open {path} in it yourself."
        ) from None


def _choose(directory: Path, title: str, kind: str, instead: str) -> list[Path]:
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-c", CHOOSE_SCRIPT, str(directory), title, kind],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as error:
        raise AudioProductionError(f"Could not show a window to ask in: {error}. To go on, {instead}.") from None
    if done.returncode != 0:
        reason = done.stderr.strip().splitlines()[-1] if done.stderr.strip() else f"exit code {done.returncode}"
        raise AudioProductionError(
            f"Could not show a window to ask in: {reason}. It needs Tk in the Python running the app. To go on, "
            f"{instead}."
        )
    return [Path(path) for path in json.loads(done.stdout)]
