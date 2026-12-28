"""The transcript a run was given, kept in its folder: the only words its agent can have spoken."""

from pathlib import Path
import re
import unicodedata

TRANSCRIPT = "transcript.txt"
# A direction for the delivery, such as [whispers], which is not spoken.
TAG = re.compile(r"(\s*)\[[^\[\]]*\](\s*)")
SPACE_BEFORE_PUNCTUATION = re.compile(r"\s+([,.!?;:])")
DASHES = re.compile("[-\u2010-\u2015]+")
# An agent's shell can turn a curly quote into a straight one, which is spoken the same.
QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})


def keep(run_folder: Path, transcript: str) -> None:
    run_folder.mkdir(parents=True, exist_ok=True)
    (run_folder / TRANSCRIPT).write_text(transcript, encoding="utf-8", newline="")


def of_run(run_folder: Path) -> str | None:
    """The transcript of the run whose folder this is, or None when it was given none."""
    try:
        with (run_folder / TRANSCRIPT).open(encoding="utf-8", newline="") as file:
            return file.read()
    except FileNotFoundError:
        return None


def has(transcript: str, text: str) -> bool:
    """Whether `text` is a passage of the transcript, word for word, whatever directions either has."""
    spoken = _spoken(text)
    return bool(spoken) and spoken in _spoken(transcript)


def _spoken(text: str) -> str:
    plain = TAG.sub(lambda tag: " " if tag[1] or tag[2] else "", unicodedata.normalize("NFKC", text))
    plain = SPACE_BEFORE_PUNCTUATION.sub(r"\1", DASHES.sub("-", plain.translate(QUOTES)))
    return " ".join(plain.split())
