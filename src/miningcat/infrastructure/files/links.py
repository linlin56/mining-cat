import os
import shutil
from pathlib import Path


def hard_link_or_copy(source: Path, target: Path) -> None:
    """A hard link when both are on the same disk: it takes no room, and a movie or an audiobook can weigh several GB."""
    try:
        os.link(source.resolve(), target)
    except OSError:
        shutil.copy2(source, target)
