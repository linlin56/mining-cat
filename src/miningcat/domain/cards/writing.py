"""The writing cards of MiningCat's note type: the sentence asks its word by its reading, to be written by hand.

The text found in the sentence and the characters to write can differ: 食べた asks for 食, and 소개하다 for 紹介."""

import re

from zhuyin_converter import numbered_pinyin

from miningcat.domain.cards import note_type
from miningcat.domain.cards.hanja import hanja_field, segments
from miningcat.domain.sentence_readings.card_sentence import display_pinyin, field_html, plain_sentence
from miningcat.domain.text.japanese_reading import inflected_reading, kana_reading
from miningcat.domain.text.scripts import HAN_CHARACTER

_BRACKETS = re.compile(r"\[[^\]]*\]")
_BOLD = re.compile(r"<(b|strong)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_READ_RUN = re.compile(r"([^\[\]]*)\[([^\]]*)\]")
_TAG = re.compile(r"(<[^>]+>)")
# This character stands for the gap while the sentence is still plain text.
_GAP = "\x00"
_ZHUYIN = re.compile("[\u3105-\u312f]")
_MASK = "＿"
_BOX = "□"


def characters(text: str) -> list[str]:
    """The Chinese characters of a word, each once, in their order."""
    return list(dict.fromkeys(HAN_CHARACTER.findall(text)))


def _gap(shown: str) -> str:
    return f'<span class="mc-gap">{field_html(shown)}</span>'


def gap_reading(word_with_reading: str, reading: str, system: str, language: str = "zh") -> str:
    """What the gap shows: 環境[huan2 jing4] gives ㄏㄨㄢˊ ㄐㄧㄥˋ, and AA制[zhi4] keeps its letters. `reading` is used
    when the word has no reading in brackets."""
    # Only the readings of Mandarin are pinyin: jyutping has tone numbers too, and Taigi is saved as it is shown.
    display = (lambda pinyin: display_pinyin(pinyin, system)) if language == "zh" else str
    text = plain_sentence(word_with_reading)[0]
    runs = _READ_RUN.findall(text)
    if not runs:
        # The Reading field holds pinyin or zhuyin, depending on the note's age and on the settings of its time.
        text = plain_sentence(reading)[0].strip()
        return (display(numbered_pinyin(text)) if language == "zh" else text) or text
    parts = []
    for base, run_reading in runs:
        parts += [HAN_CHARACTER.sub("", base).strip(), display(run_reading)]
    parts.append(HAN_CHARACTER.sub("", _READ_RUN.sub("", text)).strip())
    return " ".join(part for part in parts if part)


def form_in_sentence(sentence: str, word: str) -> str:
    """How the word is written in its sentence, which is in bold there: 食べた for 食べる."""
    text, bold = plain_sentence(_BRACKETS.sub("", sentence))
    return text[slice(*bold)].strip() if bold else word


def japanese_gap(form: str, word: str, reading: str) -> str:
    """The gap (HTML) of a word, with the reading of its form in the sentence: たべた for 食べた."""
    reading = reading or kana_reading(word)
    form_reading = inflected_reading(form, word, reading)
    # The reading of an irregular form can't always be told, and the gap must not show the kanji nor be empty.
    if not form_reading or HAN_CHARACTER.search(form_reading):
        return _gap(reading or _MASK * len(form))
    return _gap(form_reading)


def gap_sentence(sentence: str, word: str, gap: str, form: str = "") -> str:
    """The sentence (HTML, with readings in brackets or not) with `gap` (HTML) in place of its word, wherever the word is.
    Inside a longer word (電影 in 電影院), whose reading isn't the word's own, it is only masked. `form`: how the
    sentence writes the word, when it isn't as in the dictionary."""
    text = plain_sentence(_BOLD.sub(_GAP, sentence))[0]

    def hide(read_word: re.Match) -> str:
        start = read_word.start()
        inside_longer_word = start > 0 and HAN_CHARACTER.match(text, start - 1)
        return read_word.group() if inside_longer_word else _GAP

    # The character before is checked apart, since a pattern of all the characters is slow to compile for each word.
    text = re.sub(rf"{re.escape(word)}\[[^\]]*\]", hide, text)
    text = _BRACKETS.sub("", text)
    if _GAP not in text:
        text = text.replace(word, _GAP)
    for hidden in filter(None, (form, word)):
        text = text.replace(hidden, _MASK * len(hidden))
    if _GAP not in text:
        return gap
    return field_html(text).replace(_GAP, gap)


