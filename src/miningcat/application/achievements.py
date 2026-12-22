"""The user's achievements (domain/achievements), when they turn them on in Settings › Preferences (the home page
offers it). Their counts come from what MiningCat keeps anyway (words, cards, books, goals...) and from the activity
recorded here while they're on (a word looked up, a line of a game, a conversion...). An achievement's tier, once
unlocked, stays: deleting cards or books doesn't take it back.

The pages ask for the new tiers (claim_new): each achievement shows a popup for its highest new tier only, the tiers
before it are unlocked without one. That's also what happens when they're turned on with a library already full."""

import sqlite3
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta

from miningcat.application import activity, i18n, onboarding, user_preferences
from miningcat.application.anki import config as anki_config
from miningcat.application.anki import goals as anki_goals
from miningcat.application.library import folders
from miningcat.application.library.books import library as books
from miningcat.application.library.comics import library as comics
from miningcat.application.library.videos import catalog as videos
from miningcat.application.mining import frequency, translation
from miningcat.config.paths import paths
from miningcat.domain import achievements as domain
from miningcat.domain.achievements import counts
from miningcat.domain.achievements.catalog import ACHIEVEMENTS, BY_KEY, CATEGORIES, ORIGINS
from miningcat.domain.languages.study_language import LANGUAGES
from miningcat.infrastructure.files.json_files import read_json
from miningcat.infrastructure.persistence.achievement_repository import AchievementRepository
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_repository import DictionaryRepository
from miningcat.infrastructure.persistence.settings_store import settings
from miningcat.infrastructure.persistence.word_repository import WordRepository
from miningcat.infrastructure.speech import omnivoice_tts
from miningcat.infrastructure.system import components

# The pages of MiningCat, by the endpoint that shows them (for "Open every page").
PAGES = (
    "pages.home",
    "pages.words_page",
    "pages.next_words_page",
    "pages.cards_page",
    "pages.games_page",
    "pages.game_page",
    "pages.subtitles_page",
    "pages.audiobooks_page",
    "pages.word_lists_page",
    "pages.csv_page",
    "pages.clipboard_page",
    "pages.inbox_page",
    "pages.settings_page",
    "achievements.achievements_page",
    "books.page",
    "comics.comic_page",
    "player.page",
)
# A book, a comic or a video counts as finished from this percent.
FINISHED = 98
# The words of a frequency list needed known for "Common words", and the rank of a rare word.
COVERAGE = 0.9
RARE_RANK = 20_000
# The counts are measured again at most this often (in seconds), however many pages ask.
REFRESH = 20
# Whether the cards made before the achievements were turned on were counted.
_BACKFILLED = "achievements_backfilled"


def _card_metrics(repository: AchievementRepository, conn: sqlite3.Connection) -> dict[str, int]:
    cards = repository.events("card")
    moments = [datetime.fromtimestamp(card["created"]) for card in cards]
    days = [moment.date() for moment in moments]
    origins = repository.details("card")
    sources = repository.details("card_source")
    sources.pop("", None)
    marathon = Counter(
        (datetime.fromtimestamp(event["created"]).date(), event["detail"])
        for event in repository.events("card_source")
        if event["detail"]
    )
    exported = conn.execute("SELECT COUNT(*) FROM cards WHERE status = 'exported'").fetchone()[0]
    # A card sent with Anki closed waits as pending: it reached Anki later than it was made.
    sent_later = conn.execute("SELECT COUNT(*) FROM cards WHERE status = 'sent' AND updated - created > 60").fetchone()[
        0
    ]
    return {
        "cards": len(cards),
        "cards_best_day": counts.best_day(days),
        "cards_streak": counts.longest_run(set(days)),
        "cards_full_media": repository.count("card_full_media"),
        "cards_translated": repository.count("card_translated"),
        "cards_word_audio": repository.count("card_word_audio"),
        "game_audio_cards": repository.count("card_game_audio"),
        "recommended_cards": repository.count("card_recommended"),
        "cards_sent_later": sent_later,
        "apkg_exports": max(exported, repository.count("apkg")),
        **{f"cards_from:{key}": origins.get(key, 0) for key, _name in ORIGINS},
        "origins": sum(1 for key, _name in ORIGINS if origins.get(key)),
        "sources": len(sources),
        "marathon": int(max(marathon.values(), default=0) >= 50),
        "night_card": int(counts.at_hours(moments, 2, 5)),
        "morning_card": int(counts.at_hours(moments, 5, 7)),
        "comeback": int(counts.comeback(moments)),
    }


