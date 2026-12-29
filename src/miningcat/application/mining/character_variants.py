"""The variants among the characters of a language, told from the stroke order chosen and the dictionaries."""

import json

from miningcat.application.mining import preferences
from miningcat.domain.dictionary.character_variants import forms_named
from miningcat.domain.dictionary.glossary import plain_text
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_queries import DictionaryQueries


def standard_forms(language: str, characters: list[str]) -> dict[str, str]:
    """{variant: its standard form}, such as 裏: 裡 in Taiwan.

    The dictionaries call many usual characters variants, so only those missing from the stroke order chosen count, when it has the other form."""
    standards = preferences.stroke_orders(language).sheets
    simplified = (
        preferences.stroke_order(language) == "china"
        and preferences.chinese_script_preference(language) != "traditional"
    )
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        dictionaries = queries.enabled_dictionaries(language)
        stroke_orders = queries.stroke_dictionaries(standards)
        drawn = queries.stroked_characters(stroke_orders, characters)
        unknown = [character for character in characters if character not in drawn]
        if not stroke_orders or not unknown:
            return {}
        definitions: dict[str, list[str]] = {character: [] for character in unknown}
        for character, entries in queries.characters(dictionaries, unknown).items():
            definitions[character] += [meaning for entry in entries for meaning in entry["meanings"]]
        for row in queries.terms(list(dictionaries), unknown):
            if row["expression"] in definitions:
                definitions[row["expression"]] += [plain_text(item) for item in json.loads(row["glossary"])]
        named = {character: forms_named(texts, simplified) for character, texts in definitions.items()}
        standard_characters = queries.stroked_characters(
            stroke_orders, sorted({form for forms in named.values() for form in forms})
        )
    return {
        character: form
        for character, forms in named.items()
        if (form := next((form for form in forms if form in standard_characters), None))
    }
