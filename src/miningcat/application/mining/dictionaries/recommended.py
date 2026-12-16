"""The dictionaries and frequency lists of a language installed in one click (domain/dictionary/recommended.py):
downloaded from their makers, made a frequency list when they're published in another format, then imported."""

import shutil
import tempfile
import threading
from pathlib import Path

from miningcat.application.mining import frequency, preferences
from miningcat.application.mining.dictionaries.catalog import list_dictionaries
from miningcat.application.mining.dictionaries.import_jobs import import_jobs
from miningcat.application.mining.dictionaries.importer import Progress, import_dictionary
from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.infrastructure.dictionaries import remote, word_lists
from miningcat.infrastructure.persistence.settings_store import settings

SETTING = "recommended_dictionaries"  # {source id: {"id", "title", "revision"} of the dictionary it became}
# Part of the progress bar the download takes, the conversion and the import sharing the rest.
DOWNLOAD_SHARE = 0.5
# The settings are read, changed and written back by jobs running at once (a dictionary and a list).
_lock = threading.Lock()
_running: set[str] = set()  # the sources being installed


def _installed() -> dict[str, int]:
    """{source id: dictionary id} of the sources installed and still there: the same id, title and revision (SQLite
    gives a deleted dictionary's id to the next one imported)."""
    stored = settings.get(SETTING, {}) or {}
    existing = {(d["id"], d["title"], d["revision"]) for d in list_dictionaries()}
    return {
        source: entry["id"]
        for source, entry in stored.items()
        if isinstance(entry, dict) and (entry.get("id"), entry.get("title"), entry.get("revision")) in existing
    }


def _ticked(source: recommended.RecommendedSource, language: str) -> bool:
    if source.group == "cc-cedict":
        # the CC-CEDICT that writes readings as the user reads them
        return (source.id == "cc-cedict-zhuyin") == (preferences.reading_system(language) == "zhuyin")
    return source.checked


def sources(language: str) -> list[dict]:
    """The language's sources, each saying whether it's installed and whether the guided setup ticks it."""
    installed = _installed()
    return [
        {**source.as_dict(), "checked": _ticked(source, language), "installed": source.id in installed}
        for source in recommended.for_language(language)
    ]


def _record(source_id: str, dictionary: dict) -> None:
    with _lock:
        stored = dict(settings.get(SETTING, {}) or {})
        stored[source_id] = {k: dictionary[k] for k in ("id", "title", "revision")}
        settings.set(SETTING, stored)


def _use_frequency_list(language: str, dict_id: int) -> None:
    """A list installed is added to the ones the recommendations combine (a level list too: its rank, the easiest
    level first, says what to learn first). The lists chosen but disabled for now stay chosen."""
    with _lock:
        chosen = frequency.chosen_ids(language)
        if chosen is None:  # never chosen: the first list was used
            chosen = [ref["id"] for ref in frequency.references(language)]
        if dict_id not in chosen:
            frequency.choose(language, [*chosen, dict_id])


def install(source_id: str, language: str, progress: Progress) -> dict:
    """Downloads, converts if need be and imports a source. Returns the dictionary imported."""
    source = recommended.get(source_id)
    if source is None or language not in source.languages:
        raise DictionaryError("Unknown dictionary.")
    if source_id in _installed():
        raise DictionaryError(f"“{source.title}” is already installed.")
    with _lock:
        if source_id in _running:
            raise DictionaryError(f"“{source.title}” is being installed already.")
        _running.add(source_id)
    try:
        return _install(source, language, progress)
    finally:
        with _lock:
            _running.discard(source_id)


def _install(source: recommended.RecommendedSource, language: str, progress: Progress) -> dict:
    folder = Path(tempfile.mkdtemp(prefix="miningcat-recommended-"))
    try:
        downloaded = folder / "download"

        def downloading(done: int, total: int) -> None:
            megabytes = f"{done / 1_048_576:.1f}" + (f" / {total / 1_048_576:.1f}" if total else "")
            progress(DOWNLOAD_SHARE * done / total if total else 0, f"Downloading… {megabytes} MB")

        remote.fetch(source.download, downloaded, downloading)
        progress(DOWNLOAD_SHARE, "Preparing…")
        path = word_lists.convert(source, downloaded, language, folder / "list.zip")
        dictionary = import_dictionary(
            path,
            language,
            lambda fraction, message: progress(DOWNLOAD_SHARE + (1 - DOWNLOAD_SHARE) * fraction, message),
            f"{source.title}.zip",
        )
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    _record(source.id, dictionary)
    # a list, or a dictionary with word frequencies (Words.hk)
    if any(d["id"] == dictionary["id"] for d in frequency.lists(language)):
        _use_frequency_list(language, dictionary["id"])
    return dictionary


def start_install(source_id: str, language: str) -> str:
    """Installs a source in the background: the job is followed like an import's. Returns the job's id."""
    source = recommended.get(source_id)
    if source is None or language not in source.languages:
        raise DictionaryError("Unknown dictionary.")
    with _lock:
        if source_id in _running:
            raise DictionaryError(f"“{source.title}” is being installed already.")
    return import_jobs.run(source.title, lambda progress: install(source_id, language, progress))
