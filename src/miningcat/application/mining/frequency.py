import threading

from miningcat.application.mining import preferences
from miningcat.domain.dictionary.frequency_ranks import combine, rank_in, ranks_from_rows
from miningcat.domain.languages import CHINESE_LANGUAGES
from miningcat.domain.words.forms import preferred_form
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_queries import DictionaryQueries
from miningcat.infrastructure.persistence.settings_store import settings
from miningcat.infrastructure.persistence.word_repository import WordRepository

SETTING = (
    "frequency_lists"  # Each language maps to dictionary ids, or to a single id from before lists could be combined.
)
# The setting is read, changed and written back: by the settings page and by the imports running in the background.
_choice_lock = threading.Lock()
# The recommended words are the first LIMIT_BASE of the list, and LIMIT_PER_KNOWN_WORD more per known word of it.
LIMIT_BASE = 1000
LIMIT_PER_KNOWN_WORD = 2


class _FrequencyCache:
    """The ranks of each frequency list, and the number of its words the user knows, until they change."""

    def __init__(self):
        self.lock = threading.Lock()
        self.ranks: dict[
            int, tuple[tuple, dict[str, int]]
        ] = {}  # Each dictionary id maps to (key, {expression: rank}).
        self.combined: dict[
            str, tuple[tuple, dict[str, int]]
        ] = {}  # Each language maps to (key, the combined ranks of its lists).
        self.known: dict[str, tuple[tuple, int]] = {}  # Each language maps to (key, the known words of the lists).
        self.ordered: dict[str, tuple[dict, list[str]]] = {}  # Each language maps to (table, its words by rank).

    def clear(self) -> None:
        with self.lock:
            self.ranks.clear()
            self.combined.clear()
            self.known.clear()
            self.ordered.clear()


_cache = _FrequencyCache()


def lists(language: str) -> list[dict]:
    """The dictionaries of a language that have word frequencies, in the dictionary order."""
    with database.session() as conn:
        return DictionaryQueries(conn).frequency_lists(language)


def _chosen_ids(language: str) -> list[int] | None:
    """The lists chosen in the settings (None: never chosen)."""
    chosen = (settings.get(SETTING, {}) or {}).get(language)
    if chosen is None:
        return None
    return [chosen] if isinstance(chosen, int) else [list_id for list_id in chosen if isinstance(list_id, int)]


def references(language: str) -> list[dict]:
    """The enabled frequency lists used for the language, combined: the ones chosen in the settings, else the first one
    (none when the user unticked them all)."""
    available = [dictionary for dictionary in lists(language) if dictionary["enabled"]]
    chosen = _chosen_ids(language)
    if chosen is None:
        return available[:1]
    return [dictionary for dictionary in available if dictionary["id"] in chosen]


def choose(language: str, dict_ids: list[int]) -> None:
    unknown = set(dict_ids) - {dictionary["id"] for dictionary in lists(language)}
    if unknown:
        raise ValueError("This dictionary has no word frequencies.")
    with _choice_lock:
        chosen = dict(settings.get(SETTING, {}) or {})
        chosen[language] = list(dict.fromkeys(dict_ids))
        settings.set(SETTING, chosen)


def add_list(language: str, dict_id: int) -> None:
    """A list just imported joins the lists the recommendations combine. The lists chosen but disabled for now stay
    chosen; never chosen, the first list was the one used, and stays."""
    if dict_id not in {dictionary["id"] for dictionary in lists(language)}:
        return  # The list has no word frequencies, only pitch accents.
    with _choice_lock:
        chosen = _chosen_ids(language)
        if chosen is None:
            chosen = [ref["id"] for ref in references(language)]
        if dict_id not in chosen:
            stored = dict(settings.get(SETTING, {}) or {})
            stored[language] = [*chosen, dict_id]
            settings.set(SETTING, stored)


def forget_list(dict_id: int) -> None:
    """A list deleted leaves the lists chosen: SQLite gives its id to the next dictionary imported."""
    with _choice_lock:
        stored = settings.get(SETTING, {}) or {}
        kept = {
            language: [list_id for list_id in ids if list_id != dict_id] if isinstance(ids, list) else ids
            for language, ids in stored.items()
        }
        kept = {language: ids for language, ids in kept.items() if ids != dict_id}
        if kept != stored:
            settings.set(SETTING, kept)


