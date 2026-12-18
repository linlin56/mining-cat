"""What the user does that the achievements (application/achievements.py) count and MiningCat keeps nowhere else: a
card made (counted even once deleted), a word looked up, a line of a game, a conversion, a voice used... Recorded only
while the achievements are on, from every process (the converter's steps and the game capture run in their own)."""

import json
import sqlite3
from datetime import date

from miningcat.application import user_preferences
from miningcat.domain.achievements import counts
from miningcat.domain.achievements.catalog import ORIGINS
from miningcat.infrastructure.persistence.achievement_repository import AchievementRepository
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.settings_store import settings

# The reviews of each language, as Anki's last summary told them (Anki may be closed when the counts are measured).
REVIEWS = "achievement_reviews"


def enabled() -> bool:
    return user_preferences.get_preferences()["achievements"] == "on"


def record(kind: str, language: str = "", detail: str = "", once: bool = False) -> None:
    """Records something the user did, while the achievements are on. `once`: only the first time for this detail.
    It never fails: an achievement isn't worth an error in what the user did."""
    try:
        if not enabled():
            return
        with database.session() as conn:
            repository = AchievementRepository(conn)
            if once and repository.count(kind, detail):
                return
            repository.record(kind, language or "", str(detail or ""))
    except sqlite3.Error, OSError:
        pass


def record_card(card: dict, origin: str = "", recommended: bool = False) -> None:
    """Records a card just made, `origin` being the page it comes from (ORIGINS), its source (book, game...) and media
    being on the card."""
    if not enabled():
        return
    try:
        with database.session() as conn:
            _record_card(AchievementRepository(conn), card, origin, recommended)
    except sqlite3.Error, OSError:
        pass


def _record_card(
    repository: AchievementRepository, card: dict, origin: str, recommended: bool, created: float | None = None
) -> None:
    language = card.get("language", "")
    origin = origin if origin in dict(ORIGINS) else ""
    fields, media = card.get("fields") or {}, card.get("media") or {}
    repository.record("card", language, origin, created)
    repository.record("card_source", language, str(fields.get("source") or "").strip(), created)
    if all(media.get(name) for name in ("image", "audio", "sentence_audio")):
        repository.record("card_full_media", language, "", created)
    if str(fields.get("sentence_translation") or "").strip():
        repository.record("card_translated", language, "", created)
    if media.get("audio"):
        repository.record("card_word_audio", language, "", created)
    if origin == "game" and media.get("sentence_audio"):
        repository.record("card_game_audio", language, "", created)
    if recommended:
        repository.record("card_recommended", language, "", created)


def _origin_of(source: str) -> str:
    """The page an older card comes from, as far as its source tells (the Clipboard and games say it)."""
    return {"Clipboard": "clipboard", "Video game": "game"}.get(source, "")


def backfill(repository: AchievementRepository, conn: sqlite3.Connection) -> None:
    """Counts the cards made before the achievements were turned on, once."""
    for row in conn.execute("SELECT * FROM cards ORDER BY created").fetchall():
        card = {**dict(row), "fields": json.loads(row["fields"]), "media": json.loads(row["media"])}
        source = str(card["fields"].get("source") or "")
        _record_card(repository, card, _origin_of(source), False, card["created"])
        if card["status"] == "exported":
            repository.record("apkg", card["language"], "", card["created"])


def note_reviews(language: str, by_day: dict[date, int], today: date, reviewed: int, due: int) -> None:
    """Keeps what the achievements need of Anki's reviews of a language, read for the home page (reviews.summary)."""
    if not enabled():
        return
    days = {day for day, count in by_day.items() if count}
    try:
        stored = settings.get(REVIEWS, {}) or {}
        stored[language] = {
            "total": sum(by_day.values()),
            "best_day": max(by_day.values(), default=0),
            "longest": counts.longest_run(days),
            "full_year": counts.full_year(days),
            "new_year": any(day.month == 1 and day.day == 1 for day in days),
        }
        settings.set(REVIEWS, stored)
        if reviewed and not due:
            record("reviews_done", language, today.isoformat(), once=True)
    except sqlite3.Error, OSError:
        pass
