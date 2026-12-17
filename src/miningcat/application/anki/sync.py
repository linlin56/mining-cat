import threading
import time
import uuid
from datetime import datetime

from miningcat.application.anki.cards import _search_text, send_pending
from miningcat.application.anki.config import anki, get_config
from miningcat.application.anki.reviews import CARDS_PER_REQUEST, card_notes
from miningcat.application.mining import words
from miningcat.domain.cards.errors import AnkiError, AnkiUnavailable
from miningcat.domain.cards.field_text import plain_field_text
from miningcat.domain.cards.reviews import anki_day
from miningcat.domain.text.readings import normalize_reading
from miningcat.infrastructure.anki.ankiconnect import AnkiConnect
from miningcat.infrastructure.persistence.anki_note_repository import AnkiNoteRepository
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.settings_store import settings
from miningcat.infrastructure.persistence.word_repository import WordRepository

# AnkiConnect requests are made on that many notes at a time (cards: CARDS_PER_REQUEST).
NOTES_PER_REQUEST = 500
# NotesModTime and getIntervals answer quickly since they render no field or card, so this many ids are sent at a time.
LIGHT_PER_REQUEST = 5000


# The words whose Anki note was deleted, their status removed by a sync: the home page asks which ones the user knows.
DELETED_SETTING = "anki_deleted_words"
# The Anki profile of the last sync: in another one, the notes aren't deleted, they just aren't there.
PROFILE_SETTING = "anki_profile"
# The home page syncs when it opens, unless a sync was made that recently (seconds).
AUTO_SYNC_EVERY = 30

# One sync at a time (the home page's, the settings'), and the deleted words changed by one thing at a time.
_lock = threading.Lock()


def _nid_queries(note_ids: list[int]):
    """Anki searches for the notes (or their cards) of some ids, NOTES_PER_REQUEST ids at a time."""
    for start in range(0, len(note_ids), NOTES_PER_REQUEST):
        yield "nid:" + ",".join(str(note_id) for note_id in note_ids[start : start + NOTES_PER_REQUEST])


