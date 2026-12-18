import sqlite3
import time

from miningcat.infrastructure.persistence.database import as_dict


class AchievementRepository:
    """The user's activity (table `activity`) and the tiers of achievements unlocked (table `achievements`), within a
    session."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def record(self, kind: str, language: str = "", detail: str = "", created: float | None = None) -> None:
        self._conn.execute(
            "INSERT INTO activity(kind, language, detail, created) VALUES (?, ?, ?, ?)",
            (kind, language, detail, time.time() if created is None else created),
        )

    def count(self, kind: str, detail: str | None = None) -> int:
        if detail is None:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM activity WHERE kind = ?", (kind,)).fetchone()
        else:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM activity WHERE kind = ? AND detail = ?", (kind, detail)
            ).fetchone()
        return row["n"]

    def details(self, kind: str) -> dict[str, int]:
        """{detail: how many times} of a kind."""
        rows = self._conn.execute(
            "SELECT detail, COUNT(*) AS n FROM activity WHERE kind = ? GROUP BY detail", (kind,)
        ).fetchall()
        return {row["detail"]: row["n"] for row in rows}

    def events(self, kind: str) -> list[dict]:
        rows = self._conn.execute("SELECT * FROM activity WHERE kind = ? ORDER BY created", (kind,))
        return [as_dict(row) for row in rows.fetchall()]

    def unlocked(self) -> dict[str, list[dict]]:
        """{key: [{tier, unlocked, seen}]}, each key's tiers in order."""
        result: dict[str, list[dict]] = {}
        for row in self._conn.execute("SELECT * FROM achievements ORDER BY key, tier").fetchall():
            result.setdefault(row["key"], []).append(
                {"tier": row["tier"], "unlocked": row["unlocked"], "seen": bool(row["seen"])}
            )
        return result

    def unlock(self, key: str, tier: int, seen: bool) -> None:
        self._conn.execute(
            "INSERT OR IGNORE INTO achievements(key, tier, unlocked, seen) VALUES (?, ?, ?, ?)",
            (key, tier, time.time(), int(seen)),
        )

    def unseen(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT key, tier, unlocked FROM achievements WHERE seen = 0 ORDER BY unlocked, key, tier"
        )
        return [as_dict(row) for row in rows.fetchall()]

    def mark_seen(self, key: str | None = None) -> None:
        """Marks one achievement's tiers seen, or all of them."""
        if key is None:
            self._conn.execute("UPDATE achievements SET seen = 1 WHERE seen = 0")
        else:
            self._conn.execute("UPDATE achievements SET seen = 1 WHERE key = ?", (key,))
