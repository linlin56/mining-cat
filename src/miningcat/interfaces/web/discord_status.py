"""The Discord status of the user (Settings › Preferences): the page they're on, the language they study, and
their Anki streak (known once the home page asked Anki for it).

It needs a Discord application (https://discord.com/developers/applications): its name is the one Discord shows
("Playing MiningCat"), its Application ID goes in DISCORD_CLIENT_ID or the MININGCAT_DISCORD_CLIENT_ID environment
variable, and an image named "logo" in its Rich Presence › Art Assets is shown next to the status.
"""

import os

from flask import request

from miningcat.application import study_language, user_preferences
from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.domain.languages import LANGUAGES
from miningcat.infrastructure.system.discord_presence import Activity, DiscordPresence

DISCORD_CLIENT_ID = "1558140415755165768"
LOGO = "logo"
GAME_PAGE = "pages.game_page"
# Discord refuses longer lines.
MAX_DETAILS = 128

# The pages (Flask endpoints) and what the user does there; (without, with) an id in the URL for the libraries.
PAGES = {
    "pages.home": "In the menu",
    "pages.words_page": "Looking at their words",
    "pages.next_words_page": "Looking at their words",
    "pages.cards_page": "Looking at their cards",
    "achievements.achievements_page": "Looking at their achievements",
    "pages.games_page": "Choosing a game",
    GAME_PAGE: "Playing a game",
    "pages.subtitles_page": "Making the subtitles of a video",
    "pages.audiobooks_page": "Making an audiobook",
    "pages.word_lists_page": "Making a word list",
    "pages.csv_page": "Making cards",
    "pages.clipboard_page": "Reading a text",
    "pages.settings_page": "In the settings",
    "comics.comic_page": "Reading a comic",
    "books.page": ("Choosing a book", "Reading a book"),
    "player.page": ("Choosing a video", "Watching a video"),
}


def client_id() -> str:
    return os.environ.get("MININGCAT_DISCORD_CLIENT_ID", DISCORD_CLIENT_ID).strip()


def why_off() -> str:
    try:
        import pypresence  # noqa: F401
    except ImportError:
        return "pypresence isn't installed (make install)."
    return "no Discord Application ID (DISCORD_CLIENT_ID or MININGCAT_DISCORD_CLIENT_ID)."


def page_activity(endpoint: str | None, view_args: dict | None) -> str | None:
    doing = PAGES.get(endpoint or "")
    if isinstance(doing, tuple):
        doing = doing[1] if any(view_args or {}) else doing[0]
    return doing


def studying(language: str | None, streak: int) -> str:
    """The second line: "Japanese · 🔥 12-day streak"."""
    parts = [LANGUAGES[language] if language else "", f"🔥 {streak}-day streak" if streak > 0 else ""]
    return " · ".join(part for part in parts if part)


# The game page shows the source name of the game ("Playing <name>"), when there is one.
def game_activity(source_name: str) -> str:
    if not source_name:
        return PAGES[GAME_PAGE]
    doing = f"Playing {source_name}"
    return doing if len(doing) <= MAX_DETAILS else doing[: MAX_DETAILS - 1] + "…"


class DiscordStatus:
    def __init__(self, presence: DiscordPresence):
        self.presence = presence
        self.doing: str | None = None
        self.on_game_page = False
        self.streak = 0

    def page_opened(self) -> None:
        """before_request hook: a page of MiningCat was opened in the browser."""
        doing = page_activity(request.endpoint, request.view_args) if request.method == "GET" else None
        if doing:
            self.on_game_page = request.endpoint == GAME_PAGE
            self.doing = game_activity(GameOcrSettings.load().source_name) if self.on_game_page else doing
            self.refresh()

    def game_renamed(self, source_name: str) -> None:
        """The source name was changed in the Games page: shown right away if the game page is the last one opened."""
        if self.on_game_page:
            self.doing = game_activity(source_name)
            self.refresh()

    def streak_changed(self, streak: int) -> None:
        """The Anki streak, as the home page last got it."""
        if streak != self.streak:
            self.streak = streak
            self.refresh()

    def refresh(self) -> None:
        """Shows the last page opened, or nothing if the user turned it off."""
        if not self.doing or user_preferences.get_preferences()["discord"] != "on":
            self.presence.show(None)
            return
        language = study_language.current()
        self.presence.show(
            Activity(
                details=self.doing, state=studying(language, self.streak), large_image=LOGO, large_text="MiningCat"
            )
        )
