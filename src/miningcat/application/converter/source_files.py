"""The files the converter starts from: sources/audiobook and sources/ebook, or files picked by the user."""

import shutil
import threading
from collections.abc import Callable
from pathlib import Path

from miningcat.application.converter.ebook_source import read_chapters
from miningcat.config.paths import paths
from miningcat.infrastructure.files.links import hard_link_or_copy
from miningcat.infrastructure.media.audio_files import glob_audio_files

Chapters = list[tuple[str, str]]


def sources() -> dict[str, list[Path]]:
    """The files already in sources/: its audio files, and its book (an EPUB, or text files)."""
    audio = glob_audio_files(paths.audiobook)
    epubs = sorted(paths.ebook.glob("*.epub")) if paths.ebook.exists() else []
    txts = sorted(paths.ebook.glob("*.txt")) if paths.ebook.exists() else []
    return {"audio": audio, "ebook": epubs[:1] or txts}


def normalize_ebook_selection(files: list[Path]) -> list[Path]:
    """One EPUB, or one or several text files (one chapter per file)."""
    epubs = [path for path in files if path.suffix.lower() == ".epub"]
    if epubs:
        return [epubs[0]]
    return sorted(files)


class ChapterCache:
    """The chapters of the last book read: a book is read for its chapter list, its frequency lists and the
    pipeline. Kept until one of its files changes."""

    def __init__(self):
        self._key: tuple | None = None
        self._chapters: Chapters = []
        self._lock = threading.Lock()

    def load(self, ebook_files: list[Path]) -> Chapters:
        if not ebook_files:
            return []
        key = tuple((str(path), path.stat().st_mtime_ns) for path in ebook_files)
        with self._lock:
            if key == self._key:
                return self._chapters
        chapters = read_chapters(ebook_files)
        with self._lock:
            self._key, self._chapters = key, chapters
        return chapters


_chapters = ChapterCache()


def load_chapters(ebook_files: list[Path]) -> Chapters:
    return _chapters.load(ebook_files)


def _gather(files: list[Path], folder: Path, label: str, log: Callable[[str], None]) -> None:
    folder.mkdir(parents=True)
    for file in files:
        target = folder / file.name
        target.unlink(missing_ok=True)
        hard_link_or_copy(file, target)
        log(f"  {label} : {file.name}\n")


def gather_sources(audio_files: list[Path], ebook_files: list[Path], log: Callable[[str], None]) -> None:
    """Puts the files picked by the user in a folder of their own (audiobook/ and ebook/), where the steps read them:
    the conversion takes these files only, and sources/audiobook and sources/ebook stay as the user left them."""
    log("Preparing source files\n")
    if paths.job_sources.exists():
        shutil.rmtree(paths.job_sources)
    _gather(audio_files, paths.job_sources / "audiobook", "audio", log)
    _gather(ebook_files, paths.job_sources / "ebook", "ebook", log)


def clear_output() -> None:
    """Deletes everything the converter made (output/)."""
    if paths.output.exists():
        shutil.rmtree(paths.output)
    paths.output.mkdir(parents=True, exist_ok=True)
