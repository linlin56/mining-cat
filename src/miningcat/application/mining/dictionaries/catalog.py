import shutil
import threading
from pathlib import Path

from miningcat.config.paths import paths
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.domain.languages import LANGUAGES
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_repository import DictionaryRepository
from miningcat.infrastructure.persistence.settings_store import settings

# The parts of a dictionary's definitions (the blocks of the popup and the card creator): definitions in another
# language, definitions in the word's language, examples, forms of other words (Wiktionary's "non-lemma": casa is also
# a form of casar), notes (grammar, etymology, spellings), and the link to the entry on the dictionary's site.
PARTS = ("translations", "monolingual", "examples", "forms", "notes", "source")
_DISPLAY_SETTING = "dictionary_display"  # dict id -> {"popup": [parts], "card": [parts]}
# The setting is read, changed and written back: two requests at once (two boxes ticked quickly) would lose one change.
_display_lock = threading.Lock()


def list_dictionaries() -> list[dict]:
    with database.session() as conn:
        return DictionaryRepository(conn).all()


def get_dictionary(dict_id: int) -> dict:
    with database.session() as conn:
        dictionary = DictionaryRepository(conn).get(dict_id)
    if dictionary is None:
        raise DictionaryError("Unknown dictionary.")
    return dictionary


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
        if parts is not None and (not isinstance(parts, list) or any(p not in PARTS for p in parts)):
            raise DictionaryError(f"The parts of a definition are {', '.join(PARTS)}.")
    with _display_lock:
        stored = settings.get(_DISPLAY_SETTING, {}) or {}
        entry = dict(stored.get(str(dict_id)) or {})
        for key, parts in (("popup", popup), ("card", card)):
            if parts is not None:
                entry[key] = [p for p in PARTS if p in parts]
        settings.set(_DISPLAY_SETTING, {**stored, str(dict_id): entry})
    return display(dict_id)


def delete_dictionary(dict_id: int) -> None:
    with database.session() as conn:
        DictionaryRepository(conn).delete(dict_id)
    with database.session() as conn:  # once the deletion is committed: refreshing the statistics can't undo it
        DictionaryRepository(conn).refresh_statistics()
    with _display_lock:  # once the dictionary is gone: its choices stay when the deletion fails
        stored = settings.get(_DISPLAY_SETTING, {}) or {}
        if str(dict_id) in stored:
            settings.set(_DISPLAY_SETTING, {k: v for k, v in stored.items() if k != str(dict_id)})
    shutil.rmtree(paths.dictionary_media(dict_id), ignore_errors=True)


def media_path(dict_id: int, ref: str) -> Path:
    """An image of a dictionary's glossaries."""
    base = paths.dictionary_media(dict_id).resolve()
    path = (base / ref).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise DictionaryError("No such image.")
    return path
