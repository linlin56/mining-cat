"""The writing cards: a known word gets a second card, in a deck of its own, that asks to write it by hand.

They are cards of the notes the user already has, made by filling the Writing field of MiningCat's note type."""

import base64
import hashlib
import unicodedata
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

from miningcat.application import i18n
from miningcat.application.anki.cards import _search_text
from miningcat.application.anki.config import anki, get_config, save_config
from miningcat.application.anki.deck import deck_name
from miningcat.application.anki.note_fields import korean_forms, language_tag
from miningcat.application.anki.note_type import install_note_type, install_writing_cards, writing_cards_installed
from miningcat.application.anki.reviews import NOTES_PER_REQUEST, language_decks
from miningcat.application.mining import preferences
from miningcat.application.mining.character_variants import standard_forms
from miningcat.application.mining.frequency import Ranker
from miningcat.application.mining.hanja import basic_hanja
from miningcat.domain.cards import note_type, writing
from miningcat.domain.cards.errors import AnkiError, AnkiUnavailable
from miningcat.domain.cards.field_text import plain_field_text
from miningcat.domain.cards.reviews import in_deck
from miningcat.domain.dictionary import stroke_orders
from miningcat.domain.languages import LANGUAGES as LANGUAGE_NAMES
from miningcat.infrastructure.anki.ankiconnect import AnkiConnect
from miningcat.infrastructure.persistence.anki_note_repository import AnkiNoteRepository
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_queries import DictionaryQueries
from miningcat.infrastructure.persistence.settings_store import settings

# These are the languages written with Chinese characters, whose stroke orders MiningCat knows.
LANGUAGES = stroke_orders.LANGUAGES
# A sync makes no more cards than that, and brings no more earlier ones up to date.
CARDS_PER_SYNC = 100
# The page asks for the cards that many notes at a time: Anki refreshes its window for each note, and freezes meanwhile.
NOTES_PER_BATCH = 25
MEDIA_PER_REQUEST = 200
# Each language and Anki profile (_media_key()) maps to the version of the files its cards draw with (_media_version()).
_MEDIA_VERSIONS = "anki_writing_media"
# This changes with what the files hold, so that those in Anki are made again.
_MEDIA_FORMAT = "4"
# The app's own copy of Hanzi Writer is sent to Anki with the first cards.
_HANZI_WRITER = Path(__file__).parents[2] / "interfaces/web/static/vendor/hanzi-writer/hanzi-writer.min.js"


class WrittenWord(NamedTuple):
    """The word of a note as its sentence reads it, and as it is written by hand: 소개하다 and 紹介하다 in Korean, the
    same in the other languages."""

    word: str
    written: str


def _check_language(language: str) -> None:
    if language not in LANGUAGES:
        raise AnkiError("Writing cards are only made for the languages written with Chinese characters.")


def _missing_stroke_order(language: str) -> str | None:
    if _has_stroke_order(language):
        return None
    return f"Install a stroke order for {LANGUAGE_NAMES[language]} first, in Settings › Dictionaries."


def _blocked(language: str) -> str | None:
    """What the user must do before any card is made, None when nothing is missing."""
    if problem := _missing_stroke_order(language):
        return problem
    if settings_of(language)["basic_hanja"] and basic_hanja([]) is None:
        return "Install Unihan (Korean) first, in Settings › Dictionaries: it lists the basic hanja."
    return None


def _default_deck(language: str) -> str:
    """A deck next to the one of the language's cards, or one of MiningCat's when that one would be read as theirs."""
    linked = language_decks(language)
    parent = linked[0].rpartition("::")[0] if linked else ""
    # The decks of two languages often have the same parent. Mandarin was the first one to have writing cards, and keeps its deck.
    name = f"{parent}::" + ("" if language == "zh" else f"{LANGUAGE_NAMES[language]} ") + "Sentence Writing"
    if parent and not any(in_deck(name, deck) for deck in linked):
        return name
    return f"{deck_name(language)} - Sentence Writing"


