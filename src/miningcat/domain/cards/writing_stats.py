"""How well the words and their characters are written by hand, from the reviews of the writing cards."""

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import NamedTuple

from miningcat.domain.cards.reviews import REVIEW_TYPES, anki_day
from miningcat.domain.cards.writing import characters

NEW, STARTED, LEARNING, KNOWN, SOLID = range(5)
# A character is solid once its interval is that many times the one of a known word.
SOLID_TIMES = 4
SUCCESS_DAYS = 30
FAILED = 1  # This is the button Again.


class Review(NamedTuple):
    id: int  # The time in milliseconds.
    card: int
    button: int
    kind: int


class CardProgress(NamedTuple):
    level: int
    interval: int
    failures: int


def level(interval: int, known_interval: int) -> int:
    """The level of a reviewed card, from its interval in days."""
    if interval >= known_interval * SOLID_TIMES:
        return SOLID
    if interval >= known_interval:
        return KNOWN
    return LEARNING if interval * 3 >= known_interval else STARTED


def _day(review: Review) -> date:
    return anki_day(datetime.fromtimestamp(review.id / 1000))


def _recalls(reviews: list[Review]) -> list[Review]:
    """The reviews of a card that tell whether its word was remembered: the first one of each day, but the day the card was new."""
    first_of_day: dict[date, Review] = {}
    for review in reviews:
        if review.kind in REVIEW_TYPES:
            first_of_day.setdefault(_day(review), review)
    return list(first_of_day.values())[1:]


def _counts(levels: Iterable[int]) -> dict[str, int]:
    levels = list(levels)
    known = sum(reached >= KNOWN for reached in levels)
    new = sum(reached == NEW for reached in levels)
    return {"total": len(levels), "known": known, "learning": len(levels) - known - new, "new": new}


def _characters(words: dict[int, str], progress: dict[int, CardProgress]) -> list[dict]:
    """Each character with its best word's level, since writing one word by heart is writing its characters."""
    cards_of: dict[str, list[int]] = {}
    for card, word in words.items():
        for character in characters(word):
            cards_of.setdefault(character, []).append(card)
    found = [
        {
            "character": character,
            "level": max(progress[card].level for card in cards),
            "interval": max(progress[card].interval for card in cards),
            "failures": sum(progress[card].failures for card in cards),
            "words": [words[card] for card in sorted(cards, key=lambda card: -progress[card].failures)],
        }
        for character, cards in cards_of.items()
    ]
    # The characters of the most words are the most useful ones to write.
    return sorted(found, key=lambda entry: -len(entry["words"]))


def summary(
    words: dict[int, str],
    intervals: dict[int, int],
    set_aside: set[int],
    reviews: Iterable[Review],
    known_interval: int,
    today: date,
) -> dict:
    """The statistics of the writing cards: `words` is {card id: its word}, and `intervals` {card id: its days} without the new cards.

    A new card that is suspended (`set_aside`) is a word the user can write already."""
    by_card: dict[int, list[Review]] = {}
    for review in sorted(reviews):
        if review.card in words:
            by_card.setdefault(review.card, []).append(review)
    progress: dict[int, CardProgress] = {}
    recalls: list[Review] = []
    for card in words:
        card_recalls = _recalls(by_card.get(card, []))
        failures = sum(review.button == FAILED for review in card_recalls)
        if card in intervals:
            reached = level(intervals[card], known_interval)
        else:
            reached = KNOWN if card in set_aside else NEW
        progress[card] = CardProgress(reached, intervals.get(card, 0), failures)
        recalls += card_recalls
    recent = [review for review in recalls if _day(review) > today - timedelta(days=SUCCESS_DAYS)]
    entries = _characters(words, progress)
    return {
        "words": _counts(entry.level for entry in progress.values()),
        "characters": _counts(entry["level"] for entry in entries),
        "reviewed": sum(
            review.kind in REVIEW_TYPES and _day(review) == today for done in by_card.values() for review in done
        ),
        "success": sum(review.button != FAILED for review in recent) / len(recent) if recent else None,
        "grid": entries,
    }
