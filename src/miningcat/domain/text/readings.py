import re
import unicodedata

from zhuyin_converter import pinyin_to_zhuyin

from miningcat.domain.languages.study_language import CHINESE_LANGUAGES
from miningcat.domain.text import taigi
from miningcat.domain.text.kana import katakana_to_hiragana

_LATIN = re.compile(r"[A-Za-z]")


def normalize_reading(reading: str, language: str) -> str:
    """Canonical reading used to identify a word (pinyin spacing and case vary between dictionaries)."""
    reading = unicodedata.normalize("NFC", reading or "").strip()
    if language == "nan" and _LATIN.search(reading):
        reading = taigi.respell(reading, "tailo")  # A POJ reading is identified by its Tâi-lô spelling.
    if language in CHINESE_LANGUAGES:
        return re.sub(r"[\s・:'’-]", "", reading.lower())
    if language == "ja":
        return katakana_to_hiragana(reading)
    return reading


def reading_key(reading: str, language: str) -> str:
    """Key telling whether two dictionary readings are the same pronunciation: in Mandarin, pinyin with tone numbers
    (xing2), with tone marks (xíng) and zhuyin (ㄒㄧㄥˊ) are. Only for comparing dictionaries: saved words use
    normalize_reading."""
    if language == "zh":
        zhuyin = pinyin_to_zhuyin(reading)
        if zhuyin:
            # Dictionaries may write the first tone ˉ, and the neutral tone's dot before or after its syllable.
            zhuyin = re.sub(r"[\sˉ]", "", zhuyin)
            return zhuyin.replace("˙", "") + "˙" * zhuyin.count("˙")
    if language == "nan":
        key = taigi.reading_key(reading)
        if key:
            return key
    return normalize_reading(reading, language)


def reading_match(reading: str, other: str, language: str) -> int:
    """How well two readings agree: 2 the same pronunciation, 1 the same syllables with other tones (Mandarin:
    an erhua or a neutral tone written another way), 0 not."""
    key, other_key = reading_key(reading, language), reading_key(other, language)
    if not key or not other_key:
        return 0
    if key == other_key:
        return 2
    if language == "zh":
        toneless = lambda zhuyin: re.sub(r"[ˊˇˋ˙]", "", zhuyin)
        return 1 if toneless(key) == toneless(other_key) else 0
    if language == "nan":  # Tone sandhi or a written neutral tone only changes the tone numbers.
        return 1 if re.sub(r"\d", "", key) == re.sub(r"\d", "", other_key) else 0
    return 0