def settings_of(language: str) -> dict:
    """{"deck", "follow", "basic_hanja"}: where the writing cards go, whether each sync adds those of the words newly
    known, and whether the Korean words with a hanja out of the 1,800 basic ones are left out."""
    saved = get_config()["writing"].get(language) or {}
    return {
        "deck": saved.get("deck") or _default_deck(language),
        "follow": bool(saved.get("follow")),
        "basic_hanja": language == "ko" and bool(saved.get("basic_hanja")),
    }


def save_settings(language: str, deck: str, follow: bool, basic_only: bool = False) -> dict:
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
    save_config({"writing": {language: {"deck": deck, "follow": follow, "basic_hanja": basic_only}}})
    return settings_of(language)


def install(language: str, deck: str, follow: bool, basic_only: bool = False) -> dict:
    """Adds the writing cards to MiningCat's note type (no card is made yet) and creates their deck."""
    _check_language(language)
    # Changing the note type forces a full sync, so what would stop the cards afterwards is checked before.
    if problem := _missing_stroke_order(language):
        raise AnkiError(problem)
    saved = save_settings(language, deck, follow, basic_only)
    client = anki()
    install_writing_cards(client)
    if language == "ko":
        _keep_hanja_of_new_cards(language)
    client.invoke("createDeck", deck=saved["deck"])
    _refresh_all_media(client)
    return saved


def update_note_type(language: str) -> dict:
    """install_note_type(), with the files that the writing cards made earlier need."""
    setup = install_note_type(language)
    client = anki()
    if writing_cards_installed(client):
        _refresh_all_media(client)
    return setup


def _keep_hanja_of_new_cards(language: str) -> None:
    """Fills the Hanja field of the next cards: the popup knows which of two words written the same was looked up."""
    setup = get_config()["notes"].get(language)
    if setup and setup.get("model") == note_type.NAME and not setup["fields"].get(note_type.HANJA_FIELD):
        template = note_type.field_templates(language)[note_type.HANJA_FIELD]
        save_config({"notes": {language: {**setup, "fields": {**setup["fields"], note_type.HANJA_FIELD: template}}}})


def written_words(language: str, notes: dict[int, dict[str, str]]) -> dict[int, WrittenWord]:
    """{note id: its word}, from the fields of the notes. A Korean word without known hanja has nothing to write."""
    if language != "ko":
        words = {note_id: plain_field_text(fields["Word"]) for note_id, fields in notes.items()}
        return {note_id: WrittenWord(word, word) for note_id, word in words.items()}
    forms = korean_forms(
        [
            (fields["Word"], fields.get("Reading", ""), fields.get(note_type.HANJA_FIELD, ""))
            for fields in notes.values()
        ]
    )
    return {note_id: WrittenWord(*form) for note_id, form in zip(notes, forms)}


def _fields(client: AnkiConnect, note_ids: list[int]) -> dict[int, dict[str, str]]:
    """{note id: {field name: its value}}, from the notes kept by the last sync, else from Anki."""
    with database.session() as conn:
        kept = AnkiNoteRepository(conn).get_many(note_ids)
    found = {note_id: note["fields"] for note_id, note in kept.items() if "Word" in note["fields"]}
    missing = [note_id for note_id in note_ids if note_id not in found]
    for note in client.in_batches("notesInfo", "notes", missing, NOTES_PER_REQUEST):
        if note.get("noteId"):
            found[note["noteId"]] = field_values(note)
    return found


def _words(client: AnkiConnect, language: str, note_ids: list[int]) -> dict[int, WrittenWord]:
    """{note id: its word}, from the notes kept by the last sync, else from Anki."""
    return written_words(language, _fields(client, note_ids))


def _characters(words: dict[int, WrittenWord]) -> list[str]:
    """The characters to write of all the words."""
    return [character for word in words.values() for character in writing.characters(word.written)]


def field_values(note: dict) -> dict[str, str]:
    """{field name: its value} of a note as notesInfo gives it."""
    return {name: field["value"] for name, field in note["fields"].items()}


def written_notes_search(language: str) -> str:
    """The Anki search of a language's notes that have a writing card."""
    return f'"note:{note_type.NAME}" "{note_type.WRITING_FIELD}:_*" {note_type.language_search(language)}'


