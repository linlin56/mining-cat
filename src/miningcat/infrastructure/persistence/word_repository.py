import sqlite3

from miningcat.infrastructure.persistence.database import as_dict

# SQLite limits the number of parameters of a query.
_CHUNK = 500

# Orders of search(): by the last change, or by the date added (see _word), newest or oldest first.
_ADDED = "COALESCE(anki_note_id / 1000.0, created)"
WORD_ORDERS = {"updated": "updated DESC", "added": f"{_ADDED} DESC", "added_asc": f"{_ADDED} ASC"}


def _word(row) -> dict:
    word = as_dict(row)
    # The added date is when the word was first studied.
    # An Anki note's id is its creation time in ms, older than the row of a word synced from Anki.
    # The other words were added in MiningCat.
    word["added"] = word["anki_note_id"] / 1000 if word.get("anki_note_id") else word["created"]
    return word


class WordRepository:
    """The user's words (table `words`), within a database session."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def find(self, language: str, expression: str, reading: str = "", anki_note_id: int | None = None) -> dict | None:
        """The saved word, `reading` being normalized already (normalize_reading): like the one stored, it isn't
        normalized again, a Taigi reading not being the same once normalized twice (hó--ah: hóah, then huáh)."""
        rows = self.same_expression(language, expression)
        exact = next((row for row in rows if row["reading"] == reading), None)
        if exact is not None:
            return exact
        # A word saved or looked up without a reading matches any reading.
        # An Anki note matches its own word first, and never another note's.
        loose = [row for row in rows if not row["reading"] or not reading]
        if anki_note_id is not None:
            loose = sorted(
                (row for row in loose if row["anki_note_id"] in (None, anki_note_id)),
                key=lambda candidate: candidate["anki_note_id"] != anki_note_id,
            )
        return loose[0] if loose else None

    def same_expression(self, language: str, expression: str) -> list[dict]:
        """The saved words written the same, one per reading."""
        rows = self._conn.execute("SELECT * FROM words WHERE language = ? AND expression = ?", (language, expression))
        return [_word(row) for row in rows]

    def insert(
        self,
        language: str,
        expression: str,
        reading: str,
        status: str,
        source: str,
        anki_note_id: int | None,
        anki_interval: int | None,
        now: float,
        created: float | None = None,
    ) -> int:
        """Returns the id of the new row. `created`: when the word was first saved, if it wasn't now."""
        return self._conn.execute(
            "INSERT INTO words(language, expression, reading, status, source, anki_note_id, anki_interval, created, updated)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                language,
                expression,
                reading,
                status,
                source,
                anki_note_id,
                anki_interval,
                now if created is None else created,
                now,
            ),
        ).lastrowid

    def update(
        self,
        word_id: int,
        status: str,
        source: str,
        reading: str,
        anki_note_id: int | None,
        anki_interval: int | None,
        now: float,
    ) -> None:
        """Sets the status of a word, and its reading when it had none."""
        self._conn.execute(
            "UPDATE words SET status = ?, source = ?, reading = CASE WHEN reading = '' THEN ? ELSE reading END,"
            " anki_note_id = COALESCE(?, anki_note_id), anki_interval = COALESCE(?, anki_interval), updated = ?"
            " WHERE id = ?",
            (status, source, reading, anki_note_id, anki_interval, now, word_id),
        )

    def rename(self, word_id: int, expression: str, reading: str) -> None:
        self._conn.execute("UPDATE words SET expression = ?, reading = ? WHERE id = ?", (expression, reading, word_id))

    def delete(self, word_id: int) -> None:
        self._conn.execute("DELETE FROM words WHERE id = ?", (word_id,))

    def note_words(self, language: str, anki_note_id: int) -> list[dict]:
        """The words of an Anki note (not the ones set by hand)."""
        return [
            as_dict(row)
            for row in self._conn.execute(
                "SELECT * FROM words WHERE language = ? AND anki_note_id = ? AND source != 'manual' ORDER BY id",
                (language, anki_note_id),
            )
        ]

    def search(
        self,
        language: str | None = None,
        status: str | None = None,
        limit: int | None = 500,
        offset: int = 0,
        order: str = "updated",
    ) -> list[dict]:
        query, params = "SELECT * FROM words WHERE 1 = 1", []
        if language:
            query += " AND language = ?"
            params.append(language)
        if status:
            query += " AND status = ?"
            params.append(status)
        query += f" ORDER BY {WORD_ORDERS.get(order, WORD_ORDERS['updated'])}, id DESC LIMIT ? OFFSET ?"
        params += [-1 if limit is None else limit, offset]  # SQLite reads a negative limit as no limit.
        return [_word(row) for row in self._conn.execute(query, params).fetchall()]

    def counts(self) -> dict[str, dict[str, int]]:
        """{language: {status: number of words}}."""
        rows = self._conn.execute(
            "SELECT language, status, COUNT(*) AS n FROM words GROUP BY language, status"
        ).fetchall()
        result: dict[str, dict] = {}
        for row in rows:
            result.setdefault(row["language"], {})[row["status"]] = row["n"]
        return result

    def statuses_for(self, language: str, expressions: list[str]) -> dict[str, str]:
        """Status of many expressions at once (any reading)."""
        result: dict[str, str] = {}
        unique = list(dict.fromkeys(expression for expression in expressions if expression))
        for start in range(0, len(unique), _CHUNK):
            chunk = unique[start : start + _CHUNK]
            marks = ",".join("?" * len(chunk))
            for row in self._conn.execute(
                f"SELECT expression, status FROM words WHERE language = ? AND expression IN ({marks})",
                [language, *chunk],
            ):
                # Learning wins over known when readings disagree, because the user is still working on the word.
                if result.get(row["expression"]) != "learning":
                    result[row["expression"]] = row["status"]
        return result

    def known_signature(self, language: str) -> tuple:
        """Changes whenever a known word of the language is added, removed or updated."""
        # The total of the dates tells of a word imported with an older date than the last change.
        return tuple(
            self._conn.execute(
                "SELECT COUNT(*), MAX(updated), TOTAL(updated) FROM words WHERE language = ? AND status = 'known'",
                (language,),
            ).fetchone()
        )

    def known_expressions(self, language: str) -> list[str]:
        return [
            row[0]
            for row in self._conn.execute(
                "SELECT DISTINCT expression FROM words WHERE language = ? AND status = 'known'", (language,)
            )
        ]

    def tracked_signature(self, language: str) -> tuple:
        """Changes whenever a word of the language is given a status, loses it or changes it."""
        return tuple(
            self._conn.execute(
                "SELECT COUNT(*), MAX(updated), TOTAL(updated) FROM words WHERE language = ?", (language,)
            ).fetchone()
        )

    def tracked_expressions(self, language: str) -> list[str]:
        """The words of a language that have a status (learning, known or ignored)."""
        return [
            row[0]
            for row in self._conn.execute("SELECT DISTINCT expression FROM words WHERE language = ?", (language,))
        ]

    def sent_card_words(self) -> list[sqlite3.Row]:
        """Words of the cards sent to Anki from MiningCat (they have the id of their note), but the ones set by hand."""
        # A sync gives these words the source "anki", so their cards tell where they come from.
        return self._conn.execute(
            "SELECT id, language, expression, reading, anki_note_id FROM words"
            " WHERE anki_note_id IS NOT NULL AND (source = 'card' OR (source != 'manual'"
            " AND anki_note_id IN (SELECT anki_note_id FROM cards WHERE status = 'sent')))"
        ).fetchall()

    def anki_linked_words(self) -> list[dict]:
        """The words whose status comes from an Anki note (not the ones set by hand)."""
        return [
            as_dict(row)
            for row in self._conn.execute(
                "SELECT id, language, expression, reading, status, anki_note_id FROM words"
                " WHERE source != 'manual' AND anki_note_id IS NOT NULL"
            )
        ]

    def known_words(self, language: str) -> list[dict]:
        """The known words of a language, with what tells when they became known (source, Anki note, dates)."""
        return [
            _word(row)
            for row in self._conn.execute(
                "SELECT id, source, anki_note_id, created, updated FROM words WHERE language = ? AND status = 'known'",
                (language,),
            )
        ]

    def learning_notes(self, language: str) -> list[int | None]:
        """The Anki note of each word in learning of a language (None for one without)."""
        return [
            row[0]
            for row in self._conn.execute(
                "SELECT anki_note_id FROM words WHERE language = ? AND status = 'learning'", (language,)
            )
        ]

    def record_known(self, language: str, day: str) -> int:
        """Records the number of known words of a language on a day (ISO date), replacing that day's. Returns it."""
        known = self._conn.execute(
            "SELECT COUNT(*) FROM words WHERE language = ? AND status = 'known'", (language,)
        ).fetchone()[0]
        self._conn.execute(
            "INSERT INTO known_history(language, day, known) VALUES (?, ?, ?)"
            " ON CONFLICT(language, day) DO UPDATE SET known = excluded.known",
            (language, day, known),
        )
        return known

    def known_history(self, language: str) -> dict[str, int]:
        """{ISO date: known words} of the days recorded."""
        return {
            row["day"]: row["known"]
            for row in self._conn.execute(
                "SELECT day, known FROM known_history WHERE language = ? ORDER BY day", (language,)
            )
        }
