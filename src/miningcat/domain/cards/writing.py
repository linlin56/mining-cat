"""The writing cards of MiningCat's note type: the sentence asks its word by its reading, to be written by hand."""

import re

from zhuyin_converter import numbered_pinyin

from miningcat.domain.sentence_readings.card_sentence import (
    HAN,
    HAN_CHARACTER,
    display_pinyin,
    field_html,
    plain_sentence,
)

_BRACKETS = re.compile(r"\[[^\]]*\]")
_BOLD = re.compile(r"<(b|strong)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_READ_RUN = re.compile(r"([^\[\]]*)\[([^\]]*)\]")
_TAG = re.compile(r"(<[^>]+>)")
# This character stands for the gap while the sentence is still plain text.
_GAP = "\x00"
_MASK = "＿"


def characters(word: str) -> list[str]:
    """The Chinese characters of a word, each once, in their order."""
    return list(dict.fromkeys(HAN_CHARACTER.findall(word)))


def gap_reading(word_with_reading: str, reading: str, system: str) -> str:
    """What the gap shows: 環境[huan2 jing4] gives ㄏㄨㄢˊ ㄐㄧㄥˋ, and AA制[zhi4] keeps its letters. `reading` is used
    when the word has no reading in brackets."""
    text = plain_sentence(word_with_reading)[0]
    runs = _READ_RUN.findall(text)
    if not runs:
        # The Reading field holds pinyin or zhuyin, depending on the note's age and on the settings of its time.
        text = plain_sentence(reading)[0].strip()
        return display_pinyin(numbered_pinyin(text), system) or text
    parts = []
    for base, pinyin in runs:
        parts += [HAN_CHARACTER.sub("", base).strip(), display_pinyin(pinyin, system)]
    parts.append(HAN_CHARACTER.sub("", _READ_RUN.sub("", text)).strip())
    return " ".join(part for part in parts if part)


def gap_sentence(sentence: str, word: str, shown: str) -> str:
    """The sentence (HTML, with readings in brackets or not) with `shown` in place of its word, wherever the word is.
    Inside a longer word (電影 in 電影院), whose reading isn't the word's own, it is only masked."""
    gap = f'<span class="mc-gap">{field_html(shown)}</span>'
    text = plain_sentence(_BOLD.sub(_GAP, sentence))[0]
    text = re.sub(rf"(?<![{HAN}]){re.escape(word)}\[[^\]]*\]", _GAP, text)
    text = _BRACKETS.sub("", text)
    if _GAP not in text:
        text = text.replace(word, _GAP)
    text = text.replace(word, _MASK * len(word))
    if _GAP not in text:
        return gap
    return field_html(text).replace(_GAP, gap)


def hint(definition: str, word: str) -> str:
    """The definition (HTML) without the word itself, which some dictionaries write above its meanings."""
    # Only a zhuyin reading in parentheses tells a headword, because a meaning may be in parentheses too.
    without_headword = re.sub(rf"{re.escape(word)}\s*\([^)<]*[\u3105-\u312f][^)<]*\)[\s★]*", "", definition)
    parts = _TAG.split(without_headword)
    masked = "".join(part if part.startswith("<") else part.replace(word, _MASK * len(word)) for part in parts)
    return re.sub(r"<(p|div)>\s*</\1>", "", masked).strip()