class AnkiSync:
    """Sends the cards waiting for Anki (unless told not to), then updates word statuses from the intervals of the
    user's Anki cards: the cards of the decks chosen in the settings, and the cards sent from MiningCat. Anki is the
    reference: a word whose note was deleted loses its status, unless the user set it by hand, and a note counts once:
    its word before an edit in Anki (another word, another reading) is removed."""

    def __init__(self, client: AnkiConnect, config: dict):
        self.client = client
        self.config = config
        self.known_interval = config["known_interval"]
        # These are the notes this sync took the word of, as {(language, note id)}, and the rows of their words.
        self._notes: set[tuple[str, int]] = set()
        self._kept: set[int] = set()
        # The notes read from the synced decks are kept in anki_notes.
        self._read: set[int] = set()
        # The notes Anki gave this sync, from the synced decks and the cards sent, are known to exist.
        self._found: set[int] = set()
        # The cards with an interval of Anki's own are read once a sync, see _card_intervals().
        self._scheduled: set[int] | None = None
        # The open Anki profile is its name, or None with an AnkiConnect too old to tell.
        self._profile_read: list[str | None] = []

    def run(self, send_cards: bool = True) -> dict:
        self.client.invoke("version", timeout=3)  # This raises AnkiUnavailable when Anki is closed.
        report = {"cards": send_pending() if send_cards else None, "languages": {}}
        sources = {language: sources for language, sources in self.config["sync"].items() if sources}
        decks = list(
            dict.fromkeys(source["deck"] for language_sources in sources.values() for source in language_sources)
        )
        deck_notes, intervals = self._read_decks(decks) if decks else ({}, {})
        for language, language_sources in sources.items():
            report["languages"][language] = self._sync_decks(language, language_sources, deck_notes, intervals)
        with database.session() as conn:
            AnkiNoteRepository(conn).keep_only(self._read)
        self._sync_sent_cards()
        with database.session() as conn:
            linked = WordRepository(conn).anki_linked_words()
        edited, asked = self._forget_edited_notes(linked)
        report["deleted"] = asked + self._forget_deleted_notes([word for word in linked if word["id"] not in edited])
        today = anki_day(datetime.now())
        for language in words.counts():
            words.record_known(language, today)
        settings.set("anki_last_sync", time.time())
        return report

    def _read_decks(self, decks: list[str]) -> tuple[dict[str, list[dict]], dict[int, int]]:
        """({deck: its notes ({noteId, mod, fields: {name: value}, cards})}, {note id: longest interval of its cards
        not suspended}). A few requests whatever the number of decks: AnkiConnect answers each after a delay."""
        calls = [("findNotes", {"query": f'"deck:{_search_text(deck)}"'}) for deck in decks]
        calls += [("findCards", {"query": f'"deck:{_search_text(deck)}"'}) for deck in decks]
        calls += [("findCards", {"query": "is:suspended"}), ("findCards", {"query": "prop:ivl>0"})]
        results = self.client.multi([*calls, ("getActiveProfile", {})], allow_errors=True)
        profile = results.pop()
        for result in results:
            if isinstance(result, AnkiError):
                raise result
        self._profile_read = [None if isinstance(profile, AnkiError) else profile]
        deck_note_ids = dict(zip(decks, results[: len(decks)]))
        deck_cards = dict(zip(decks, results[len(decks) : 2 * len(decks)]))
        suspended, self._scheduled = set(results[-2]), set(results[-1])
        notes = self._notes_info(deck_note_ids, deck_cards)
        self._read.update(notes)
        self._found.update(notes)
        intervals = self._intervals(list(notes.values()), suspended)
        return {
            deck: [notes[note_id] for note_id in ids if note_id in notes] for deck, ids in deck_note_ids.items()
        }, intervals

    def _intervals(self, notes: list[dict], suspended: set[int]) -> dict[int, int]:
        """{note id: longest interval of its cards}, the `suspended` ones left out."""
        card_note = {card: note["noteId"] for note in notes for card in note.get("cards", [])}
        for card, note in card_note.items():
            card_notes.remember(card, note)
        card_note = {card: note for card, note in card_note.items() if card not in suspended}
        intervals: dict[int, int] = {}
        for card, interval in self._card_intervals(list(card_note)).items():
            note = card_note[card]
            intervals[note] = max(intervals.get(note, 0), interval)
        return intervals

    def _card_intervals(self, cards: list[int]) -> dict[int, int]:
        """{card id: its interval in days}. getIntervals reads the review log, much faster than cardsInfo (which renders
        each card): its last interval is the card's, but for a card relearning (a step in seconds, < 0, where the card
        keeps its interval) or with no review logged (rescheduled by an import): those few are read with cardsInfo, and
        so is a batch getIntervals refuses (a card with no review logged that isn't new). A card with no interval any
        more (reset to new without its review log telling) has none."""
        chunks = [cards[start : start + CARDS_PER_REQUEST] for start in range(0, len(cards), CARDS_PER_REQUEST)]
        results = self.client.multi([("getIntervals", {"cards": chunk}) for chunk in chunks], allow_errors=True)
        intervals: dict[int, int] = {}
        refused: list[int] = []
        for chunk, result in zip(chunks, results):
            if isinstance(result, AnkiError):
                refused += chunk
            else:
                intervals.update(zip(chunk, result))
        if self._scheduled is None:
            self._scheduled = set(self.client.invoke("findCards", query="prop:ivl>0"))
        for card, interval in intervals.items():
            if interval > 0 and card not in self._scheduled:
                intervals[card] = 0
        unsure = refused + [
            card for card, interval in intervals.items() if interval < 0 or (interval == 0 and card in self._scheduled)
        ]
        for info in self.client.in_batches("cardsInfo", "cards", unsure, CARDS_PER_REQUEST):
            if info.get("cardId"):
                intervals[info["cardId"]] = int(info.get("interval") or 0)
        return {card: max(0, int(interval)) for card, interval in intervals.items()}

    def _notes_info(self, deck_note_ids: dict[str, list[int]], deck_cards: dict[str, list[int]]) -> dict[int, dict]:
        """The notes of the decks ({note id: {noteId, mod, fields: {name: value}, cards}}): the ones Anki changed since
        they were last read, read again, the others from anki_notes. A card added or deleted doesn't change its note's
        mod time (a new card type, Tools › Empty Cards): the notes of a deck holding a card none of them has are read
        again, and so are the ones with a card out of the synced decks (deleted, or in another deck). All of them are
        read with an AnkiConnect too old to tell the mod times."""
        note_ids = list(dict.fromkeys(note_id for ids in deck_note_ids.values() for note_id in ids))
        try:
            mods = {
                modification["noteId"]: modification["mod"]
                for modification in self.client.in_batches("notesModTime", "notes", note_ids, LIGHT_PER_REQUEST)
            }
        except AnkiUnavailable:
            raise
        except AnkiError:
            mods = {}
        saved = {}
        if mods:
            with database.session() as conn:
                saved = AnkiNoteRepository(conn).get_many(note_ids)
        deck_card_ids = {card for cards in deck_cards.values() for card in cards}
        notes = {
            note_id: note
            for note_id, note in saved.items()
            if note["mod"] == mods.get(note_id) and deck_card_ids.issuperset(note["cards"])
        }
        unchanged = set(notes)
        notes.update(self._read_notes([note_id for note_id in note_ids if note_id not in notes], mods))
        again: dict[int, None] = {}
        for deck, ids in deck_note_ids.items():
            saved_ids = [note_id for note_id in ids if note_id in unchanged]
            known_cards = {card for note_id in ids if note_id in notes for card in notes[note_id]["cards"]}
            if saved_ids and not known_cards.issuperset(deck_cards[deck]):
                again.update(dict.fromkeys(saved_ids))
        notes.update(self._read_notes(list(again), mods))
        return notes

    def _read_notes(self, note_ids: list[int], mods: dict[int, int]) -> dict[int, dict]:
        """The notes read from Anki ({noteId, mod, fields: {name: value}, cards}), kept in anki_notes."""
        read = [
            {
                "noteId": note["noteId"],
                "mod": note.get("mod", mods.get(note["noteId"], 0)),
                "fields": {name: field.get("value", "") for name, field in note.get("fields", {}).items()},
                "cards": note.get("cards", []),
            }
            for note in self.client.in_batches("notesInfo", "notes", note_ids, NOTES_PER_REQUEST)
            if note.get("noteId")
        ]
        if read:
            with database.session() as conn:
                AnkiNoteRepository(conn).save_many(read)
        return {note["noteId"]: note for note in read}

    def _sync_decks(
        self, language: str, sources: list[dict], deck_notes: dict[str, list[dict]], intervals: dict[int, int]
    ) -> dict:
        """The words of the notes of some decks: {deck, field holding the word, field holding its reading}, the notes and
        intervals read by _read_decks(). A word with several notes takes the longest interval of them all (whatever
        their order); it is counted once."""
        updated = {"learning": 0, "known": 0, "kept": 0, "notes": 0}
        # Each word maps to its note with the longest interval, as {(expression, reading): (note id, interval)}.
        longest: dict[tuple[str, str], tuple[int, int]] = {}
        for source in sources:
            for note in deck_notes[source["deck"]]:
                fields = note["fields"]
                expression = plain_field_text(fields.get(source["field"], ""))
                if not expression:
                    if source["field"] in fields:  # The field was emptied in Anki, so the note has no word any more.
                        self._notes.add((language, note["noteId"]))
                    continue
                reading = plain_field_text(fields.get(source["reading_field"], "")) if source["reading_field"] else ""
                updated["notes"] += 1
                key, interval = (expression, normalize_reading(reading, language)), intervals.get(note["noteId"], 0)
                if key not in longest or interval > longest[key][1]:
                    longest[key] = (note["noteId"], interval)
        with database.session() as conn:
            repository = WordRepository(conn)
            for (expression, reading), (note_id, interval) in longest.items():
                # The reading is normalized.
                status = self._apply(language, expression, reading, note_id, interval, repository)
                updated[status if status in ("learning", "known") else "kept"] += 1
        return updated

    def _sync_sent_cards(self) -> None:
        """The words of the cards sent from MiningCat, whatever their deck."""
        with database.session() as conn:
            rows = WordRepository(conn).sent_card_words()
        if not rows:
            return
        intervals: dict[int, int] = {}
        for query in _nid_queries([row["anki_note_id"] for row in rows]):
            notes = self.client.invoke("notesInfo", notes=self.client.invoke("findNotes", query=query))
            self._found.update(note["noteId"] for note in notes if note.get("noteId"))
            intervals.update(self._intervals([note for note in notes if note.get("noteId")], suspended=set()))
        with database.session() as conn:
            repository = WordRepository(conn)
            for row in rows:
                if row["anki_note_id"] in intervals:
                    self._apply(
                        row["language"],
                        row["expression"],
                        row["reading"],
                        row["anki_note_id"],
                        intervals[row["anki_note_id"]],
                        repository,
                    )

    def _apply(
        self, language: str, expression: str, reading: str, note_id: int, interval: int, repository: WordRepository
    ) -> str:
        """`reading`: normalized (a word's key, or a saved word's)."""
        self._notes.add((language, note_id))
        return words.apply_anki_state(
            language,
            expression,
            reading,
            note_id,
            interval,
            self.known_interval,
            self._kept,
            normalized=True,
            repository=repository,
        )

    def _forget_edited_notes(self, linked: list[dict]) -> tuple[set[int], int]:
        """Removes the other words of the notes this sync took the word of (of `linked`, the words linked to a note):
        the ones a note doesn't say any more, e.g. a word saved twice before an edit in Anki was followed. The ones
        whose expression no word has any more (not only their reading changed) are kept for the home page's question,
        as for a deleted note. Returns the ids of the words removed, and the number of them kept for the question."""
        edited = [
            edited_word
            for edited_word in linked
            if (edited_word["language"], edited_word["anki_note_id"]) in self._notes
            and edited_word["id"] not in self._kept
        ]
        if not edited:
            return set(), 0
        with database.session() as conn:
            repository = WordRepository(conn)
            for word in edited:
                repository.delete(word["id"])
            left = {
                language: set(repository.tracked_expressions(language))
                for language in {edited_word["language"] for edited_word in edited}
            }
        gone = [edited_word for edited_word in edited if edited_word["expression"] not in left[edited_word["language"]]]
        _remember_deleted(gone)
        return {edited_word["id"] for edited_word in edited}, len(gone)

    def _profile(self) -> str | None:
        """The Anki profile open, or None with an AnkiConnect too old to tell."""
        if self._profile_read:
            return self._profile_read[0]
        try:
            return self.client.invoke("getActiveProfile")
        except AnkiError:
            return None

    def _forget_deleted_notes(self, linked: list[dict]) -> int:
        """Removes the status of the words (of `linked`, the words linked to a note) whose Anki note doesn't exist any
        more (not the ones set by hand), and keeps them for the home page's question. Nothing is removed when another
        Anki profile is open than at the last sync (or, when AnkiConnect can't tell the profile, when Anki has none of
        the notes)."""
        profile, last_profile = self._profile(), settings.get(PROFILE_SETTING)
        if profile is not None:
            settings.set(PROFILE_SETTING, profile)
        note_ids = {linked_word["anki_note_id"] for linked_word in linked}
        existing = note_ids & self._found  # Notes given by Anki this sync exist, so only the others are looked for.
        for found in self.client.multi(
            [("findNotes", {"query": query}) for query in _nid_queries(list(note_ids - existing))]
        ):
            existing.update(found)
        same_profile = profile is not None and last_profile in (None, profile) and (last_profile or existing)
        if not (same_profile or (profile is None and existing)):
            return 0
        deleted = [linked_word for linked_word in linked if linked_word["anki_note_id"] not in existing]
        if not deleted:
            return 0
        with database.session() as conn:
            repository = WordRepository(conn)
            for word in deleted:
                repository.delete(word["id"])
        _remember_deleted(deleted)
        return len(deleted)


