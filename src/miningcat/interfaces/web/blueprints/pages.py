from flask import Blueprint, redirect, render_template

from miningcat.application import i18n
from miningcat.application.anki import writing
from miningcat.application.library import videos
from miningcat.config.app_info import GITHUB_URL

bp = Blueprint("pages", __name__)


# Home: the user chooses the language they study, then a screen.
@bp.get("/")
def home():
    return render_template("home.html", ui_languages=i18n.describe_languages())


@bp.get("/words/")
def words_page():
    return render_template("words.html")


# The next words to learn are the most frequent words of the frequency lists not studied yet (static/next_words.js).
@bp.get("/words/next/")
def next_words_page():
    return render_template("next_words.html")


# This lists the cards made with MiningCat, those waiting for Anki first.
@bp.get("/cards/")
def cards_page():
    return render_template("cards.html")


# Each tool has its screen (templates/tools/) and its script (static/tools/).
@bp.get("/games/")
def games_page():
    return render_template("tools/games.html")


@bp.get("/subtitles/")
def subtitles_page():
    return render_template("tools/subtitles.html")


@bp.get("/audiobooks/")
def audiobooks_page():
    return render_template("tools/audiobooks.html")


@bp.get("/word-lists/")
def word_lists_page():
    return render_template("tools/word_lists.html")


@bp.get("/csv-to-cards/")
def csv_page():
    return render_template("tools/csv.html")


# This shows the video game captures, with the dictionary popup and the card creator (see blueprints/game.py). The Games page opens it.
@bp.get("/game/")
def game_page():
    return render_template("game.html")


# Clipboard: a text typed or pasted by the user, then read with the dictionary popup (static/clipboard.js).
@bp.get("/clipboard/")
def clipboard_page():
    return render_template("clipboard.html")


# E-reader: the words sent from KOReader with their sentence, read like the Clipboard (static/inbox.js).
@bp.get("/inbox/")
def inbox_page():
    return render_template("inbox.html")


@bp.get("/settings/")
def settings_page():
    return render_template(
        "settings.html",
        github_url=GITHUB_URL,
        ui_languages=i18n.describe_languages(),
        writing_languages=writing.LANGUAGES,
        gap_speeds=videos.GAP_SPEEDS,
        ranges=videos.RANGES,
    )


# The user may have bookmarked these old addresses.
@bp.get("/converter/")
def old_converter_page():
    return redirect("/subtitles/")


@bp.get("/settings/next-words/")
def old_next_words_page():
    return redirect("/words/next/")