def _coverage(language: str, known: set[str]) -> tuple[int, bool]:
    """(the most frequent words of the language's frequency lists that are 90% known: 100, 500... or 0; whether a word
    ranked over 20,000 is known)."""
    ranker = frequency.Ranker(language)
    if not ranker.table:
        return 0, False
    words = frequency.ordered(language, ranker.table)
    best = 0
    for size in BY_KEY["coverage"].goals:
        top = words[:size]
        if len(top) < size or sum(1 for word in top if word.lower() in known) < COVERAGE * size:
            break
        best = size
    rare = any((ranker.rank(word) or 0) > RARE_RANK for word in known)
    return best, rare


def _word_metrics(conn: sqlite3.Connection) -> dict[str, int]:
    words = WordRepository(conn)
    by_language = words.counts()
    metrics = {f"known:{language}": statuses.get("known", 0) for language, statuses in by_language.items()}
    best_week, coverage, rare = 0, 0, False
    for language, statuses in by_language.items():
        history = {date.fromisoformat(day): known for day, known in words.known_history(language).items()}
        best_week = max(best_week, counts.best_gain(history))
        if statuses.get("known"):
            known = {expression.lower() for expression in words.known_expressions(language)}
            language_coverage, language_rare = _coverage(language, known)
            coverage, rare = max(coverage, language_coverage), rare or language_rare
    return {
        **metrics,
        "known": sum(statuses.get("known", 0) for statuses in by_language.values()),
        "learning": max((statuses.get("learning", 0) for statuses in by_language.values()), default=0),
        "ignored": sum(statuses.get("ignored", 0) for statuses in by_language.values()),
        "known_best_week": best_week,
        "coverage": coverage,
        "rare_known": int(rare),
        "languages": sum(1 for language in by_language if language in LANGUAGES),
        "languages_100": sum(
            1 for language, statuses in by_language.items() if language in LANGUAGES and statuses.get("known", 0) >= 100
        ),
    }


def _review_metrics(repository: AchievementRepository) -> dict[str, int]:
    stored = (settings.get(activity.REVIEWS, {}) or {}).values()
    return {
        "reviews": sum(language.get("total", 0) for language in stored),
        "reviews_best_day": max((language.get("best_day", 0) for language in stored), default=0),
        "review_streak": max((language.get("longest", 0) for language in stored), default=0),
        "reviews_full_year": int(any(language.get("full_year") for language in stored)),
        "new_year_reviews": int(any(language.get("new_year") for language in stored)),
        "reviews_done_days": len(repository.details("reviews_done")),
    }


def _goal_metrics() -> dict[str, int]:
    reached, biggest, early, rebound = 0, 0, False, False
    for language in LANGUAGES:
        language_goals = anki_goals.get_goals(language)
        missed = [goal for goal in language_goals if goal["status"] == "missed"]
        for goal in language_goals:
            if goal["status"] != "reached" or not goal.get("reached_on"):
                continue
            reached += 1
            biggest = max(biggest, int(goal["words"]))
            on, by = date.fromisoformat(goal["reached_on"]), date.fromisoformat(goal["by"])
            early = early or by - on >= timedelta(days=30)
            rebound = rebound or any(date.fromisoformat(miss["by"]) < on for miss in missed)
    return {"goals_reached": reached, "goal_biggest": biggest, "goal_early": int(early), "goal_rebound": int(rebound)}


def _vertical(book_id: str) -> bool:
    writing = books.get_prefs(book_id).get("writing", "auto")
    return (books.get_meta(book_id).get("writing") if writing in ("auto", None) else writing) == "vertical"


def _library_metrics(repository: AchievementRepository) -> dict[str, int]:
    all_books = books.list_books()
    finished = [book for book in all_books if book["percent"] >= FINISHED]
    characters = 0
    for book in all_books:
        try:
            characters += round(books.get_meta(book["id"]).get("total_chars", 0) * book["percent"] / 100)
        except books.BookError, OSError, ValueError:
            continue
    vertical = False
    for book in finished:
        try:
            vertical = vertical or _vertical(book["id"])
        except books.BookError, OSError, ValueError:
            continue
    return {
        "books": len(all_books),
        "books_finished": len(finished),
        "characters_read": characters,
        "comics_finished": sum(1 for comic in comics.list_comics() if comic["percent"] >= FINISHED),
        "videos_finished": sum(1 for video in videos.list_videos() if video["percent"] >= FINISHED),
        "vertical_finished": int(vertical),
        "book_audio": repository.count("book_audio"),
        "folders": len(folders.list_folders()["folders"]),
    }


