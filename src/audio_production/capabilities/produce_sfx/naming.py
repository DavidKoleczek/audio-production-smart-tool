"""How a sound's name, which its node on the flow has as its label, and the names of the files saved from it go
together."""

import re

SUFFIX = ".mp3"


def takes_of(label: str) -> re.Pattern[str]:
    """Matches the files the takes of the sound `label` are saved as: under its name, and that and a number."""
    return re.compile(rf"{re.escape(label)}(?:-(\d+))?{re.escape(SUFFIX)}", re.IGNORECASE)


def sound_name(label: str, files: list[str]) -> str:
    """What the sound `label` goes by, given the files saved from it: its label, until every one of them was renamed,
    and then the last one's name."""
    if not files or any(takes_of(label).fullmatch(file) for file in files):
        return label
    return files[-1].removesuffix(SUFFIX)
