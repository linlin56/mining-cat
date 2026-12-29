"""MiningCat's own Anki note type, for the users who have none: one card per note (the sentence, or the word when
there's none, on the front), for any language, the readings written in brackets after their words (字[zi4],
日本[にほん], word[wɜːd]) shown above them. Its templates are the files next to this module."""

import json
import re
from pathlib import Path

from miningcat.domain.text.scripts import CHINESE_CHARACTERS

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
# A Korean word's hanja with their hangul (紹介[소개]하다), which its writing card asks for (domain/cards/hanja.py).
HANJA_FIELD = "Hanja"
WRITING_FIELDS = [WRITING_FIELD, WRITING_HINT_FIELD, HANJA_FIELD]
# This Anki search finds the writing cards, which the word statuses and the goals leave out.
WRITING_CARDS = f'"note:{NAME}" "card:{WRITING_TEMPLATE_NAME}"'
# Anki keeps the media whose name starts with "_" although no note mentions them.
MEDIA_PREFIX = "_miningcat-"
HANZI_WRITER_MEDIA = f"{MEDIA_PREFIX}hanzi-writer.js"
_STROKES_MEDIA = re.compile(rf"{MEDIA_PREFIX}[a-z]+-strokes-([0-9a-f]+)\.js")
# The first writing cards had these files, without a language in their name.
_OLD_MEDIA = re.compile(rf"{MEDIA_PREFIX}(strokes-[0-9a-f]+|labels)\.js")
# The templates of the writing cards that ask for the files of their note's language have this text.
_CURRENT_WRITING_TEMPLATE = 'data-language="{{Language}}"'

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
        HANJA_FIELD: "{hanja_readings}" if language == "ko" else "",
    }


def is_note_type(field_names: list[str]) -> bool:
    """Whether a note type has the fields of MiningCat's."""
    return set(FIELDS) <= set(field_names)


def is_current_writing_template(card: dict[str, str]) -> bool:
    """Whether a Writing card type of Anki ({"Front", "Back"}) finds the files of each language."""
    return _CURRENT_WRITING_TEMPLATE in card.get("Front", "") and _CURRENT_WRITING_TEMPLATE in card.get("Back", "")


def language_search(language: str) -> str:
    """The Anki search of the notes of a language, from their Language field (zh, zh-Hant or zh-Hans for Mandarin)."""
    tags = [f'"Language:{language}"', f'"Language:{language}-*"']
    if language == "zh":
        # The first writing cards were all in Mandarin, and some of their notes have no language.
        tags.append('"Language:"')
    return f"({' OR '.join(tags)})"


def media_prefix(language: str) -> str:
    """The start of the names of a language's own files, since two languages may draw a character differently."""
    return f"{MEDIA_PREFIX}{language}-"


def labels_media(language: str) -> str:
    return f"{media_prefix(language)}labels.js"


def strokes_media(language: str, character: str) -> str:
    """The media file holding the strokes of a character, read by writing.js."""
    return f"{media_prefix(language)}strokes-{ord(character):x}.js"


def strokes_media_character(name: str) -> str | None:
    """The character of a media file of strokes, None for another file."""
    found = _STROKES_MEDIA.fullmatch(name)
    return chr(int(found.group(1), 16)) if found else None


def is_old_media(name: str) -> bool:
    """Whether a file was made for the first writing cards, whose templates ask for it until they are updated."""
    return bool(_OLD_MEDIA.fullmatch(name))


def _global_script(name: str, language: str, key: str, value: str) -> str:
    """A script adding a value to a global variable of the cards, kept by language."""
    return f"((window.{name} = window.{name} || {{}}).{language} = window.{name}.{language} || {{}}){key} = {value};"


def strokes_script(language: str, character: str, strokes: dict) -> str:
    """The content of that file: a script, because a card can't fetch a JSON file in every Anki app."""
    data = json.dumps(strokes, separators=(",", ":"))
    return _global_script("miningcatStrokes", language, f"[{json.dumps(character)}]", data)


def labels_script(language: str, variants: dict[str, str], orders: dict[str, str]) -> str:
    """The content of the file with all the texts of the writing cards, in the user's language: {character: text}.

    `variants` is shown on the front, since it tells which form to write, and `orders` under the strokes of another standard."""
    labels = json.dumps({"variants": variants, "orders": orders}, ensure_ascii=False)
    return _global_script("miningcatWritingLabels", language, ".texts", labels)


def templates(reading_systems: dict[str, str]) -> dict:
    """{"css", "cards": {card type: {"Front", "Back"}}}, the writing cards included. `reading_systems`: how Mandarin
    readings are shown, {"zh": "pinyin" or "zhuyin"}, written in the templates (a change of setting needs the note type
    updated)."""
    options = json.dumps({"readings": reading_systems, "toneColors": True}, ensure_ascii=False)
    readings = _script("readings.js", {"__OPTIONS__": options})
    writing = _script("writing.js", {"__MEDIA_PREFIX__": MEDIA_PREFIX, "__CHINESE_CHARACTERS__": CHINESE_CHARACTERS})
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


def _script(name: str, values: dict[str, str]) -> str:
    text = _text(name)
    for placeholder, value in values.items():
        text = text.replace(placeholder, value)
    return f"<script>\n{text}</script>"
