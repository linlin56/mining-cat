import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from miningcat.application.mining import preferences
from miningcat.domain.languages import CHINESE_LANGUAGES, LANGUAGES
from miningcat.domain.text.chinese_script import chinese_counterpart
from miningcat.domain.text.readings import normalize_reading, reading_key
from miningcat.domain.words import forms
from miningcat.domain.words.status import (
    DEFAULT_KNOWN_INTERVAL,
    STATUSES,
    WordError,
    outranks_anki,
    status_from_interval,
)
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.word_repository import WordRepository


def preferred_form(language: str, expression: str, preference: str | None = None) -> str:
    """The form under which a word is saved, given the script the user learns (`preference`, read from the
    settings when not given: pass it for many words)."""
    if language not in CHINESE_LANGUAGES:
        return expression
    return forms.preferred_form(language, expression, preference or preferences.chinese_script_preference(language))


def display_reading(language: str, expression: str, reading: str) -> str:
    """The reading as the user wants to see it: zhuyin or pinyin, Tâi-lô or POJ, as chosen."""
    return forms.display_reading(language, expression, reading, preferences.reading_system(language))


def status_of(language: str, expression: str, reading: str = "") -> dict:
    """Status of a word, and for Chinese the status of the same word in the other script."""
    reading = normalize_reading(reading, language)
    with database.session() as conn:
        repository = WordRepository(conn)
        word = repository.find(language, expression, reading)
        result = {"status": word["status"] if word else "new", "source": word["source"] if word else None}
        if language in CHINESE_LANGUAGES:
            other = chinese_counterpart(expression, language)
            if other is not None:
                script, other_expression = other
                linked = repository.find(language, other_expression, reading)
                if linked and linked["status"] in ("learning", "known"):
                    result["linked"] = {"script": script, "expression": other_expression, "status": linked["status"]}
    return result


def _word_key(language: str, expression: str, reading: str, normalized: bool = False) -> tuple[str, str]:
    """The expression and reading under which a word is saved (`normalized`: the reading is one already, e.g. a saved
    word's: a Taigi reading normalized twice isn't the same any more)."""
    if language not in LANGUAGES:
        raise WordError(f"Unknown language: {language}")
    expression = (expression or "").strip()
    if not expression:
        raise WordError("Missing word.")
    return expression, reading if normalized else normalize_reading(reading, language)


def set_status(
    language: str,
    expression: str,
    reading: str,
    status: str | None,
    source: str = "manual",
    anki_note_id: int | None = None,
    anki_interval: int | None = None,
    normalized: bool = False,
) -> dict:
    """Sets (or with status=None, clears) the status of a word. Returns the new status. `normalized`: the reading is
    a saved word's (see _word_key)."""
    expression, reading = _word_key(language, expression, reading, normalized)
    if status is not None and status not in STATUSES:
        raise WordError(f"Unknown status: {status}")
    now = time.time()
    with database.session() as conn:
        repository = WordRepository(conn)
        word = repository.find(language, expression, reading)
        if status is None:
            if word:
                repository.delete(word["id"])
            return {"status": "new"}
        if word:
            repository.update(word["id"], status, source, reading, anki_note_id, anki_interval, now)
        else:
            repository.insert(language, expression, reading, status, source, anki_note_id, anki_interval, now)
    return {"status": status}


def list_words(
    language: str | None = None,
    status: str | None = None,
    limit: int | None = 500,
    offset: int = 0,
    order: str = "updated",
) -> list[dict]:
    """Saved words, by their last change ("updated") or by the date they were added ("added", "added_asc"). `limit`: None for all of them."""
    with database.session() as conn:
        return WordRepository(conn).search(language, status, limit, offset, order)


def counts() -> dict:
    with database.session() as conn:
        return WordRepository(conn).counts()


def statuses_for(language: str, expressions: list[str]) -> dict[str, str]:
    """Status of many expressions at once (any reading), e.g. to colour a text."""
    with database.session() as conn:
        return WordRepository(conn).statuses_for(language, expressions)


@contextmanager
def _repository(repository: WordRepository | None) -> Iterator[WordRepository]:
    """The repository given, or one in a session of its own."""
    if repository is not None:
        yield repository
        return
    with database.session() as conn:
        yield WordRepository(conn)


def _unchanged(word: dict, status: str, reading: str, note_id: int | None, interval: int) -> bool:
    """Whether WordRepository.update() would leave a word as it is (its last change aside)."""
    return (
        word["status"] == status
        and word["source"] == "anki"
        and (note_id is None or word["anki_note_id"] == note_id)
        and word["anki_interval"] == interval
        and (word["reading"] != "" or not reading)
    )


def apply_anki_state(
    language: str,
    expression: str,
    reading: str,
    note_id: int | None,
    interval: int,
    known_interval: int = DEFAULT_KNOWN_INTERVAL,
    kept: set[int] | None = None,
    normalized: bool = False,
    repository: WordRepository | None = None,
) -> str:
    """Updates a word from its Anki cards. A word the user marked known or ignored stays as it is. A note edited in
    Anki takes its word along: the note's word not updated yet by this sync (`kept`: the ids of the rows it updated,
    this one added) gets the new word or reading, its own reading kept when it's the same pronunciation written another
    way (pinyin and zhuyin). `normalized`: the reading is normalized already (see _word_key). `repository`: the
    session to write in (a sync updates thousands of words in one), else one of its own. A word Anki doesn't change
    isn't written: its last change stays the one it had."""
    expression, reading = _word_key(language, expression, reading, normalized)
    status, now = status_from_interval(interval, known_interval), time.time()
    with _repository(repository) as repository:
        word = repository.find(language, expression, reading, anki_note_id=note_id)
        renamed = False
        if word is None and note_id is not None:
            word = next(
                (
                    candidate
                    for candidate in repository.note_words(language, note_id)
                    if candidate["id"] not in (kept or ())
                ),
                None,
            )
            if word and (
                word["expression"] != expression
                or reading_key(word["reading"], language) != reading_key(reading, language)
            ):
                repository.rename(word["id"], expression, reading)
                renamed = True  # Its last change is saved too, since the caches of the known words follow it.
        if word and outranks_anki(word["status"], word["source"]):
            status = word["status"]
        elif word and (renamed or not _unchanged(word, status, reading, note_id, interval)):
            repository.update(word["id"], status, "anki", reading, note_id, interval, now)
        word_id = (
            word["id"]
            if word
            else repository.insert(language, expression, reading, status, "anki", note_id, interval, now)
        )
    if kept is not None:
        kept.add(word_id)
    return status


def record_known(language: str, day: date) -> int:
    """Records the number of known words of the language on that (Anki) day, for the history of the vocabulary goal."""
    with database.session() as conn:
        return WordRepository(conn).record_known(language, day.isoformat())
