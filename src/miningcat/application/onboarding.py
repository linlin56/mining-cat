"""The guided setup of a language, shown on the home page while it has no dictionary or no Anki deck: a dictionary
and a frequency list to import, Anki and AnkiConnect, the deck of the cards, then the components."""

from miningcat.application.anki import get_config
from miningcat.application.anki.deck import deck_name
from miningcat.application.mining import dictionaries, frequency
from miningcat.infrastructure.persistence.settings_store import settings

SETTING = "onboarding_done"  # These are the languages whose guided setup was finished or closed.


def _done() -> list[str]:
    done = settings.get(SETTING, []) or []
    return [language for language in done if isinstance(language, str)]


def status(language: str) -> dict:
    """What the language already has, and whether its guided setup should open."""
    own = [dictionary for dictionary in dictionaries.list_dictionaries() if dictionary["language"] == language]
    dictionary_count = sum(1 for dictionary in own if dictionary.get("term_count") or dictionary.get("kanji_count"))
    frequency_count = len(frequency.lists(language))
    setup = get_config()["notes"].get(language) or {}
    deck = setup.get("deck") or ""
    done = language in _done()
    return {
        "dictionaries": dictionary_count,
        "frequency_lists": frequency_count,
        "deck": deck,
        "model": setup.get("model") or "",
        "new_deck": deck_name(language),  # MiningCat creates this deck when asked.
        "done": done,
        "show": not done and not (dictionary_count and deck),
        # With a dictionary, a frequency list and a deck, nothing is left to set up and the home page hides its button.
        "complete": bool(dictionary_count and frequency_count and deck),
    }


def finish(language: str) -> None:
    """The guided setup won't open again for the language (finished, or closed by the user)."""
    done = _done()
    if language not in done:
        settings.set(SETTING, [*done, language])
