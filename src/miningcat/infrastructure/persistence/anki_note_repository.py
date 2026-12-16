import json
import sqlite3

# SQLite limits the number of parameters of a query.
_CHUNK = 500


class AnkiNoteRepository:
    """The Anki notes read by the sync (table `anki_notes`), within a database session: {noteId, mod, fields:
    {field name: value}, cards: [card id]}."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def get_many(self, note_ids: list[int]) -> dict[int, dict]:
        notes: dict[int, dict] = {}
        for start in range(0, len(note_ids), _CHUNK):
            chunk = note_ids[start : start + _CHUNK]
            for row in self._conn.execute(
                f"SELECT * FROM anki_notes WHERE note_id IN ({','.join('?' * len(chunk))})", chunk
            ):
                notes[row["note_id"]] = {
                    "noteId": row["note_id"],
                    "mod": row["mod"],
                    "fields": json.loads(row["fields"]),
                    "cards": json.loads(row["cards"]),
                }
        return notes

    def save_many(self, notes: list[dict]) -> None:
        self._conn.executemany(
            "INSERT OR REPLACE INTO anki_notes(note_id, mod, fields, cards) VALUES (?, ?, ?, ?)",
            [
                (note["noteId"], note["mod"], json.dumps(note["fields"], ensure_ascii=False), json.dumps(note["cards"]))
                for note in notes
            ],
        )

    def card_notes(self) -> dict[int, int]:
        """{card id: its note id} of the notes kept (a card never changes note)."""
        return {
            card: row["note_id"]
            for row in self._conn.execute("SELECT note_id, cards FROM anki_notes")
            for card in json.loads(row["cards"])
        }

    def keep_only(self, note_ids: set[int]) -> None:
        """Forgets the notes not in `note_ids` (deleted in Anki, or in decks not synced any more)."""
        stale = [row[0] for row in self._conn.execute("SELECT note_id FROM anki_notes") if row[0] not in note_ids]
        for start in range(0, len(stale), _CHUNK):
            chunk = stale[start : start + _CHUNK]
            self._conn.execute(f"DELETE FROM anki_notes WHERE note_id IN ({','.join('?' * len(chunk))})", chunk)
