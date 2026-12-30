import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from operator import itemgetter

from miningcat.application.anki.cards import _search_text, send_pending
from miningcat.application.anki.config import anki, get_config
from miningcat.application.anki.reviews import CARDS_PER_REQUEST, NOTES_PER_REQUEST, card_notes
from miningcat.application.anki.writing import follow, refresh_cards
from miningcat.application.mining import words
from miningcat.domain.cards import note_type
from miningcat.domain.cards.errors import AnkiError, AnkiUnavailable
from miningcat.domain.cards.field_text import plain_field_text
from miningcat.domain.cards.reviews import anki_day
from miningcat.domain.text.readings import normalize_reading
from miningcat.infrastructure.anki.ankiconnect import AnkiConnect
from miningcat.infrastructure.persistence.anki_note_repository import AnkiNoteRepository
from miningcat.infrastructure.persistence.card_repository import CardRepository
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.settings_store import settings
from miningcat.infrastructure.persistence.word_repository import WordRepository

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


@dataclass
class _SyncState:
    """The mutable state of one sync, shared by the steps that run it."""

    # The notes this sync took the word of, as {(language, note id)}.
    notes: set[tuple[str, int]] = field(default_factory=set)
    # The ids of the word rows this sync updated (a note counts once).
    kept: set[int] = field(default_factory=set)
    # The notes read from the synced decks, kept in anki_notes.
    read: set[int] = field(default_factory=set)
    # The notes Anki gave this sync, from the synced decks and the cards sent.
    found: set[int] = field(default_factory=set)
    # The words the synced decks tell of their notes, as {(language, note id): words}: a card's word may be an older one.
    told: dict[tuple[str, int], set[str]] = field(default_factory=dict)
    # The interval of the notes of the cards sent from MiningCat.
    sent_intervals: dict[int, int] = field(default_factory=dict)
    # The same notes, as {(language, expression, reading): [(note id, interval)]}.
    sent_notes: dict[tuple[str, str, str], list[tuple[int, int]]] = field(default_factory=dict)
    # The cards with an interval of Anki's own, read once a sync (None until read).
    scheduled: set[int] | None = None
    # The writing cards: they never tell whether a word is known, and their deck isn't one of the synced decks.
    writing: set[int] = field(default_factory=set)
    # The open Anki profile, or None with an AnkiConnect too old to tell. Empty until read.
    profile_read: list[str | None] = field(default_factory=list)


