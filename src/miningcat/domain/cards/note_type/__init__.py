"""MiningCat's own Anki note type, for the users who have none: one card per note (the sentence, or the word when
there's none, on the front), for any language, the readings written in brackets after their words (字[zi4],
日本[にほん], word[wɜːd]) shown above them. Its templates are the files next to this module."""

import json
import re
from pathlib import Path

_DIR = Path(__file__).parent

NAME = "MiningCat"
TEMPLATE_NAME = "Recognition"
# fmt: off
FIELDS = ["Word", "Reading", "Word with reading", "Sentence", "Sentence translation", "Definition", "Word audio",
          "Sentence audio", "Image", "Notes", "Source", "Language"]
# fmt: on

# The writing cards are a second card type, added to the note type only for the users who want them.
# A note has one when its Writing field is filled (domain/cards/writing.py).
WRITING_TEMPLATE_NAME = "Writing"
WRITING_FIELD = "Writing"
WRITING_HINT_FIELD = "Writing hint"
WRITING_FIELDS = [WRITING_FIELD, WRITING_HINT_FIELD]
# This Anki search finds the writing cards, which the word statuses and the goals leave out.
WRITING_CARDS = f'"note:{NAME}" "card:{WRITING_TEMPLATE_NAME}"'
# Anki keeps the media whose name starts with "_" although no note mentions them.
MEDIA_PREFIX = "_miningcat-"
HANZI_WRITER_MEDIA = f"{MEDIA_PREFIX}hanzi-writer.js"
LABELS_MEDIA = f"{MEDIA_PREFIX}labels.js"
_STROKES_MEDIA = re.compile(rf"{MEDIA_PREFIX}strokes-([0-9a-f]+)\.js")

# Cards of these languages get readings in brackets for the word and the sentence, or the word only (食[た]べる).
_BRACKET_LANGUAGES = ("zh", "nan")
_WORD_READING_LANGUAGES = ("zh", "nan", "ja")


def field_templates(language: str) -> dict[str, str]:
    """What each field of the note type receives for the cards of a language."""
    brackets = language in _BRACKET_LANGUAGES
    return {
        "Word": "{word}",
        "Reading": "{reading}",
        "Word with reading": "{word_readings}" if language in _WORD_READING_LANGUAGES else "",
        "Sentence": "{sentence_readings}" if brackets else "{sentence}",
        "Sentence translation": "{sentence_translation}",
        "Definition": "{definition}",
        "Word audio": "{audio}",
        "Sentence audio": "{sentence_audio}",
        "Image": "{image}",
        "Notes": "{notes}",
        "Source": "{source}",
        "Language": "{language}",
    }


def is_note_type(field_names: list[str]) -> bool:
    """Whether a note type has the fields of MiningCat's."""
    return set(FIELDS) <= set(field_names)


def strokes_media(character: str) -> str:
    """The media file holding the strokes of a character, read by writing.js."""
    return f"{MEDIA_PREFIX}strokes-{ord(character):x}.js"


def strokes_media_character(name: str) -> str | None:
    """The character of a media file of strokes, None for another file."""
    found = _STROKES_MEDIA.fullmatch(name)
    return chr(int(found.group(1), 16)) if found else None


def strokes_script(character: str, strokes: dict) -> str:
    """The content of that file: a script, because a card can't fetch a JSON file in every Anki app."""
    return (
        "(window.miningcatStrokes = window.miningcatStrokes || {})"
        f"[{json.dumps(character)}] = {json.dumps(strokes, separators=(',', ':'))};"
    )


def labels_script(variants: dict[str, str], orders: dict[str, str]) -> str:
    """The content of the file with all the texts of the writing cards, in the user's language: {character: text}.

    `variants` is shown on the front, since it tells which form to write, and `orders` under the strokes of another standard."""
    labels = json.dumps({"variants": variants, "orders": orders}, ensure_ascii=False)
    return f"window.miningcatWritingLabels = {labels};"


def templates(reading_systems: dict[str, str]) -> dict:
    """{"css", "cards": {card type: {"Front", "Back"}}}, the writing cards included. `reading_systems`: how Mandarin
    readings are shown, {"zh": "pinyin" or "zhuyin"}, written in the templates (a change of setting needs the note type
    updated)."""
    options = json.dumps({"readings": reading_systems, "toneColors": True}, ensure_ascii=False)
    readings = _script("readings.js", "__OPTIONS__", options)
    writing = _script("writing.js", "__MEDIA_PREFIX__", MEDIA_PREFIX)
    return {
        "css": _text("style.css"),
        "cards": {
            TEMPLATE_NAME: {"Front": _text("front.html") + readings, "Back": _text("back.html") + readings},
            WRITING_TEMPLATE_NAME: {
                "Front": _text("writing_front.html") + writing,
                "Back": _text("writing_back.html") + readings + writing,
            },
        },
    }


def _text(name: str) -> str:
    return (_DIR / name).read_text(encoding="utf-8")


def _script(name: str, placeholder: str, value: str) -> str:
    return f"<script>\n{_text(name).replace(placeholder, value)}</script>"