def _candidates(client: AnkiConnect, language: str) -> list[int]:
    """The notes of the known words that have no writing card yet, the most frequent words first. A word with several
    notes (meanings, examples) is written from one of them only."""
    decks = language_decks(language)
    if not decks:
        return []
    within = " OR ".join(f'"deck:{_search_text(deck)}"' for deck in decks)
    known = f'"card:{note_type.TEMPLATE_NAME}" prop:ivl>={get_config()["known_interval"]} -is:suspended'
    # In the decks of the language, a note without a language is one of its own.
    own = f'({note_type.language_search(language)} OR "Language:")'
    found, written = client.multi(
        [
            ("findNotes", {"query": f'({within}) "note:{note_type.NAME}" {own} {known}'}),
            ("findNotes", {"query": written_notes_search(language)}),
        ]
    )
    waiting = sorted(set(found) - set(written))
    if not waiting:
        return []
    seen = {word.written for word in _words(client, language, written).values()}
    ranker = Ranker(language)
    chosen: dict[int, float] = {}
    for note_id, (word, text) in _writable(language, _words(client, language, waiting)).items():
        if text in seen:
            continue
        seen.add(text)
        rank = ranker.rank(word)
        chosen[note_id] = float("inf") if rank is None else rank
    return sorted(chosen, key=chosen.get)


def _writable(language: str, words: dict[int, WrittenWord]) -> dict[int, WrittenWord]:
    """The words with characters to write. A word with a hanja out of the basic ones is left out whole, when the user
    only wants those."""
    writable = {note_id: words[note_id] for note_id in sorted(words) if writing.characters(words[note_id].written)}
    if not settings_of(language)["basic_hanja"]:
        return writable
    basic = basic_hanja(_characters(writable)) or set()
    return {note_id: word for note_id, word in writable.items() if basic.issuperset(writing.characters(word.written))}


def plan(language: str) -> dict:
    """{"installed", "notes": the notes that would get a writing card, in their order,
    "blocked": what the user must do before any card is made, None when nothing is missing}."""
    _check_language(language)
    client = anki()
    installed, blocked = writing_cards_installed(client), _blocked(language)
    return {
        "installed": installed,
        "notes": [] if blocked else _candidates(client, language),
        "batch": NOTES_PER_BATCH,
        "blocked": blocked,
    }


def _drawn_by(language: str, characters: list[str]) -> dict[str, str]:
    """{character: the standard of the strokes it gets}, as _strokes() without reading them."""
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        orders = queries.stroke_dictionaries(preferences.stroke_orders(language).all)
        return queries.stroked_characters(orders, characters)


def _strokes(language: str, characters: list[str]) -> dict[str, dict]:
    """{character: its strokes}, those without any left out: the stroke orders of the language,
    else another one, which the card then names."""
    if problem := _missing_stroke_order(language):
        raise AnkiError(problem)
    found = {}
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        orders = queries.stroke_dictionaries(preferences.stroke_orders(language).all)
        for character in characters:
            if order := queries.stroke_order(orders, character):
                found[character] = order["data"]
    return found


def _has_stroke_order(language: str) -> bool:
    """Whether a stroke order that has the usual characters is installed and enabled."""
    with database.session() as conn:
        return bool(DictionaryQueries(conn).stroke_dictionaries(preferences.stroke_orders(language).required))


def active_profile(client: AnkiConnect) -> str:
    """The Anki profile open, or "" with an AnkiConnect too old to tell."""
    try:
        return client.invoke("getActiveProfile")
    except AnkiUnavailable:
        raise
    except AnkiError:
        return ""


def _media_key(client: AnkiConnect, language: str) -> str:
    """Each Anki profile has media of its own, so its files may be older than another profile's."""
    return f"{language}:{active_profile(client)}"