def _replace_in_text(field: str, replace) -> str:
    """The HTML of a field with `replace` applied to its text, its tags left as they are."""
    return "".join(part if part.startswith("<") else replace(part) for part in _TAG.split(field))


def _hide_characters(field: str) -> str:
    return _replace_in_text(field, lambda text: HAN_CHARACTER.sub(_MASK, text))


def hint(definition: str, word: str) -> str:
    """The definition (HTML) without the word itself, which some dictionaries write above its meanings."""
    without_headword = definition
    # Only a zhuyin reading in parentheses tells a headword, because a meaning may be in parentheses too.
    # Most definitions have none, and a pattern is slow to compile for each word.
    if word in definition and _ZHUYIN.search(definition):
        without_headword = re.sub(rf"{re.escape(word)}\s*\([^)<]*{_ZHUYIN.pattern}[^)<]*\)[\s★]*", "", definition)
    masked = _replace_in_text(without_headword, lambda text: text.replace(word, _MASK * len(word)))
    return re.sub(r"<(p|div)>\s*</\1>", "", masked).strip()


def _in_hangul(sentence: str, hangul: str, hanja: str) -> str:
    """The sentence (HTML) with its word in hangul, when it writes it in hanja: 學校에 becomes 학교에."""
    hanja_parts = [part for part in segments(hanja, hangul) if part.is_hanja]

    def read(bold: re.Match) -> str:
        shown = bold.group()
        for part in hanja_parts:
            shown = _replace_in_text(shown, lambda text, part=part: text.replace(part.text, part.hangul))
        # Another way to write the word can't be read hanja by hanja, but the card must say which word it asks for.
        return f"<b>{field_html(hangul)}</b>" if HAN_CHARACTER.search(_TAG.sub("", shown)) else shown

    if _BOLD.search(sentence):
        return _BOLD.sub(read, sentence)
    return _replace_in_text(sentence, lambda text: text.replace(hanja, hangul))


def korean_front(sentence: str, definition: str, hangul: str, hanja: str) -> str:
    """The sentence in hangul with its word in bold, the word with a box for each hanja (□□하다), and its meaning, which
    must be visible since many words are written the same in hangul."""
    shown = _hide_characters(_in_hangul(sentence, hangul, hanja)).strip() or f"<b>{field_html(hangul)}</b>"
    if not _BOLD.search(shown):
        shown = _replace_in_text(shown, lambda text: text.replace(hangul, f"<b>{hangul}</b>"))
    boxes = f'<div class="mc-boxes">{field_html(HAN_CHARACTER.sub(_BOX, hanja))}</div>'
    meaning = _hide_characters(definition).strip()
    return shown + boxes + (f'<div class="mc-writing-meaning">{meaning}</div>' if meaning else "")


def card_fields(language: str, fields: dict[str, str], word: str, written: str, system: str) -> dict[str, str]:
    """The fields that give a note its writing card. `word`: the note's word as it is read in the sentence, `written`:
    the same one with the characters to write ("" for a Korean word without known hanja), `system`: how the readings of
    Mandarin are shown."""
    sentence, definition = fields.get("Sentence", ""), fields.get("Definition", "")
    if language == "ko":
        front = korean_front(sentence, definition, word, written or word)
        filled = {note_type.WRITING_FIELD: front, note_type.WRITING_HINT_FIELD: ""}
        # Without known hanja, the Hanja field stays as the user left it.
        return {**filled, note_type.HANJA_FIELD: hanja_field(written, word)} if written else filled
    form = form_in_sentence(sentence, word)
    if language == "ja":
        gap = japanese_gap(form, word, plain_sentence(fields.get("Reading", ""))[0].strip())
    else:
        shown = gap_reading(fields.get("Word with reading", ""), fields.get("Reading", ""), system, language)
        gap = _gap(shown or _MASK * len(word))
    return {
        note_type.WRITING_FIELD: gap_sentence(sentence, word, gap, form),
        note_type.WRITING_HINT_FIELD: hint(definition, word),
    }
