"""The dictionaries and frequency lists of a language installed in one click (domain/dictionary/recommended.py):
downloaded from their makers, made a frequency list when they're published in another format, then imported."""

import tempfile
import threading
from pathlib import Path

from miningcat.application.mining import preferences
from miningcat.application.mining.dictionaries.catalog import installed_sources, record_source
from miningcat.application.mining.dictionaries.import_jobs import import_jobs, import_list_or_dictionary
from miningcat.application.mining.dictionaries.importer import Progress
from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.infrastructure.dictionaries import remote, word_lists

# Part of the progress bar the download takes, the conversion and the import sharing the rest.
DOWNLOAD_SHARE = 0.5
_running: set[str] = set()  # the sources being installed
_running_lock = threading.Lock()


def _ticked(source: recommended.RecommendedSource, language: str) -> bool:
    """Ticked in the guided setup: a dictionary made for a reading system (CC-CEDICT in zhuyin) only when the user
    reads in it."""
    if source.reading_system:
        return source.reading_system == preferences.reading_system(language)
    return source.checked


def sources(language: str) -> list[dict]:
    """The language's sources, each saying whether it's installed and whether the guided setup ticks it."""
    installed = installed_sources()
    return [
        {**source.as_dict(), "checked": _ticked(source, language), "installed": source.id in installed}
        for source in recommended.for_language(language)
    ]


def _source(source_id: str, language: str) -> recommended.RecommendedSource:
    """The source to install, unless it's unknown or being installed already."""
    source = recommended.get(source_id)
    if source is None or language not in source.languages:
        raise DictionaryError("Unknown dictionary.")
    if source_id in _running:
        raise DictionaryError(f"“{source.title}” is being installed already.")
    return source


def install(source_id: str, language: str, progress: Progress) -> dict:
    """Downloads, converts if need be and imports a source. Returns the dictionary imported."""
    with _running_lock:
        source = _source(source_id, language)
        if source_id in installed_sources():
            raise DictionaryError(f"“{source.title}” is already installed.")
        _running.add(source_id)
    try:
        with tempfile.TemporaryDirectory(prefix="miningcat-recommended-", ignore_cleanup_errors=True) as folder:
            downloaded = Path(folder) / "download"

            def downloading(done: int, total: int) -> None:
                megabytes = f"{done / 1_048_576:.1f}" + (f" / {total / 1_048_576:.1f}" if total else "")
                progress(DOWNLOAD_SHARE * done / total if total else 0, f"Downloading… {megabytes} MB")

            remote.fetch(source.download, downloaded, downloading)
            progress(DOWNLOAD_SHARE, "Preparing…")
            dictionary = import_list_or_dictionary(
                word_lists.convert(source, downloaded, language, Path(folder) / "list.zip"),
                language,
                lambda fraction, message: progress(DOWNLOAD_SHARE + (1 - DOWNLOAD_SHARE) * fraction, message),
                f"{source.title}.zip",
            )
        record_source(source_id, dictionary["id"])
        return dictionary
    finally:
        with _running_lock:
            _running.discard(source_id)


def start_install(source_id: str, language: str) -> str:
    """Installs a source in the background: the job is followed like an import's. Returns the job's id."""
    with _running_lock:
        source = _source(source_id, language)
    return import_jobs.run(source.title, lambda progress: install(source_id, language, progress))
