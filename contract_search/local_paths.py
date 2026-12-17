"""Keep this machine's folder names out of saved results.

A tool that writes a file returns the file's full path, and the full path of
anything on a personal machine holds the name of its home folder. Results are
committed and published, so before a result is saved the project folder is
written as <project> and the home folder as ~.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
PROJECT = "<project>"
HOME = "~"
NOTE = f"This machine's project folder is written as {PROJECT} and its home folder as {HOME}."


def without_local_folders(text: str, root: Path = ROOT, home: Path | None = None) -> str:
    """`text` with the two folders' real paths replaced."""
    home = Path.home() if home is None else home
    # The project folder first: it is usually inside the home folder.
    for folder, shown in ((root, PROJECT), (home, HOME)):
        # A file:// link spells some characters differently (a space is %20).
        for spelling in (str(folder), quote(str(folder))):
            text = text.replace(spelling, shown)
    return text