def _activity_metrics(repository: AchievementRepository) -> dict[str, int]:
    conversions = repository.details("conversion")
    voices = repository.details("voice")
    return {
        "conversions": sum(conversions.values()),
        "alignments": conversions.get("standard", 0),
        "narrations": conversions.get("generate_audio", 0),
        "transcriptions": repository.count("transcription"),
        "subtitles_ocr": repository.count("subtitles_ocr"),
        "platforms": len(repository.details("download")),
        "frequency_lists": repository.count("frequency_list"),
        "game_lines": repository.count("game_line"),
        "ocr_engines": len([engine for engine in repository.details("game_line") if engine]),
        "capture:android": repository.count("capture", "android"),
        "capture:airplay": repository.count("capture", "airplay"),
        "game_page": repository.count("game_page"),
        "lookups": repository.count("lookup"),
        "comprehension": max((int(percent) for percent in repository.details("comprehension")), default=0),
        "voices": len(voices),
        "voice_engine:omnivoice": sum(count for voice, count in voices.items() if omnivoice_tts.is_voice(voice)),
        "updates": repository.count("update"),
        "cli": repository.count("cli"),
        "pages_all": int(set(PAGES) <= set(repository.details("page"))),
    }


def _setup_metrics(conn: sqlite3.Connection) -> dict[str, int]:
    dictionaries = DictionaryRepository(conn).all()
    preferences = user_preferences.get_preferences()
    defaults = {key: choices[0] for key, choices in user_preferences.CHOICES.items()}
    notes = anki_config.get_config().get("notes", {})
    elevenlabs = settings.get("elevenlabs", {}) or {}
    ereader = settings.get("ereader_link", {}) or {}
    return {
        "dictionaries": len(dictionaries),
        "terms": sum(dictionary.get("term_count") or 0 for dictionary in dictionaries),
        "strokes": int(any(dictionary.get("stroke_count") for dictionary in dictionaries)),
        "game_profiles": len(read_json(paths.game_profiles, {}) or {}),
        "onboarding": int(bool(settings.get(onboarding.SETTING, []))),
        "anki": int(any(isinstance(note, dict) and note.get("deck") for note in notes.values())),
        "components": sum(1 for component_id in components.COMPONENTS if _installed(component_id)),
        "translation_models": int(any(_model_installed(name) for name in translation.MODELS)),
        "ereader": int(isinstance(ereader, dict) and ereader.get("enabled") is True),
        "elevenlabs": int(isinstance(elevenlabs, dict) and bool(elevenlabs.get("api_key"))),
        "discord": int(bool(AchievementRepository(conn).count("discord"))),
        "colours": int(any(preferences[key] != defaults[key] for key in ("theme", "highlights", "heatmap"))),
        "portable_import": int(any(paths.root.parent.glob("before-import-*"))),
    }


def _installed(component_id: str) -> bool:
    try:
        return components.installed(component_id)
    except Exception:  # A component that can't say isn't counted.
        return False


def _model_installed(name: str) -> bool:
    try:
        return translation.installed(name)
    except Exception:  # A model that can't say isn't counted.
        return False


def metrics() -> dict[str, int]:
    """Every count followed by an achievement (Achievement.metric)."""
    with database.session() as conn:
        repository = AchievementRepository(conn)
        result = {
            **_card_metrics(repository, conn),
            **_word_metrics(conn),
            **_review_metrics(repository),
            **_activity_metrics(repository),
            **_setup_metrics(conn),
            **_library_metrics(repository),
        }
    return {**result, **_goal_metrics()}


class _Refresh:
    """When the counts were last measured: the pages ask often, and measuring reads the whole library."""

    def __init__(self):
        self.lock = threading.Lock()
        self.last = 0.0


_refresh = _Refresh()


def evaluate(force: bool = False) -> dict[str, int] | None:
    """Unlocks the tiers the counts reached, and returns the counts (None when they were measured just before). Of an
    achievement's new tiers, only the highest shows a popup."""
    with _refresh.lock:
        if not force and time.monotonic() - _refresh.last < REFRESH:
            return None
        _refresh.last = time.monotonic()
    values = metrics()
    with database.session() as conn:
        repository = AchievementRepository(conn)
        unlocked = repository.unlocked()
        for achievement in ACHIEVEMENTS:
            have = len(unlocked.get(achievement.key, []))
            reached = achievement.reached(values.get(achievement.metric, 0))
            if reached <= have:
                continue
            repository.mark_seen(achievement.key)
            for tier in range(have + 1, reached + 1):
                repository.unlock(achievement.key, tier, seen=tier < reached)
    return values


