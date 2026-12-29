import shutil
import threading
from pathlib import Path

from miningcat.application.mining import frequency
from miningcat.config.paths import paths
from miningcat.domain.dictionary import stroke_orders
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.domain.languages import LANGUAGES
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_repository import DictionaryRepository
from miningcat.infrastructure.persistence.settings_store import settings

# The parts of a dictionary's definitions are the blocks of the popup and the card creator.
# They are definitions in another language or in the word's language, examples, and forms of other words (casa as a form of casar).
# They are also notes (grammar, etymology, spellings) and the link to the entry on the dictionary's site.
PARTS = ("translations", "monolingual", "examples", "forms", "notes", "source")
_DISPLAY_SETTING = "dictionary_display"  # Each dictionary id maps to {"popup": [parts], "card": [parts]}.
# The setting is read, changed and written back: two requests at once (two boxes ticked quickly) would lose one change.
_display_lock = threading.Lock()
# The recommended dictionaries installed (application/mining/dictionaries/recommended.py): source id -> dict id.
_SOURCES_SETTING = "recommended_dictionaries"
_sources_lock = threading.Lock()  # Installs of a dictionary and of a list can end at the same time.


def list_dictionaries() -> list[dict]:
    """The dictionaries installed, each with the "languages" that use it: several for a stroke order."""
    with database.session() as conn:
        found = DictionaryRepository(conn).all()
    return [{**dictionary, "languages": _languages(dictionary)} for dictionary in found]


def _languages(dictionary: dict) -> list[str]:
    drawn = stroke_orders.languages_drawn_with(dictionary["stroke_standard"])
    return list(dict.fromkeys([dictionary["language"], *drawn]))


def get_dictionary(dict_id: int) -> dict:
    with database.session() as conn:
        dictionary = DictionaryRepository(conn).get(dict_id)
    if dictionary is None:
        raise DictionaryError("Unknown dictionary.")
    return dictionary


def installed_sources(dictionaries: list[dict] | None = None) -> set[str]:
    """The recommended sources installed, and not deleted since (`dictionaries`: list_dictionaries(), when read)."""
    existing = {dictionary["id"] for dictionary in (list_dictionaries() if dictionaries is None else dictionaries)}
    return {source for source, dict_id in (settings.get(_SOURCES_SETTING, {}) or {}).items() if dict_id in existing}


def record_source(source_id: str, dict_id: int) -> None:
    with _sources_lock:
        settings.set(_SOURCES_SETTING, {**(settings.get(_SOURCES_SETTING, {}) or {}), source_id: dict_id})


def update_dictionary(dict_id: int, enabled: bool | None = None, language: str | None = None) -> dict:
    get_dictionary(dict_id)
    with database.session() as conn:
        repository = DictionaryRepository(conn)
        if enabled is not None:
            repository.set_enabled(dict_id, enabled)
        if language is not None:
            if language not in LANGUAGES:
                raise DictionaryError(f"Unsupported language: {language}")
            repository.set_language(dict_id, language)
    return get_dictionary(dict_id)


def reorder(dict_ids: list[int]) -> None:
    """Sets the lookup order of the dictionaries: the first one comes first in the results."""
    with database.session() as conn:
        repository = DictionaryRepository(conn)
        for position, dict_id in enumerate(dict_ids):
            repository.set_priority(int(dict_id), position)


def displays(dict_ids) -> dict[int, dict]:
    """What the popup shows of each dictionary's definitions ("popup", every part by default) and what the card
    creator puts in the card ("card": None when not chosen, the card creator then takes the translations, else the
    entry's first part), by id. The setting alone: the popup asks it at each lookup."""
    stored = settings.get(_DISPLAY_SETTING, {}) or {}
    out = {}
    for dict_id in dict_ids:
        chosen = stored.get(str(dict_id)) or {}
        out[dict_id] = {"popup": list(chosen.get("popup", PARTS)), "card": chosen.get("card")}
    return out


def display(dict_id: int) -> dict:
    return displays([dict_id])[dict_id]


def set_display(dict_id: int, popup=None, card=None) -> dict:
    """Changes what the popup shows of a dictionary and what its cards take (None: unchanged)."""
    get_dictionary(dict_id)
    for parts in (popup, card):
        if parts is not None and (not isinstance(parts, list) or any(part not in PARTS for part in parts)):
            raise DictionaryError(f"The parts of a definition are {', '.join(PARTS)}.")
    with _display_lock:
        stored = settings.get(_DISPLAY_SETTING, {}) or {}
        entry = dict(stored.get(str(dict_id)) or {})
        for key, parts in (("popup", popup), ("card", card)):
            if parts is not None:
                entry[key] = [part for part in PARTS if part in parts]
        settings.set(_DISPLAY_SETTING, {**stored, str(dict_id): entry})
    return display(dict_id)


def delete_dictionary(dict_id: int) -> None:
    with database.session() as conn:
        DictionaryRepository(conn).delete(dict_id)
    with (
        database.session() as conn
    ):  # The deletion is committed first, so that refreshing the statistics cannot undo it.
        DictionaryRepository(conn).refresh_statistics()
    # SQLite gives a deleted dictionary's id to the next one imported, so the settings that name it forget it once it is gone.
    # Its choices stay when the deletion fails.
    with _display_lock:
        stored = settings.get(_DISPLAY_SETTING, {}) or {}
        if str(dict_id) in stored:
            settings.set(_DISPLAY_SETTING, {key: value for key, value in stored.items() if key != str(dict_id)})
    with _sources_lock:
        stored = settings.get(_SOURCES_SETTING, {}) or {}
        if dict_id in stored.values():
            settings.set(_SOURCES_SETTING, {key: value for key, value in stored.items() if value != dict_id})
    frequency.forget_list(dict_id)
    shutil.rmtree(paths.dictionary_media(dict_id), ignore_errors=True)


def media_path(dict_id: int, ref: str) -> Path:
    """An image of a dictionary's glossaries."""
    base = paths.dictionary_media(dict_id).resolve()
    path = (base / ref).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise DictionaryError("No such image.")
    return path
