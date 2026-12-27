"""The writing cards: a known word gets a second card, in a deck of its own, that asks to write it by hand.

They are cards of the notes the user already has, made by filling the Writing field of MiningCat's note type."""

import base64
import hashlib
from collections.abc import Iterable
from pathlib import Path

from miningcat.application import i18n
from miningcat.application.anki.cards import _search_text
from miningcat.application.anki.config import anki, get_config, save_config
from miningcat.application.anki.deck import deck_name
from miningcat.application.anki.note_type import install_writing_cards, writing_cards_installed
from miningcat.application.anki.reviews import NOTES_PER_REQUEST, language_decks
from miningcat.application.mining import preferences
from miningcat.application.mining.character_variants import standard_forms
from miningcat.application.mining.frequency import Ranker
from miningcat.domain.cards import note_type, writing
from miningcat.domain.cards.errors import AnkiError
from miningcat.domain.cards.field_text import plain_field_text
from miningcat.domain.cards.reviews import in_deck
from miningcat.infrastructure.anki.ankiconnect import AnkiConnect
from miningcat.infrastructure.persistence.anki_note_repository import AnkiNoteRepository
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_queries import DictionaryQueries
from miningcat.infrastructure.persistence.settings_store import settings

LANGUAGES = ("zh",)
# A sync makes no more cards than that.
CARDS_PER_SYNC = 100
# The page asks for the cards that many notes at a time: Anki refreshes its window for each note, and freezes meanwhile.
NOTES_PER_BATCH = 25
MEDIA_PER_REQUEST = 200
# Each language maps to the version of the files its cards draw with (_media_version()).
_MEDIA_VERSIONS = "anki_writing_media"
# This changes with what the files hold, so that those in Anki are made again.
_MEDIA_FORMAT = "3"
# The app's own copy of Hanzi Writer is sent to Anki with the first cards.
_HANZI_WRITER = Path(__file__).parents[2] / "interfaces/web/static/vendor/hanzi-writer/hanzi-writer.min.js"


def _check_language(language: str) -> None:
    if language not in LANGUAGES:
        raise AnkiError("Writing cards are only made for Mandarin.")


def _default_deck(language: str) -> str:
    """A deck next to the one of the language's cards, or one of MiningCat's when that one would be read as theirs."""
    linked = language_decks(language)
    parent = linked[0].rpartition("::")[0] if linked else ""
    name = f"{parent}::Sentence Writing"
    if parent and not any(in_deck(name, deck) for deck in linked):
        return name
    return f"{deck_name(language)} - Sentence Writing"


def settings_of(language: str) -> dict:
    """{"deck", "follow"}: where the writing cards go, and whether each sync adds those of the words newly known."""
    saved = get_config()["writing"].get(language) or {}
    return {"deck": saved.get("deck") or _default_deck(language), "follow": bool(saved.get("follow"))}


def save_settings(language: str, deck: str, follow: bool) -> dict:
    """Saves where the writing cards go and whether each sync adds some. Nothing changes in Anki."""
    _check_language(language)
    deck = deck.strip() or _default_deck(language)
    # The deck saved stays allowed when the user links its parent afterwards.
    if deck != settings_of(language)["deck"]:
        linked = language_decks(language)
        if any(in_deck(deck, name) for name in linked):
            raise AnkiError("Choose another deck: this one is among the decks your words are read from.")
        if any(in_deck(name, deck) for name in linked):
            raise AnkiError("Choose another deck: this one contains the decks your words are read from.")
    save_config({"writing": {language: {"deck": deck, "follow": follow}}})
    return settings_of(language)


def install(language: str, deck: str, follow: bool) -> dict:
    """Adds the writing cards to MiningCat's note type (no card is made yet) and creates their deck."""
    saved = save_settings(language, deck, follow)
    client = anki()
    install_writing_cards(client)
    client.invoke("createDeck", deck=saved["deck"])
    return saved


