STATUSES = ("learning", "known", "ignored")
SOURCES = ("manual", "card", "anki")
# A card counts as known from this interval in days, which is how Anki defines a mature card.
DEFAULT_KNOWN_INTERVAL = 21


class WordError(ValueError):
    pass


def outranks_anki(status: str, source: str) -> bool:
    """Whether the user's own mark wins over the status of the word's Anki cards."""
    return source == "manual" and status in ("known", "ignored")


def status_from_interval(interval: int, known_interval: int = DEFAULT_KNOWN_INTERVAL) -> str:
    """The status of a word from the interval of its Anki cards."""
    return "known" if interval >= known_interval else "learning"
