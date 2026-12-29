import html
import re

from zhuyin_converter import pinyin_to_zhuyin

from miningcat.application.mining import preferences, sentence_readings
from miningcat.application.mining.hanja import hanja_of
from miningcat.domain.cards import note_type
from miningcat.domain.cards.field_text import plain_field_text
from miningcat.domain.cards.fields import render_template
from miningcat.domain.cards.hanja import hanja_field, written_form
from miningcat.domain.sentence_readings.card_sentence import word_field
from miningcat.domain.text import pitch_accent, taigi
from miningcat.domain.text.japanese_reading import furigana
from miningcat.domain.text.scripts import HAN_CHARACTER


# Some fields are computed from the card's, like the zhuyin of a Mandarin word, since CC-CEDICT has no zhuyin.
# The readings of the word and of the sentence's words are computed when the card creator did not give them.
def derived_fields(language: str, fields: dict) -> dict:
    derived = {}
    if language == "zh":
        reading = re.sub(r"<[^>]+>", "", fields.get("reading", ""))
        if not fields.get("zhuyin"):
            derived["zhuyin"] = pinyin_to_zhuyin(reading)
        if not fields.get("word_readings"):
            derived["word_readings"] = word_field(re.sub(r"<[^>]+>", "", fields.get("word", "")).strip(), reading)
        if not fields.get("sentence_readings") and fields.get("sentence"):
            derived["sentence_readings"] = sentence_readings.annotate(language, fields["sentence"], reading)["field"]
    elif language == "nan":
        derived.update(_taigi_fields(fields))
    elif language == "ja":
        derived.update(_japanese_fields(fields))
    elif language == "ko":
        word, hanja = korean_forms([(fields.get("word", ""), fields.get("reading", ""), fields.get("hanja", ""))])[0]
        derived["hanja"] = hanja
        derived["hanja_readings"] = hanja_field(hanja, word) if hanja else ""
    return derived


def korean_forms(notes: list[tuple[str, str, str]]) -> list[tuple[str, str]]:
    """The word in hangul and in hanja ("" without any) of notes given as (word, reading, hanja): the hanja of the card,
    else those of the word itself, else those of the only word a dictionary writes so in hangul."""
    plain = [tuple(plain_field_text(field) for field in fields) for fields in notes]
    unknown = [word for word, _, hanja in plain if not hanja and not HAN_CHARACTER.search(word)]
    found = hanja_of(unknown)
    forms = []
    for word, reading, hanja in plain:
        in_hanja = bool(HAN_CHARACTER.search(word))
        written = written_form(hanja) or (word if in_hanja else found.get(word, ""))
        forms.append(((reading or word) if in_hanja else word, written))
    return forms


# Japanese cards get the word's furigana over its kanji only (食[た]べる) for the back of the card.
# Note types with a pitch field get the accent's downstep position alone.
def _japanese_fields(fields: dict) -> dict:
    derived = {}
    if not fields.get("word_readings"):
        word = re.sub(r"<[^>]+>", "", fields.get("word", "")).strip()
        derived["word_readings"] = furigana(word, re.sub(r"<[^>]+>", "", fields.get("reading", "")).strip())
    parsed = pitch_accent.parse_marker(fields.get("pitch", ""))
    derived["pitch"] = str(parsed[0]) if parsed else ""
    return derived


def language_tag(language: str) -> str:
    """The language of the cards, as a language tag telling the Chinese script learnt (zh-Hant): the fonts of
    the note type follow it."""
    if language == "zh":
        script = preferences.chinese_script_preference(language)
        return {"traditional": "zh-Hant", "simplified": "zh-Hans"}.get(script, "zh")
    return language


# Taigi cards get the reading in both romanizations, taibun's when the card has none.
# The readings of the word and of the sentence's Hanji words use the reading system chosen in the settings.
def _taigi_fields(fields: dict) -> dict:
    word = re.sub(r"<[^>]+>", "", fields.get("word", "")).strip()
    reading = re.sub(r"<[^>]+>", "", fields.get("reading", "")).strip() or taigi.reading(word)
    system = preferences.reading_system("nan")
    derived = {}
    for key in ("tailo", "poj"):
        if not fields.get(key) and reading:
            derived[key] = taigi.respell(reading, key)
    if not fields.get("word_readings") and word:
        derived["word_readings"] = f"{word}[{taigi.respell(reading, system)}]" if reading and reading != word else word
    if not fields.get("sentence_readings") and fields.get("sentence"):
        derived["sentence_readings"] = _taigi_sentence(fields["sentence"], system)
    return derived


# The sentence's Hanji words followed by their reading, its HTML (the card's word in bold) kept around them.
def _taigi_sentence(sentence: str, system: str) -> str:
    out = []
    for part in re.split(r"(<[^>]+>)", sentence):
        if part.startswith("<"):
            out.append(part)
            continue
        for word, reading in taigi.annotate(html.unescape(part), system):
            out.append(html.escape(word, quote=False) + (f"[{reading}]" if reading else ""))
    return "".join(out)


def note_fields(setup: dict, fields: dict, media: dict, language: str = "") -> dict[str, str]:
    """The fields of the Anki note of a card, from the templates of the note setup."""
    marker = fields.get("pitch", "")
    fields = {**fields, **derived_fields(language, fields)}
    if language == "ja" and note_type.is_note_type(list(setup["fields"])):
        # Only MiningCat's note type reads the pitch accent in the brackets (食[た;k2]べる), and others like Anki's furigana filter would take it for the reading.
        fields["word_readings"] = pitch_accent.with_pitch(fields.get("word_readings", ""), marker)
    if language:
        fields["language"] = language_tag(language)
    return {name: render_template(template, fields, media) for name, template in setup["fields"].items()}