def _words(client: AnkiConnect, note_ids: list[int]) -> dict[int, str]:
    """{note id: its word}, from the notes kept by the last sync, else from Anki."""
    with database.session() as conn:
        kept = AnkiNoteRepository(conn).get_many(note_ids)
    found = {note_id: note["fields"]["Word"] for note_id, note in kept.items() if "Word" in note["fields"]}
    missing = [note_id for note_id in note_ids if note_id not in found]
    for note in client.in_batches("notesInfo", "notes", missing, NOTES_PER_REQUEST):
        if note.get("noteId"):
            found[note["noteId"]] = note["fields"]["Word"]["value"]
    return {note_id: plain_field_text(word) for note_id, word in found.items()}


def _candidates(client: AnkiConnect, language: str, installed: bool) -> list[int]:
    """The notes of the known words that have no writing card yet, the most frequent words first. A word with several
    notes (meanings, examples) is written from one of them only."""
    decks = language_decks(language)
    if not decks:
        return []
    notes = f'"note:{note_type.NAME}"'
    within = " OR ".join(f'"deck:{_search_text(deck)}"' for deck in decks)
    known = f'"card:{note_type.TEMPLATE_NAME}" prop:ivl>={get_config()["known_interval"]} -is:suspended'
    empty = f' "{note_type.WRITING_FIELD}:"' if installed else ""
    calls = [("findNotes", {"query": f"({within}) {notes} {known}{empty}"})]
    if installed:
        calls.append(("findNotes", {"query": f'{notes} "{note_type.WRITING_FIELD}:_*"'}))
    waiting, *written = client.multi(calls)
    if not waiting:
        return []
    seen = set(_words(client, written[0]).values()) if written else set()
    words = _words(client, waiting)
    ranker = Ranker(language)
    chosen: dict[int, float] = {}
    for note_id in sorted(words):
        word = words[note_id]
        if word in seen or not writing.characters(word):
            continue
        seen.add(word)
        rank = ranker.rank(word)
        chosen[note_id] = float("inf") if rank is None else rank
    return sorted(chosen, key=chosen.get)


def plan(language: str) -> dict:
    """{"installed", "deck", "follow", "notes": the notes that would get a writing card, in their order}."""
    _check_language(language)
    client = anki()
    installed = writing_cards_installed(client)
    return {
        "installed": installed,
        **settings_of(language),
        "notes": _candidates(client, language, installed),
        "batch": NOTES_PER_BATCH,
    }


def _strokes(language: str, characters: list[str]) -> dict[str, tuple[str, dict]]:
    """{character: (the standard drawing it, its strokes)}, those without any left out: the stroke order chosen, else
    another one, which the card then names."""
    chosen = preferences.stroke_order(language)
    standards = sorted(preferences.STROKE_ORDERS[language], key=lambda standard: standard != chosen)
    found = {}
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        dictionaries = queries.enabled_dictionaries(language)
        if chosen not in _installed_standards(dictionaries):
            raise AnkiError("Install the stroke order of Mandarin first, in Settings › Dictionaries.")
        for character in characters:
            orders = ((standard, queries.stroke_order(dictionaries, character, standard)) for standard in standards)
            drawn = next(((standard, order["data"]) for standard, order in orders if order), None)
            if drawn:
                found[character] = drawn
    return found


def _installed_standards(dictionaries: dict[int, dict]) -> set[str]:
    return {dictionary["stroke_standard"] for dictionary in dictionaries.values()} - {""}


def _has_stroke_order(language: str) -> bool:
    """Whether the stroke order chosen is installed and enabled."""
    with database.session() as conn:
        dictionaries = DictionaryQueries(conn).enabled_dictionaries(language)
    return preferences.stroke_order(language) in _installed_standards(dictionaries)


def _media_version(language: str) -> str:
    """What the files in Anki were made from: they are all checked again when it changes."""
    with database.session() as conn:
        # The dictionaries give the strokes, and tell the variants.
        dictionaries = repr(DictionaryQueries(conn).signature(language))
    made_from = [
        _MEDIA_FORMAT,
        preferences.stroke_order(language),
        hashlib.sha256(dictionaries.encode("utf-8")).hexdigest(),
        i18n.current_language(),
        hashlib.sha256(_HANZI_WRITER.read_bytes()).hexdigest(),
    ]
    return " ".join(made_from)