def _media_version(language: str) -> str:
    """What the files in Anki were made from: they are all checked again when it changes."""
    standards = preferences.stroke_orders(language).all
    with database.session() as conn:
        # The dictionaries give the strokes, and tell the variants.
        dictionaries = repr(DictionaryQueries(conn).drawing_signature(language, standards))
    made_from = [
        _MEDIA_FORMAT,
        *standards,
        # The standard form a variant names depends on the script learnt (standard_forms()).
        preferences.chinese_script_preference(language),
        hashlib.sha256(dictionaries.encode("utf-8")).hexdigest(),
        i18n.current_language(),
        hashlib.sha256(_HANZI_WRITER.read_bytes()).hexdigest(),
    ]
    return " ".join(made_from)


def _written_characters(client: AnkiConnect, language: str) -> list[str]:
    """The characters of the words of a language that have a writing card."""
    words = _words(client, language, client.invoke("findNotes", query=written_notes_search(language)))
    return _characters(words)


def _labels(language: str, characters: list[str], drawn_by: dict[str, str]) -> str:
    """The texts of the cards in the language of the interface: the variants, and the strokes of another standard."""
    own = preferences.stroke_orders(language).own
    variants = {
        variant: i18n.translate("writing_card.variant", character=form)
        for variant, form in standard_forms(language, characters).items()
    }
    orders = {
        character: i18n.translate(f"writing_card.order_{standard}")
        for character, standard in drawn_by.items()
        if standard not in own
    }
    return note_type.labels_script(language, variants, orders)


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
    names = client.invoke("getMediaFilesNames", pattern=f"{note_type.MEDIA_PREFIX}*")
    # The files of the other languages stay as they are.
    prefix = note_type.media_prefix(language)
    kept = {name for name in names if name.startswith(prefix) or name == note_type.HANZI_WRITER_MEDIA}
    versions = settings.get(_MEDIA_VERSIONS, {}) or {}
    key, version = _media_key(client, language), _media_version(language)
    outdated = versions.get(key) != version
    new = [character for character in characters if note_type.strokes_media(language, character) not in kept]
    drawn_by = _drawn_by(language, new)
    # Most characters need no text, so the file of the texts is only made again for those that may.
    own = preferences.stroke_orders(language).own
    relabel = outdated or any(drawn_by.get(character) not in own for character in new)
    if relabel:
        earlier = [character for name in sorted(kept) if (character := note_type.strokes_media_character(name))]
        characters = list(dict.fromkeys([*characters, *earlier, *_written_characters(client, language)]))
        drawn_by = _drawn_by(language, characters)
    strokes = _strokes(language, characters if outdated else new)
    # The texts go first: after an interruption, the characters still without strokes have them made again.
    labels = note_type.labels_media(language)
    contents = {labels: _labels(language, characters, drawn_by).encode("utf-8")} if relabel else {}
    contents |= {
        note_type.strokes_media(language, character): note_type.strokes_script(language, character, data).encode(
            "utf-8"
        )
        for character, data in strokes.items()
    }
    contents[note_type.HANZI_WRITER_MEDIA] = _HANZI_WRITER.read_bytes()
    files = {name: base64.b64encode(content).decode("ascii") for name, content in contents.items()}
    if not outdated:
        files = {name: data for name, data in files.items() if name not in kept or name == labels}
    calls = [
        ("storeMediaFile", {"filename": name, "data": data}) for name, data in _changed(client, files, kept).items()
    ]
    if outdated:
        # A character that no stroke order draws any more must not keep its earlier strokes.
        # The templates are up to date here, so nothing asks for the files of the first writing cards any more.
        stale = (kept - set(files)) | {name for name in names if note_type.is_old_media(name)}
        calls += [("deleteMediaFile", {"filename": name}) for name in sorted(stale)]
    for start in range(0, len(calls), MEDIA_PER_REQUEST):
        client.multi(calls[start : start + MEDIA_PER_REQUEST])
    if outdated:
        settings.set(_MEDIA_VERSIONS, {**versions, key: version})


def _refresh_media(client: AnkiConnect, language: str) -> None:
    """Brings the files of the earlier cards up to date, when what they are made from changed."""
    sent = (settings.get(_MEDIA_VERSIONS, {}) or {}).get(_media_key(client, language))
    if sent != _media_version(language):
        _store_media(client, language, [])


