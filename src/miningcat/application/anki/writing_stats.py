"""The statistics of the writing cards, for the home page: the words and the characters the user can write."""

import threading
from datetime import datetime

from miningcat.application.anki import writing
from miningcat.application.anki.config import anki, get_config
from miningcat.application.anki.reviews import CARDS_PER_REQUEST, HISTORY_TIMEOUT, NOTES_PER_REQUEST
from miningcat.application.mining.character_variants import standard_forms
from miningcat.domain.cards import note_type, writing_stats
from miningcat.domain.cards.errors import AnkiError
from miningcat.domain.cards.field_text import plain_field_text
from miningcat.domain.cards.reviews import anki_day
from miningcat.domain.cards.writing_stats import Review
from miningcat.infrastructure.anki.ankiconnect import AnkiConnect
from miningcat.infrastructure.persistence.anki_note_repository import AnkiNoteRepository
from miningcat.infrastructure.persistence.database import database

# These days are read again each time, since a phone may sync older reviews than the last ones read.
REREAD_MS = 30 * 86_400_000


class WritingReviews:
    """The review log of the decks holding writing cards, kept while MiningCat runs."""

    def __init__(self):
        self._lock = threading.Lock()
        # Two Anki profiles may have decks of the same name.
        self._decks: dict[tuple[str, str], dict[int, Review]] = {}

    def of(self, client: AnkiConnect, profile: str, decks: list[str]) -> list[Review]:
        """The reviews of the decks, with those read before in the decks the cards have left."""
        with self._lock:
            starts = {deck: max(0, max(self._decks.get((profile, deck), {}), default=0) - REREAD_MS) for deck in decks}
            calls = [("cardReviews", {"deck": deck, "startID": start}) for deck, start in starts.items()]
            for deck, rows in zip(decks, client.multi(calls, timeout=HISTORY_TIMEOUT)):
                earlier = self._decks.get((profile, deck), {})
                kept = {key: review for key, review in earlier.items() if key <= starts[deck]}
                # A review row is [review id (ms), card id, usn, button, interval, last interval, factor, duration, type].
                kept.update((row[0], Review(row[0], row[1], row[3], row[8])) for row in rows)
                self._decks[profile, deck] = kept
            read = [reviews for (owner, _), reviews in self._decks.items() if owner == profile]
            return list({key: review for reviews in read for key, review in reviews.items()}.values())


class CardWords:
    """The word of each writing card. The note of a card never changes, so it is kept while MiningCat runs."""

    def __init__(self):
        self._lock = threading.Lock()
        self._notes: dict[int, int] = {}

    def of(self, client: AnkiConnect, cards: set[int], note_ids: list[int]) -> dict[int, str]:
        with self._lock:
            with database.session() as conn:
                kept = AnkiNoteRepository(conn).get_many(note_ids)
            words = {note_id: note["fields"]["Word"] for note_id, note in kept.items() if "Word" in note["fields"]}
            located = {self._notes[card] for card in cards if card in self._notes}
            # The notes kept by the sync don't list their writing card, which Anki tells once.
            asked = [note_id for note_id in note_ids if note_id not in words or note_id not in located]
            for note in client.in_batches("notesInfo", "notes", asked, NOTES_PER_REQUEST):
                if note.get("noteId"):
                    words.setdefault(note["noteId"], note["fields"]["Word"]["value"])
                    self._notes.update(dict.fromkeys(cards.intersection(note["cards"]), note["noteId"]))
            found = {card: self._notes[card] for card in cards if card in self._notes}
        return {card: plain_field_text(words[note_id]) for card, note_id in found.items() if note_id in words}


writing_reviews = WritingReviews()
card_words = CardWords()


def _profile(client: AnkiConnect) -> str:
    try:
        return client.invoke("getActiveProfile")
    except AnkiError:
        return ""  # An old AnkiConnect doesn't tell it.


def _intervals(client: AnkiConnect, cards: list[int]) -> dict[int, int]:
    """{card: its interval in days} of cards already studied.

    getIntervals is fast, but it gives the last step of a card being learned again and refuses a card without any review: cardsInfo tells those."""
    chunks = [cards[start : start + CARDS_PER_REQUEST] for start in range(0, len(cards), CARDS_PER_REQUEST)]
    answers = client.multi([("getIntervals", {"cards": chunk}) for chunk in chunks], allow_errors=True)
    intervals: dict[int, int] = {}
    for chunk, answer in zip(chunks, answers):
        intervals.update(dict.fromkeys(chunk, 0) if isinstance(answer, AnkiError) else zip(chunk, answer))
    unsure = [card for card, interval in intervals.items() if interval <= 0]
    for info in client.in_batches("cardsInfo", "cards", unsure, CARDS_PER_REQUEST):
        if info.get("cardId"):
            intervals[info["cardId"]] = info.get("interval") or 0
    return {card: max(0, interval) for card, interval in intervals.items()}


def summary(language: str, now: datetime | None = None) -> dict:
    """{available: False} without any writing card or when Anki doesn't answer, else {available, due, new} with the
    statistics of domain/cards/writing_stats.py."""
    if language not in writing.LANGUAGES:
        return {"available": False}
    client = anki()
    deck = writing.settings_of(language)["deck"]
    try:
        cards, new, set_aside, note_ids, existing = client.multi(
            [
                ("findCards", {"query": note_type.WRITING_CARDS}),
                ("findCards", {"query": f"{note_type.WRITING_CARDS} is:new"}),
                ("findCards", {"query": f"{note_type.WRITING_CARDS} is:new is:suspended"}),
                ("findNotes", {"query": f'"note:{note_type.NAME}" "{note_type.WRITING_FIELD}:_*"'}),
                ("deckNames", {}),
            ]
        )
        if not cards:
            return {"available": False}
        words = card_words.of(client, set(cards), note_ids)
        studied = sorted(set(cards) - set(new))
        intervals = _intervals(client, studied)
        # The cards studied may be elsewhere than in the deck chosen, such as in a filtered deck or the deck chosen before.
        decks = list(client.invoke("getDecks", cards=studied)) if studied else []
        reviews = writing_reviews.of(client, _profile(client), decks)
        counts = client.invoke("getDeckStats", decks=[deck]).values() if deck in existing else []
    except AnkiError:
        return {"available": False}
    stats = writing_stats.summary(
        words, intervals, set(set_aside), reviews, get_config()["known_interval"], anki_day(now or datetime.now())
    )
    variants = standard_forms(language, [entry["character"] for entry in stats["grid"]])
    for entry in stats["grid"]:
        entry["variant_of"] = variants.get(entry["character"])
    return {
        "available": True,
        "due": sum(entry["review_count"] + entry["learn_count"] for entry in counts),
        "new": sum(entry["new_count"] for entry in counts),
        **stats,
    }