def _written_characters(client: AnkiConnect) -> list[str]:
    """The characters of the words that have a writing card."""
    notes = client.invoke("findNotes", query=f'"note:{note_type.NAME}" "{note_type.WRITING_FIELD}:_*"')
    return [character for word in _words(client, notes).values() for character in writing.characters(word)]


def _labels(language: str, characters: list[str], strokes: dict[str, tuple[str, dict]]) -> str:
    """The texts of the cards in the language of the interface: the variants, and the strokes of another standard."""
    chosen = preferences.stroke_order(language)
    variants = {
        variant: i18n.translate("writing_card.variant", character=form)
        for variant, form in standard_forms(language, characters).items()
    }
    orders = {
        character: i18n.translate(f"writing_card.order_{standard}")
        for character, (standard, _) in strokes.items()
        if standard != chosen
    }
    return note_type.labels_script(variants, orders)


def _changed(client: AnkiConnect, files: dict[str, str], kept: set[str]) -> dict[str, str]:
    """The files that Anki doesn't have as they are: reading one is much faster for it than storing it."""
    known = [name for name in files if name in kept]
    earlier: dict[str, str] = {}
    for start in range(0, len(known), MEDIA_PER_REQUEST):
        names = known[start : start + MEDIA_PER_REQUEST]
        earlier.update(zip(names, client.multi([("retrieveMediaFile", {"filename": name}) for name in names])))
    return {name: content for name, content in files.items() if earlier.get(name) != content}


def _store_media(client: AnkiConnect, language: str, characters: list[str]) -> None:
    """Sends Anki the files the cards draw their characters with. Those it has already are left out, unless what they
    are made from changed (_media_version()): then the files of the earlier cards are brought up to date too."""
    kept = set(client.invoke("getMediaFilesNames", pattern=f"{note_type.MEDIA_PREFIX}*"))
    versions = settings.get(_MEDIA_VERSIONS, {}) or {}
    version = _media_version(language)
    outdated = versions.get(language) != version
    new = [character for character in characters if note_type.strokes_media(character) not in kept]
    strokes = _strokes(language, new)
    # Most characters need no text, so the file of the texts is only made again for those that may.
    chosen = preferences.stroke_order(language)
    relabel = outdated or any(strokes.get(character, ("",))[0] != chosen for character in new)
    if relabel:
        earlier = [character for name in sorted(kept) if (character := note_type.strokes_media_character(name))]
        characters = list(dict.fromkeys([*characters, *earlier, *_written_characters(client)]))
        strokes = _strokes(language, characters)
    # The texts go first: after an interruption, the characters still without strokes have them made again.
    contents = {note_type.LABELS_MEDIA: _labels(language, characters, strokes).encode("utf-8")} if relabel else {}
    contents |= {
        note_type.strokes_media(character): note_type.strokes_script(character, data).encode("utf-8")
        for character, (_, data) in strokes.items()
        if outdated or character in new
    }
    contents[note_type.HANZI_WRITER_MEDIA] = _HANZI_WRITER.read_bytes()
    files = {name: base64.b64encode(content).decode("ascii") for name, content in contents.items()}
    if not outdated:
        files = {name: data for name, data in files.items() if name not in kept or name == note_type.LABELS_MEDIA}
    calls = [
        ("storeMediaFile", {"filename": name, "data": data}) for name, data in _changed(client, files, kept).items()
    ]
    if outdated:
        # A character that no stroke order draws any more must not keep its earlier strokes.
        calls += [("deleteMediaFile", {"filename": name}) for name in sorted(kept - set(files))]
    for start in range(0, len(calls), MEDIA_PER_REQUEST):
        client.multi(calls[start : start + MEDIA_PER_REQUEST])
    if outdated:
        settings.set(_MEDIA_VERSIONS, {**versions, language: version})


