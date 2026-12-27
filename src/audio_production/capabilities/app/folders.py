"""Local Tk dialogs for selecting files, folders, or secrets, and revealing files in the file manager."""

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

# A secret is typed here and not in the app's view, whose calls pass through whatever host shows the app.
SECRET_SCRIPT = """
import json
import sys
import tkinter
from tkinter import ttk

title, label = sys.argv[1:3]
root = tkinter.Tk()
root.title(title)
root.resizable(False, False)
root.attributes("-topmost", True)
value = tkinter.StringVar()
answer = {"value": None}


def accept(event=None):
    answer["value"] = value.get()
    root.destroy()


def cancel(event=None):
    root.destroy()


frame = ttk.Frame(root, padding=16)
frame.grid()
ttk.Label(frame, text=label, wraplength=380, justify="left").grid(row=0, column=0, columnspan=2, sticky="w")
entry = ttk.Entry(frame, textvariable=value, show="*", width=56)
entry.grid(row=1, column=0, columnspan=2, pady=(8, 12), sticky="we")
ttk.Button(frame, text="Cancel", command=cancel).grid(row=2, column=0, sticky="e", padx=(0, 8))
ttk.Button(frame, text="Save", command=accept).grid(row=2, column=1, sticky="e")
frame.columnconfigure(0, weight=1)
root.bind("<Return>", accept)
root.bind("<Escape>", cancel)
root.protocol("WM_DELETE_WINDOW", cancel)
root.update_idletasks()
left = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
top = (root.winfo_screenheight() - root.winfo_reqheight()) // 3
root.geometry(f"+{left}+{top}")
entry.focus_force()
root.mainloop()
print(json.dumps(answer))
"""


def ask_secret(title: str, label: str, instead: str) -> str | None:
    """Prompt for a masked secret in a local Tk dialog; returns None if cancelled.

    Transfers the value over stdout from the child process rather than via CLI arguments, files, or logs. `instead`
    states the fallback instruction if Tk is unavailable.
    """
    value = json.loads(_answer(SECRET_SCRIPT, [title, label], instead))["value"]
    return (value or "").strip() or None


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
    return [Path(path) for path in json.loads(_answer(CHOOSE_SCRIPT, [str(directory), title, kind], instead))]


def _answer(script: str, arguments: list[str], instead: str) -> str:
    """What `script` prints once the person has answered its window."""
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-c", script, *arguments],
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
    return done.stdout
