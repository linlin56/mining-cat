"""The hanja of the Korean words, from the origins KRDICT gives and Unihan's lists."""

import json

from miningcat.domain.cards.hanja import written_form
from miningcat.domain.dictionary import glossary
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_queries import DictionaryQueries

# This hanja is in the list of the basic ones, which tells whether a dictionary has that list.
_BASIC_EXAMPLE = "學"


def hanja_of(words: list[str]) -> dict[str, str]:
    """{word in hangul: the same in hanja}, only for the words that a dictionary writes in one way.

    Many words are the same in hangul (사과 is 沙果 or 謝過), and nothing tells here which one is meant."""
    if not words:
        return {}
    unique = dict.fromkeys(words)
    forms: dict[str, dict[int, set[str]]] = {}
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        for row in queries.terms(list(queries.enabled_dictionaries("ko")), list(unique)):
            # The words written in hanja are found by their reading too, and say nothing of the others.
            if row["expression"] in unique:
                written = written_form(glossary.origin(json.loads(row["glossary"])))
                forms.setdefault(row["expression"], {}).setdefault(row["dict_id"], set()).add(written)
    found: dict[str, str] = {}
    for word, by_dictionary in forms.items():
        # A dictionary without any origin, such as Wiktionary, says nothing of the hanja.
        told = set().union(*(own for own in by_dictionary.values() if any(own)))
        if len(told) == 1:
            found[word] = told.pop()
    return found


def basic_hanja(characters: list[str]) -> set[str] | None:
    """Those of the characters among the 1,800 basic hanja, None without the dictionary that lists them (Unihan)."""
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        found = queries.characters(queries.enabled_dictionaries("ko"), [*characters, _BASIC_EXAMPLE])
    basic = {
        character
        for character, entries in found.items()
        if any(entry["stats"].get("hanja") == "basic" for entry in entries)
    }
    return basic.intersection(characters) if _BASIC_EXAMPLE in basic else None