def _gather_cards(client: AnkiConnect, language: str, note_ids: Iterable[int] = ()) -> None:
    """Moves the new writing cards of some notes to their deck, with those an interrupted request left in the decks of
    the words: Anki makes a card in the deck of its note's other card."""
    places = [f'"deck:{_search_text(deck)}"' for deck in language_decks(language)]
    if note_ids:
        places.append(f"nid:{','.join(map(str, note_ids))}")
    if not places:
        return
    deck = settings_of(language)["deck"]
    query = f'{note_type.WRITING_CARDS} is:new ({" OR ".join(places)}) -"deck:{_search_text(deck)}"'
    cards = client.invoke("findCards", query=query)
    if cards:
        client.invoke("changeDeck", cards=cards, deck=deck)


def _writing_fields(fields: dict[str, str], word: str, system: str) -> dict[str, str]:
    reading = writing.gap_reading(fields.get("Word with reading", ""), fields.get("Reading", ""), system)
    return {
        note_type.WRITING_FIELD: writing.gap_sentence(fields.get("Sentence", ""), word, reading),
        note_type.WRITING_HINT_FIELD: writing.hint(fields.get("Definition", ""), word),
    }


def add_cards(language: str, note_ids: list[int]) -> dict:
    """Makes the writing cards of some notes, in their order: {"added"}. The notes that have one are left as they are,
    and the misplaced cards go to their deck."""
    _check_language(language)
    client = anki()
    if not writing_cards_installed(client):
        raise AnkiError("Add the writing cards to MiningCat's note type first, in Settings › Anki.")
    return {"added": _add_cards(client, language, note_ids)}


def _add_cards(client: AnkiConnect, language: str, note_ids: list[int]) -> int:
    """add_cards(), once the note type is known to have the writing cards. Returns how many were made."""
    system = preferences.reading_system(language)
    updates: dict[int, dict[str, str]] = {}
    characters: list[str] = []
    for note in client.in_batches("notesInfo", "notes", note_ids, NOTES_PER_REQUEST):
        if not note.get("noteId") or note["modelName"] != note_type.NAME:
            continue
        fields = {name: field["value"] for name, field in note["fields"].items()}
        word = plain_field_text(fields["Word"])
        if fields.get(note_type.WRITING_FIELD) or not writing.characters(word):
            continue
        updates[note["noteId"]] = _writing_fields(fields, word, system)
        characters += writing.characters(word)
    if not updates:
        _gather_cards(client, language)
        return 0
    _store_media(client, language, list(dict.fromkeys(characters)))
    # Anki makes the card of a note once its field is filled, and new cards are studied in the order they were made.
    try:
        client.multi(
            [("updateNoteFields", {"note": {"id": note_id, "fields": updates[note_id]}}) for note_id in updates]
        )
    finally:
        # When Anki refuses a note, the cards of the others are made all the same.
        _gather_cards(client, language, updates)
    return len(updates)


def follow() -> dict[str, int]:
    """Makes the writing cards of the words that became known, for the languages asking for it: {language: added}. The
    cards made earlier follow the stroke order chosen, and the misplaced ones go to their deck, for every language."""
    client = anki()
    added = {}
    for language in get_config()["writing"]:
        follows = settings_of(language)["follow"]
        if not follows and note_type.NAME not in client.invoke("modelNames"):
            continue  # Another Anki profile may have no note type, which only matters to add cards.
        if not writing_cards_installed(client):
            continue
        sent = (settings.get(_MEDIA_VERSIONS, {}) or {}).get(language)
        # Without the stroke order chosen, the cards keep the files they have.
        if sent and sent != _media_version(language) and _has_stroke_order(language):
            _store_media(client, language, [])
        note_ids = _candidates(client, language, True)[:CARDS_PER_SYNC] if follows else []
        count = _add_cards(client, language, note_ids)
        if follows:
            added[language] = count
    return added