def ranks(dict_id: int, imported: float = 0) -> dict[str, int]:
    """{expression: rank} of a frequency list, 1 being the most frequent word."""
    key = (str(database.path), imported)
    with _cache.lock:
        cached = _cache.ranks.get(dict_id)
        if cached and cached[0] == key:
            return cached[1]
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        result = ranks_from_rows(queries.frequencies_of_list(dict_id), queries.counts_occurrences(dict_id))
    with _cache.lock:
        _cache.ranks[dict_id] = (key, result)
    return result


def _lists_key(refs: list[dict]) -> tuple:
    return (str(database.path), *((ref["id"], ref["imported"]) for ref in refs))


def _script(language: str) -> str | None:
    """For Chinese, the script the lists are written in once combined: the one the user learns (Traditional when both),
    so that a Simplified and a Traditional list share their words."""
    if language not in CHINESE_LANGUAGES:
        return None
    preference = preferences.chinese_script_preference(language)
    return preference if preference in ("traditional", "simplified") else "traditional"


def combined_ranks(language: str, refs: list[dict]) -> dict[str, int]:
    """{expression: rank} of the lists used for a language, combined into one (see frequency_ranks.combine)."""
    script = _script(language)
    key = (*_lists_key(refs), script)
    with _cache.lock:
        cached = _cache.combined.get(language)
        if cached and cached[0] == key:
            return cached[1]
    spell = (lambda word: preferred_form(language, word, script)) if script else None
    result = combine([ranks(ref["id"], ref["imported"]) for ref in refs], spell)
    with _cache.lock:
        _cache.combined[language] = (key, result)
        _cache.ordered.pop(language, None)  # The words are sorted from the previous table.
    return result


def ordered(language: str, table: dict[str, int]) -> list[str]:
    """The words of a table of combined_ranks, the most frequent first (sorted once per table)."""
    with _cache.lock:
        cached = _cache.ordered.get(language)
        if cached and cached[0] is table:
            return cached[1]
    result = sorted(table, key=lambda word: (table[word], word))
    with _cache.lock:
        _cache.ordered[language] = (table, result)
    return result


def known_in_list(language: str, refs: list[dict], table: dict[str, int]) -> int:
    """How many words of the frequency lists the user knows."""
    with database.session() as conn:
        repository = WordRepository(conn)
        key = (*_lists_key(refs), _script(language), *repository.known_signature(language))
        with _cache.lock:
            cached = _cache.known.get(language)
            if cached and cached[0] == key:
                return cached[1]
        expressions = repository.known_expressions(language)
    count = sum(1 for expression in expressions if rank_in(table, language, expression) is not None)
    with _cache.lock:
        _cache.known[language] = (key, count)
    return count


def _frontier(language: str, refs: list[dict], table: dict[str, int]) -> dict:
    known = known_in_list(language, refs, table)
    return {
        "dictionaries": [{"id": ref["id"], "title": ref["title"]} for ref in refs],
        "title": " + ".join(ref["title"] for ref in refs),
        "known": known,
        "words": len(table),
        "limit": LIMIT_BASE + LIMIT_PER_KNOWN_WORD * known,
    }


def frontier(language: str) -> dict | None:
    """{"dictionaries", "title", "known", "words", "limit"} of the language's frequency lists, combined, or None when
    it has none."""
    return Ranker(language).frontier


class Ranker:
    """Ranks of many words in the language's frequency lists, combined, and their limit (frontier None without a
    list)."""

    def __init__(self, language: str):
        self.language = language
        refs = references(language)
        self.table = combined_ranks(language, refs) if refs else {}
        self.frontier = _frontier(language, refs, self.table) if refs else None

    def rank(self, *words: str) -> int | None:
        return rank_in(self.table, self.language, *words) if self.table else None

    def frequent(self, *words: str) -> bool:
        """Whether a word is frequent enough to be recommended (any word, without a frequency list)."""
        if self.frontier is None:
            return True
        rank = self.rank(*words)
        return rank is not None and rank <= self.frontier["limit"]


def clear_cache() -> None:
    _cache.clear()
