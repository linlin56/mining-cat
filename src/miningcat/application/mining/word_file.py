"""The user's words in a CSV file, to keep them or to bring them to MiningCat on another computer."""

import csv
import io
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from miningcat.application.mining import words
from miningcat.domain.languages import LANGUAGES, language_key
from miningcat.domain.text.readings import normalize_reading, reading_match
from miningcat.domain.words.status import SOURCES, STATUSES, WordError, outranks_anki
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.word_repository import WordRepository

COLUMNS = ("language", "expression", "reading", "status", "source", "added", "updated", "anki_note_id")
REQUIRED = ("language", "expression", "status")
# Excel needs the byte order mark to read the file as UTF-8.
_BYTE_ORDER_MARK = "\ufeff"


@dataclass(frozen=True)
class _FileWord:
    language: str
    expression: str
    reading: str
    status: str
    source: str
    added: float
    updated: float
    dated: bool  # Whether the file tells when the word was last changed.
    anki_note_id: int | None


def export_csv(language: str) -> str:
    """Every word of a language, one per line."""
    output = io.StringIO()
    writer = csv.DictWriter(output, COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for word in words.list_words(language, limit=None):
        writer.writerow({**word, "added": _date_text(word["added"]), "updated": _date_text(word["updated"])})
    return _BYTE_ORDER_MARK + output.getvalue()


def import_csv(text: str) -> dict[str, int]:
    """Merges the words of a file with the user's, and never removes one. Returns how many were added, updated, left
    as they were (kept) and unreadable (skipped)."""
    now = time.time()
    rows = [_file_word(row, now) for row in _rows(text)]
    left = [word for word in rows if word is not None]
    report = {"added": 0, "updated": 0, "kept": 0, "skipped": len(rows) - len(left)}
    with database.session() as conn:
        repository = WordRepository(conn)
        # Each saved word takes one word of the file, the closest: several words can be written the same (長).
        taken: set[int] = set()
        for matches in (_same_reading, _same_pronunciation, _reading_missing):
            unmatched = []
            for word in left:
                saved = _find(repository, word, matches, taken)
                if saved is None:
                    unmatched.append(word)
                else:
                    taken.add(saved["id"])
                    report[_merge(repository, word, saved)] += 1
            left = unmatched
        for word in left:
            # A word listed twice in the file was added by its first line.
            saved = _find(repository, word, _same_reading, taken)
            if saved is not None:
                report[_merge(repository, word, saved)] += 1
            else:
                _add(repository, word)
                report["added"] += 1
    return report


def _find(
    repository: WordRepository, word: _FileWord, matches: Callable[[_FileWord, dict], bool], taken: set[int]
) -> dict | None:
    """The saved word that matches, if no other word of the file took it. A word listed twice finds its own again."""
    for saved in repository.same_expression(word.language, word.expression):
        if matches(word, saved) and (saved["id"] not in taken or _same_reading(word, saved)):
            return saved
    return None


def _same_reading(word: _FileWord, saved: dict) -> bool:
    return word.reading == saved["reading"]


def _same_pronunciation(word: _FileWord, saved: dict) -> bool:
    """Whether the readings only differ by their writing, such as pinyin and zhuyin."""
    return _may_share_note(word, saved) and reading_match(word.reading, saved["reading"], word.language) == 2


def _reading_missing(word: _FileWord, saved: dict) -> bool:
    return _may_share_note(word, saved) and not (word.reading and saved["reading"])


def _may_share_note(word: _FileWord, saved: dict) -> bool:
    """Whether the words aren't those of two Anki notes, which a sync keeps apart."""
    return None in (word.anki_note_id, saved["anki_note_id"]) or word.anki_note_id == saved["anki_note_id"]


def _add(repository: WordRepository, word: _FileWord) -> None:
    repository.insert(
        word.language,
        word.expression,
        word.reading,
        word.status,
        word.source,
        word.anki_note_id,
        None,
        word.updated,
        created=word.added,
    )


def _merge(repository: WordRepository, word: _FileWord, saved: dict) -> str:
    if not _wins(word, saved):
        return "kept"
    # A word keeps the date of the file, so that the last mark still wins when the words go back to the first computer.
    repository.update(saved["id"], word.status, word.source, word.reading, None, None, word.updated)
    return "kept" if (saved["status"], saved["source"]) == (word.status, word.source) else "updated"


def _wins(word: _FileWord, saved: dict) -> bool:
    """Whether a word of the file replaces the saved one. Anki is the reference for the words nobody marked, so only a
    word marked by hand does: known or ignored over Anki's status (as in a sync), or marked last."""
    if word.source != "manual":
        return False
    if saved["source"] != "manual":
        return outranks_anki(word.status, word.source)
    return word.dated and word.updated > saved["updated"]


def _rows(text: str) -> list[dict]:
    text = text.removeprefix(_BYTE_ORDER_MARK)
    header = text.partition("\n")[0]
    # A spreadsheet may save the file again with semicolons or tabs.
    delimiter = max(",;\t", key=header.count)
    try:
        reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
        if not set(REQUIRED).issubset(reader.fieldnames or []):
            raise csv.Error("A required column is missing.")
        return list(reader)
    except csv.Error as exc:
        raise WordError("This file isn't a list of words exported from MiningCat.") from exc


def _file_word(row: dict, now: float) -> _FileWord | None:
    """The word of a line, or None when it can't be read."""
    cells = {column: (row.get(column) or "").strip() for column in COLUMNS}
    language = language_key(cells["language"])
    expression, reading, status, source = (cells[key] for key in ("expression", "reading", "status", "source"))
    if language not in LANGUAGES or status not in STATUSES or not _readable(expression):
        return None
    # An exported reading is normalized already, and a Taigi one would change if it were normalized twice.
    if source not in SOURCES:
        source, reading = "manual", normalize_reading(reading, language)
    added, updated = _timestamp(cells["added"], now), _timestamp(cells["updated"], now)
    return _FileWord(
        language,
        expression,
        reading,
        status,
        source,
        now if added is None else added,
        now if updated is None else updated,
        updated is not None,
        int(cells["anki_note_id"]) if cells["anki_note_id"].isdecimal() else None,
    )


def _readable(expression: str) -> bool:
    """Whether a word is there, and wasn't lost by a program that saved the file in an encoding without its characters."""
    return expression.strip("?") != "" and "\ufffd" not in expression


def _date_text(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, UTC).isoformat(timespec="seconds")


def _timestamp(value: str, now: float) -> float | None:
    """A date of the file, or None for a missing one or one that a spreadsheet rewrote."""
    try:
        date = datetime.fromisoformat(value)
    except ValueError:
        return None
    # A date to come, from a computer whose clock is wrong, would win over every later mark.
    return min((date if date.tzinfo else date.replace(tzinfo=UTC)).timestamp(), now)