def _refresh_all_media(client: AnkiConnect) -> None:
    """_refresh_media() for every language with writing cards: they share their card type, and once it is brought up to
    date, it asks for files that its earlier cards don't have yet."""
    written = client.multi([("findNotes", {"query": written_notes_search(language)}) for language in LANGUAGES])
    for language, notes in zip(LANGUAGES, written):
        # Without a stroke order, the cards keep the files they have.
        if notes and _has_stroke_order(language):
            _refresh_media(client, language)


def writing_cards_search(language: str) -> str:
    """The Anki search of the writing cards of a language."""
    return f"{note_type.WRITING_CARDS} {note_type.language_search(language)}"


def _gather_cards(client: AnkiConnect, language: str, note_ids: Iterable[int] = ()) -> None:
    """Moves the new writing cards of some notes to their deck, with those an interrupted request left in the decks of
    the words: Anki makes a card in the deck of its note's other card."""
    places = [f'"deck:{_search_text(deck)}"' for deck in language_decks(language)]
    if note_ids:
        places.append(f"nid:{','.join(map(str, note_ids))}")
    if not places:
        return
    deck = settings_of(language)["deck"]
    query = f'{writing_cards_search(language)} is:new ({" OR ".join(places)}) -"deck:{_search_text(deck)}"'
    cards = client.invoke("findCards", query=query)
    if cards:
        client.invoke("changeDeck", cards=cards, deck=deck)


def _writing_fields(language: str, fields: dict[str, str], word: WrittenWord, system: str) -> dict[str, str]:
    """The fields to fill in a note for its writing card."""
    filled = writing.card_fields(language, fields, word.word, word.written, system)
    # The card finds its strokes by the language of its note, which older notes lack.
    if not fields.get("Language"):
        filled["Language"] = language_tag(language)
    return filled


def _fill_notes(client: AnkiConnect, filled: dict[int, dict[str, str]]) -> list[str]:
    """Fills some fields of notes ({note id: {field name: its value}}), and returns why Anki refused some."""
    updates = [("updateNoteFields", {"note": {"id": note_id, "fields": fields}}) for note_id, fields in filled.items()]
    return [str(answer) for answer in client.multi(updates, allow_errors=True) if isinstance(answer, AnkiError)]


def _same_text(text: str, saved: str) -> bool:
    """Whether Anki has a text already: it may have saved it in another Unicode form."""
    return unicodedata.normalize("NFC", text) == unicodedata.normalize("NFC", saved)


def _refresh_cards(client: AnkiConnect, language: str, current_template: bool) -> list[str]:
    """Makes again the fronts of the earlier cards whose note changed since, such as its sentence, and returns why Anki
    refused some. The cards keep their progress. `current_template`: writing_cards_installed()."""
    notes = _fields(client, client.invoke("findNotes", query=written_notes_search(language)))
    words = written_words(language, notes)
    system = preferences.reading_system(language)
    filled: dict[int, dict[str, str]] = {}
    for note_id, word in words.items():
        fields = writing.card_fields(language, notes[note_id], word.word, word.written, system)
        if not all(_same_text(text, notes[note_id].get(name, "")) for name, text in fields.items()):
            filled[note_id] = fields
    if not filled:
        return []
    if len(filled) > CARDS_PER_SYNC:
        # After a change of reading system, thousands of cards wait: the notes edited last must not wait behind them.
        with database.session() as conn:
            kept = AnkiNoteRepository(conn).get_many(list(filled))
        latest = sorted(filled, key=lambda note_id: kept[note_id]["mod"] if note_id in kept else 0, reverse=True)
        filled = {note_id: filled[note_id] for note_id in latest[:CARDS_PER_SYNC]}
    # The word itself may have changed. Without a stroke order, the cards keep the files they have.
    # An earlier card type asks for files with other names, which sending the current ones would delete.
    if current_template and _has_stroke_order(language):
        _store_media(
            client, language, list(dict.fromkeys(_characters({note_id: words[note_id] for note_id in filled})))
        )
    return _fill_notes(client, filled)