class AnkiSync:
    """Sends the cards waiting for Anki (unless told not to), then updates word statuses from the intervals of the
    user's Anki cards: the cards of the decks chosen in the settings, and the cards sent from MiningCat. Anki is the
    reference: a word whose note was deleted loses its status, unless the user set it by hand, and a note counts once:
    its word before an edit in Anki (another word, another reading) is removed."""

    def __init__(self, client: AnkiConnect, config: dict):
        self.client = client
        self.config = config
        self.known_interval = config["known_interval"]
        self._state = _SyncState()

    def run(self, send_cards: bool = True) -> dict:
        # This raises AnkiUnavailable when Anki is closed.
        # Anki may hold writing cards that these settings know nothing of, made on another computer for instance.
        self._state.writing = set(self.client.invoke("findCards", query=note_type.WRITING_CARDS))
        report = {"cards": send_pending() if send_cards else None, "languages": {}}
        sources = {language: sources for language, sources in self.config["sync"].items() if sources}
        decks = list(
            dict.fromkeys(source["deck"] for language_sources in sources.values() for source in language_sources)
        )
        deck_notes, intervals = self._read_decks(decks) if decks else ({}, {})
        self._read_sent_cards(intervals)
        for language, language_sources in sources.items():
            report["languages"][language] = self._sync_decks(language, language_sources, deck_notes, intervals)
        with database.session() as conn:
            AnkiNoteRepository(conn).keep_only(self._state.read)
        self._sync_sent_cards()
        with database.session() as conn:
            linked = WordRepository(conn).anki_linked_words()
        edited, asked = self._forget_edited_notes(linked)
        report["deleted"] = asked + self._forget_deleted_notes([word for word in linked if word["id"] not in edited])
        today = anki_day(datetime.now())
        with database.session() as conn:
            repository = WordRepository(conn)
            for language in repository.counts():
                repository.record_known(language, today.isoformat())
        settings.set("anki_last_sync", time.time())
        return report

    # Section: reading from Anki.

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
        self._state.profile_read = [None if isinstance(profile, AnkiError) else profile]
        deck_note_ids = dict(zip(decks, results[: len(decks)]))
        deck_cards = {
            deck: [card for card in cards if card not in self._state.writing]
            for deck, cards in zip(decks, results[len(decks) : 2 * len(decks)])
        }
        suspended, self._state.scheduled = set(results[-2]), set(results[-1])
        notes = self._notes_info(deck_note_ids, deck_cards)
        self._state.read.update(notes)
        self._state.found.update(notes)
        intervals = self._intervals(list(notes.values()), suspended)
        return {
            deck: [notes[note_id] for note_id in ids if note_id in notes] for deck, ids in deck_note_ids.items()
        }, intervals

    def _notes_info(self, deck_note_ids: dict[str, list[int]], deck_cards: dict[str, list[int]]) -> dict[int, dict]:
        """The notes of the decks ({note id: {noteId, mod, fields: {name: value}, cards}}): the ones Anki changed since
        they were last read, read again, the others from anki_notes. A card added or deleted doesn't change its note's
        mod time (a new card type, Tools › Empty Cards): the notes of a deck holding a card none of them has are read
        again, and so are the ones with a card out of the synced decks (deleted, or in another deck). All of them are
        read with an AnkiConnect too old to tell the mod times."""
        note_ids = list(dict.fromkeys(note_id for ids in deck_note_ids.values() for note_id in ids))
        mods = self._note_mod_times(note_ids)
        saved = self._saved_notes(note_ids) if mods else {}
        notes = self._unchanged_notes(saved, mods, deck_cards)
        unchanged = set(notes)
        notes.update(self._read_notes([note_id for note_id in note_ids if note_id not in notes], mods))
        again = self._notes_with_new_cards(notes, unchanged, deck_note_ids, deck_cards)
        notes.update(self._read_notes(again, mods))
        return notes

    def _note_mod_times(self, note_ids: list[int]) -> dict[int, int]:
        """{note id: its mod time}, or {} with an AnkiConnect too old to tell them."""
        try:
            return {
                modification["noteId"]: modification["mod"]
                for modification in self.client.in_batches("notesModTime", "notes", note_ids, LIGHT_PER_REQUEST)
            }
        except AnkiUnavailable:
            raise
        except AnkiError:
            return {}

    def _saved_notes(self, note_ids: list[int]) -> dict[int, dict]:
        """The notes kept in anki_notes from a previous sync."""
        with database.session() as conn:
            return AnkiNoteRepository(conn).get_many(note_ids)

    def _unchanged_notes(
        self, saved: dict[int, dict], mods: dict[int, int], deck_cards: dict[str, list[int]]
    ) -> dict[int, dict]:
        """The saved notes Anki didn't change (same mod time, and their cards still in the synced decks)."""
        deck_card_ids = {card for cards in deck_cards.values() for card in cards}
        return {
            note_id: note
            for note_id, note in saved.items()
            if note["mod"] == mods.get(note_id) and deck_card_ids.issuperset(note["cards"])
        }

    def _notes_with_new_cards(
        self,
        notes: dict[int, dict],
        unchanged: set[int],
        deck_note_ids: dict[str, list[int]],
        deck_cards: dict[str, list[int]],
    ) -> list[int]:
        """The ids of the unchanged notes of a deck holding a card none of its notes has: a card was added or deleted
        without editing the note, so the saved note is stale."""
        again: dict[int, None] = {}
        for deck, ids in deck_note_ids.items():
            saved_ids = [note_id for note_id in ids if note_id in unchanged]
            known_cards = {card for note_id in ids if note_id in notes for card in notes[note_id]["cards"]}
            if saved_ids and not known_cards.issuperset(deck_cards[deck]):
                again.update(dict.fromkeys(saved_ids))
        return list(again)

    def _ask_notes(self, note_ids: list[int]) -> list[dict]:
        """Anki's notesInfo of the notes that exist (it answers an empty note for a deleted one), without their writing
        cards."""
        return [
            {**note, "cards": [card for card in note.get("cards", []) if card not in self._state.writing]}
            for note in self.client.in_batches("notesInfo", "notes", note_ids, NOTES_PER_REQUEST)
            if note.get("noteId")
        ]

    def _read_notes(self, note_ids: list[int], mods: dict[int, int]) -> dict[int, dict]:
        """The notes read from Anki ({noteId, mod, fields: {name: value}, cards}), kept in anki_notes."""
        read = [
            {
                "noteId": note["noteId"],
                "mod": note.get("mod", mods.get(note["noteId"], 0)),
                "fields": {name: field.get("value", "") for name, field in note.get("fields", {}).items()},
                "cards": note["cards"],
            }
            for note in self._ask_notes(note_ids)
        ]
        if read:
            with database.session() as conn:
                AnkiNoteRepository(conn).save_many(read)
        return {note["noteId"]: note for note in read}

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
        if self._state.scheduled is None:
            self._state.scheduled = set(self.client.invoke("findCards", query="prop:ivl>0"))
        for card, interval in intervals.items():
            if interval > 0 and card not in self._state.scheduled:
                intervals[card] = 0
        unsure = refused + [
            card
            for card, interval in intervals.items()
            if interval < 0 or (interval == 0 and card in self._state.scheduled)
        ]
        for info in self.client.in_batches("cardsInfo", "cards", unsure, CARDS_PER_REQUEST):
            if info.get("cardId"):
                intervals[info["cardId"]] = int(info.get("interval") or 0)
        return {card: max(0, int(interval)) for card, interval in intervals.items()}

    def _read_sent_cards(self, deck_intervals: dict[int, int]) -> None:
        """Reads the intervals of the cards sent from MiningCat, whatever their deck (`deck_intervals`: the ones the
        synced decks gave already)."""
        with database.session() as conn:
            cards = CardRepository(conn).sent_notes()
            linked = [row["anki_note_id"] for row in WordRepository(conn).sent_card_words()]
        note_ids = list(dict.fromkeys([*linked, *(card["anki_note_id"] for card in cards)]))
        intervals = {note_id: deck_intervals[note_id] for note_id in note_ids if note_id in deck_intervals}
        unread = [note_id for note_id in note_ids if note_id not in intervals]
        notes = self._ask_notes(unread)
        if notes:
            self._state.found.update(note["noteId"] for note in notes)
            intervals.update(self._intervals(notes, suspended=set()))
        self._state.sent_intervals = intervals
        for card in cards:
            note_id = card["anki_note_id"]
            if note_id in intervals:
                key = (card["language"], card["expression"], normalize_reading(card["reading"], card["language"]))
                self._state.sent_notes.setdefault(key, []).append((note_id, intervals[note_id]))

    # Section: updating word statuses.

    def _sync_decks(
        self, language: str, sources: list[dict], deck_notes: dict[str, list[dict]], intervals: dict[int, int]
    ) -> dict:
        """The words of the notes of some decks: {deck, field holding the word, field holding its reading}, the notes and
        intervals read by _read_decks(). A word with several notes takes the longest interval of them all (whatever
        their order); it is counted once."""
        updated = {"learning": 0, "known": 0, "kept": 0, "notes": 0}
        longest = self._longest_intervals(language, sources, deck_notes, intervals, updated)
        with database.session() as conn:
            repository = WordRepository(conn)
            for (expression, reading), (note_id, interval) in longest.items():
                # The reading is normalized.
                status = self._apply(language, expression, reading, note_id, interval, repository)
                updated[status if status in ("learning", "known") else "kept"] += 1
        return updated

    def _longest_intervals(
        self,
        language: str,
        sources: list[dict],
        deck_notes: dict[str, list[dict]],
        intervals: dict[int, int],
        updated: dict,
    ) -> dict[tuple[str, str], tuple[int, int]]:
        """{(expression, normalized reading): (note id, longest interval)} of the words of the sources' notes."""
        longest: dict[tuple[str, str], tuple[int, int]] = {}
        for source in sources:
            for note in deck_notes[source["deck"]]:
                fields = note["fields"]
                expression = plain_field_text(fields.get(source["field"], ""))
                if not expression:
                    if source["field"] in fields:  # The field was emptied in Anki, so the note has no word any more.
                        self._state.notes.add((language, note["noteId"]))
                    continue
                reading = plain_field_text(fields.get(source["reading_field"], "")) if source["reading_field"] else ""
                updated["notes"] += 1
                self._state.told.setdefault((language, note["noteId"]), set()).add(expression)
                key = (expression, normalize_reading(reading, language))
                interval = intervals.get(note["noteId"], 0)
                if key not in longest or interval > longest[key][1]:
                    longest[key] = (note["noteId"], interval)
        for key, deck_note in longest.items():
            longest[key] = max([deck_note, *self._other_sent_notes(language, *key)], key=itemgetter(1))
        return longest

    def _other_sent_notes(self, language: str, expression: str, reading: str) -> list[tuple[int, int]]:
        """(note id, interval) of the cards sent for a word whose note no synced deck tells the word of."""
        return [
            (note_id, interval)
            for note_id, interval in self._state.sent_notes.get((language, expression, reading), [])
            if (language, note_id) not in self._state.told
        ]

    def _sync_sent_cards(self) -> None:
        """The words of the cards sent from MiningCat that no synced deck updated: a word with several cards takes the
        longest interval of them all."""
        with database.session() as conn:
            repository = WordRepository(conn)
            # A note that gave its word to another row was edited in Anki, so this row is an old word of it.
            rows = [
                row
                for row in repository.sent_card_words()
                if row["id"] not in self._state.kept and (row["language"], row["anki_note_id"]) not in self._state.notes
            ]
            for row in rows:
                word = (row["language"], row["expression"], row["reading"])
                note_id = row["anki_note_id"]
                notes = self._other_sent_notes(*word)
                # The note may hold another word since an edit in Anki, and then its interval is not this word's.
                told = self._state.told.get((row["language"], note_id), {row["expression"]})
                if note_id in self._state.sent_intervals and row["expression"] in told:
                    notes.insert(0, (note_id, self._state.sent_intervals[note_id]))
                if notes:
                    self._apply(*word, *max(notes, key=itemgetter(1)), repository)

    def _apply(
        self, language: str, expression: str, reading: str, note_id: int, interval: int, repository: WordRepository
    ) -> str:
        """`reading`: normalized (a word's key, or a saved word's)."""
        self._state.notes.add((language, note_id))
        return words.apply_anki_state(
            language,
            expression,
            reading,
            note_id,
            interval,
            self.known_interval,
            self._state.kept,
            normalized=True,
            repository=repository,
        )

    # Section: forgetting the words of deleted or edited notes.

    def _forget_edited_notes(self, linked: list[dict]) -> tuple[set[int], int]:
        """Removes the other words of the notes this sync took the word of (of `linked`, the words linked to a note):
        the ones a note doesn't say any more, e.g. a word saved twice before an edit in Anki was followed. The ones
        whose expression no word has any more (not only their reading changed) are kept for the home page's question,
        as for a deleted note. Returns the ids of the words removed, and the number of them kept for the question."""
        edited = [
            word
            for word in linked
            if (word["language"], word["anki_note_id"]) in self._state.notes and word["id"] not in self._state.kept
        ]
        if not edited:
            return set(), 0
        with database.session() as conn:
            repository = WordRepository(conn)
            for word in edited:
                repository.delete(word["id"])
            left = {
                language: set(repository.tracked_expressions(language))
                for language in {word["language"] for word in edited}
            }
        gone = [word for word in edited if word["expression"] not in left[word["language"]]]
        _remember_deleted(gone)
        return {word["id"] for word in edited}, len(gone)

    def _profile(self) -> str | None:
        """The Anki profile open, or None with an AnkiConnect too old to tell."""
        if self._state.profile_read:
            return self._state.profile_read[0]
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
        existing = self._existing_notes(linked)
        same_profile = profile is not None and last_profile in (None, profile) and (last_profile or existing)
        if not (same_profile or (profile is None and existing)):
            return 0
        deleted = [word for word in linked if word["anki_note_id"] not in existing]
        if not deleted:
            return 0
        with database.session() as conn:
            repository = WordRepository(conn)
            for word in deleted:
                repository.delete(word["id"])
        _remember_deleted(deleted)
        return len(deleted)

    def _existing_notes(self, linked: list[dict]) -> set[int]:
        """The ids of the linked words' notes that still exist in Anki: the ones this sync saw, plus the others found
        by asking Anki."""
        note_ids = {word["anki_note_id"] for word in linked}
        existing = (
            note_ids & self._state.found
        )  # Notes given by Anki this sync exist, so only the others are looked for.
        for found in self.client.multi(
            [("findNotes", {"query": query}) for query in _nid_queries(list(note_ids - existing))]
        ):
            existing.update(found)
        return existing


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
    Anki cards, and makes the writing cards of the words newly known. Waits for a sync already running."""
    with _lock:
        report = AnkiSync(anki(), get_config()).run(send_cards)
        # The sync itself is done, so a problem with the writing cards is told next to its report.
        try:
            return {**report, **follow()}
        except AnkiError as exc:
            return {**report, "writing": {}, "writing_error": str(exc)}


def auto_sync() -> dict:
    """The home page's sync: the word statuses and the writing cards whose note changed (the cards waiting for Anki stay
    waiting until the user sends them), and not when a sync is running or was just made: {"skipped": True}."""
    if time.time() - (settings.get("anki_last_sync") or 0) < AUTO_SYNC_EVERY or not _lock.acquire(blocking=False):
        return {"skipped": True}
    try:
        report = AnkiSync(anki(), get_config()).run(send_cards=False)
        try:
            refresh_cards()
        except AnkiError as exc:
            return {**report, "writing_error": str(exc)}
        return report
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