def turn_on() -> None:
    """Counts what the user did before (the cards made), once, and unlocks what's already reached."""
    with database.session() as conn:
        if not settings.get(_BACKFILLED, False):
            activity.backfill(AchievementRepository(conn), conn)
    settings.set(_BACKFILLED, True)
    evaluate(force=True)


def _translated_text(achievement: domain.Achievement, tier: int) -> str:
    """The achievement's description in the UI language, with {n} and {singular|plural} substituted."""
    key = f"achievements_catalog.achievement.{achievement.key}.description"
    template = i18n.translate(key)
    if template == key:
        template = achievement.description
    goal = achievement.goals[min(tier, len(achievement.goals)) - 1]
    text = domain._FORMS.sub(lambda match: match[1] if goal == 1 else match[2], template)
    return text.replace("{n}", f"{goal:,}")


def _translated_title(achievement: domain.Achievement) -> str:
    key = f"achievements_catalog.achievement.{achievement.key}.title"
    return i18n.translate(key)


def _translated_tier_name(achievement: domain.Achievement, tier: int) -> str:
    name = achievement.tier_name(tier)
    if not name:
        return ""
    return i18n.translate(f"achievements_catalog.tier.{name}")


def _describe(achievement: domain.Achievement, tier: int) -> dict:
    return {
        "key": achievement.key,
        "title": _translated_title(achievement),
        "tier": tier,
        # The key is the same in every interface language, so the pages choose the medal with it.
        "tier_key": achievement.tier_name(tier),
        "tier_name": _translated_tier_name(achievement, tier),
        "text": _translated_text(achievement, tier),
        "icon": achievement.icon,
        "points": achievement.points(tier) - achievement.points(tier - 1),
    }


def claim_new() -> list[dict]:
    """The tiers unlocked since the pages last asked, to show in popups (each shown once, in one tab)."""
    if not activity.enabled():
        return []
    evaluate()
    with database.session() as conn:
        repository = AchievementRepository(conn)
        new = repository.unseen()
        repository.mark_seen()
    return [_describe(BY_KEY[item["key"]], item["tier"]) for item in new if item["key"] in BY_KEY]


def overview() -> dict:
    """Every achievement for the achievements page, by category: its tiers unlocked, the count and the next goal.
    Secret ones are hidden until unlocked."""
    values = evaluate(force=True) or {}
    with database.session() as conn:
        unlocked = AchievementRepository(conn).unlocked()
    points = 0
    by_category: dict[str, list[dict]] = {category: [] for category in CATEGORIES}
    for achievement in ACHIEVEMENTS:
        tiers = unlocked.get(achievement.key, [])
        have = len(tiers)
        points += achievement.points(have)
        if achievement.secret and not have:
            by_category[achievement.category].append({"key": achievement.key, "secret": True})
            continue
        value = values.get(achievement.metric, 0)
        done = have >= len(achievement.goals)
        by_category[achievement.category].append(
            {
                "key": achievement.key,
                "title": _translated_title(achievement),
                "icon": achievement.icon,
                "tiered": achievement.tiered,
                "tier": have,
                "tier_key": achievement.tier_name(have) if have else "",
                "tier_name": _translated_tier_name(achievement, have) if have else "",
                "tiers": len(achievement.goals),
                "text": _translated_text(achievement, have if done else have + 1),
                "value": value,
                "goal": achievement.goals[min(have, len(achievement.goals) - 1)],
                "done": done,
                "unlocked": tiers[-1]["unlocked"] if tiers else None,
            }
        )
    rank_info = domain.rank(points)
    rank_info["name"] = i18n.translate(f"achievements_catalog.rank.{rank_info['name']}")
    if rank_info["next"]:
        rank_info["next"] = i18n.translate(f"achievements_catalog.rank.{rank_info['next']}")
    return {
        "rank": rank_info,
        "unlocked": sum(1 for tiers in unlocked.values() if tiers),
        "total": len(ACHIEVEMENTS),
        "categories": [
            {"name": i18n.translate(f"achievements_catalog.category.{name}"), "achievements": items}
            for name, items in by_category.items()
        ],
    }