def _remember_deleted(deleted: list[dict]) -> None:
    """Keeps the words that lost their status for the home page's question (DELETED_SETTING)."""
    if not deleted:
        return
    waiting = settings.get(DELETED_SETTING, []) or []
    known = {(word["language"], word["expression"], word["reading"]) for word in waiting}
    # A word's row id is used again once the row is deleted, so the word keeps its own id.
    settings.set(
        DELETED_SETTING,
        waiting
        + [
            {
                "id": uuid.uuid4().hex,
                "language": word["language"],
                "expression": word["expression"],
                "reading": word["reading"],
                "status": word["status"],
            }
            for word in deleted
            if (word["language"], word["expression"], word["reading"]) not in known
        ],
    )


def sync(send_cards: bool = True) -> dict:
    """Sends the cards waiting for Anki (unless `send_cards` is False), then updates word statuses from the user's
    Anki cards. Waits for a sync already running."""
    with _lock:
        return AnkiSync(anki(), get_config()).run(send_cards)


def auto_sync() -> dict:
    """The home page's sync: the word statuses only (the cards waiting for Anki stay waiting until the user sends
    them), and not when a sync is running or was just made: {"skipped": True}."""
    if time.time() - (settings.get("anki_last_sync") or 0) < AUTO_SYNC_EVERY or not _lock.acquire(blocking=False):
        return {"skipped": True}
    try:
        return AnkiSync(anki(), get_config()).run(send_cards=False)
    finally:
        _lock.release()


def deleted_words(language: str | None = None) -> list[dict]:
    """The words (of a language) whose Anki note was deleted since the user last answered: they lost their status."""
    waiting = settings.get(DELETED_SETTING, []) or []
    return [word for word in waiting if language is None or word["language"] == language]


def settle_deleted_words(language: str, shown_ids: list[str], known_ids: list[str]) -> None:
    """The user's answer for a language, on the words shown (`shown_ids`): the ones of `known_ids` are marked known
    (by hand), the others keep no status. Words deleted since the question was asked stay for the next one."""
    with _lock:
        answered = {deleted_word["id"] for deleted_word in deleted_words(language)} & set(shown_ids)
        known = set(known_ids) & answered
        for word in deleted_words(language):
            if word["id"] in known:
                words.set_status(word["language"], word["expression"], word["reading"], "known", normalized=True)
        settings.set(
            DELETED_SETTING,
            [
                deleted_word
                for deleted_word in deleted_words()
                if deleted_word["language"] != language or deleted_word["id"] not in answered
            ],
        )