def add_cards(language: str, note_ids: list[int]) -> dict:
    """Makes the writing cards of some notes, in their order: {"added", "refused", "error": why Anki refused the first
    one}. The notes that have one are left as they are, and the misplaced cards go to their deck."""
    _check_language(language)
    client = anki()
    if not writing_cards_installed(client):
        raise AnkiError("Add the writing cards to MiningCat's note type first, in Settings › Anki.")
    added, errors = _add_cards(client, language, note_ids)
    return {"added": added, "refused": len(errors), "error": errors[0] if errors else None}


def _add_cards(client: AnkiConnect, language: str, note_ids: list[int]) -> tuple[int, list[str]]:
    """add_cards(), once the note type is known to have the writing cards. Returns how many were made, and why Anki
    refused the others."""
    system = preferences.reading_system(language)
    notes = {
        note["noteId"]: field_values(note)
        for note in client.in_batches("notesInfo", "notes", note_ids, NOTES_PER_REQUEST)
        if note.get("noteId") and note["modelName"] == note_type.NAME
    }
    waiting = {note_id: fields for note_id, fields in notes.items() if not fields.get(note_type.WRITING_FIELD)}
    words = {
        note_id: word for note_id, word in written_words(language, waiting).items() if writing.characters(word.written)
    }
    if not words:
        _gather_cards(client, language)
        return 0, []
    _store_media(client, language, list(dict.fromkeys(_characters(words))))
    # Anki makes the card of a note once its field is filled, and new cards are studied in the order they were made.
    filled = {note_id: _writing_fields(language, waiting[note_id], word, system) for note_id, word in words.items()}
    try:
        errors = _fill_notes(client, filled)
    finally:
        # The cards made before Anki stopped answering go to their deck all the same.
        _gather_cards(client, language, words)
    return len(filled) - len(errors), errors


def _for_each_language(languages: list[str], action: Callable[[str], list[str]]) -> list[str]:
    """Runs an action that returns its problems, and returns them all. A problem with a language, such as a stroke order
    removed, doesn't stop the others."""
    problems: list[str] = []
    for language in languages:
        try:
            problems += action(language)
        except AnkiUnavailable:
            raise
        except AnkiError as exc:
            problems.append(str(exc))
    return problems


def refresh_cards() -> None:
    """Makes again the fronts of the cards whose note changed, for every language. Raises AnkiError with the first
    problem met, once every language had its turn."""
    client = anki()
    languages = list(get_config()["writing"])
    if not languages:
        return
    current = writing_cards_installed(client)
    if problems := _for_each_language(languages, lambda language: _refresh_cards(client, language, current)):
        raise AnkiError(problems[0])


def follow() -> dict:
    """Makes the writing cards of the words that became known, for the languages asking for it: {"writing": {language:
    added}, "writing_error": the first problem met}. The cards made earlier follow their note and the stroke order
    chosen, and the misplaced ones go to their deck, for every language."""
    client = anki()
    added: dict[str, int] = {}
    problems: list[str] = []
    languages = list(get_config()["writing"])
    current = False
    try:
        # The languages share one note type, which another Anki profile may lack: this only matters to add cards.
        current = bool(languages) and writing_cards_installed(client)
    except AnkiUnavailable:
        raise
    except AnkiError as exc:
        if any(settings_of(language)["follow"] for language in languages):
            problems.append(str(exc))
        languages = []

    def follow_language(language: str) -> list[str]:
        if not current:
            return _refresh_cards(client, language, current)
        count, errors = _follow_language(client, language)
        if count is not None:
            added[language] = count
        return errors

    problems += _for_each_language(languages, follow_language)
    return {"writing": added, "writing_error": problems[0] if problems else None}


def _follow_language(client: AnkiConnect, language: str) -> tuple[int | None, list[str]]:
    """follow() for a language: how many cards were made, None when the sync makes none, and why Anki refused some."""
    follows = settings_of(language)["follow"]
    # Without a stroke order, the cards keep the files they have.
    if _has_stroke_order(language):
        _refresh_media(client, language)
    refused = _refresh_cards(client, language, current_template=True)
    note_ids = _candidates(client, language)[:CARDS_PER_SYNC] if follows else []
    count, errors = _add_cards(client, language, note_ids)
    return (count if follows else None), refused + errors
