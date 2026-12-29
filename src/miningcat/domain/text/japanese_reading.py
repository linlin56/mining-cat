"""The kana reading of a Japanese word, from janome's dictionary (IPADIC): 食べる is たべる, whatever dictionaries the
user has."""

import os
import re
import threading
from functools import lru_cache

from miningcat.domain.text.kana import katakana_to_hiragana
from miningcat.domain.text.scripts import HAN_CHARACTER

_tokenizer = None
_lock = threading.Lock()


def _janome():
    global _tokenizer
    with _lock:
        if _tokenizer is None:
            from janome.tokenizer import Tokenizer

            _tokenizer = Tokenizer()  # Loading its dictionary takes about a second, so it is done once.
        return _tokenizer


@lru_cache(maxsize=4096)  # The popup asks for the same candidates again at each hover.
def kana_reading(word: str) -> str:
    """The reading of `word` in hiragana ("" when janome doesn't know one of its parts)."""
    parts = []
    for token in _janome().tokenize(word):
        reading = token.reading if token.reading and token.reading != "*" else ""
        if not reading:
            return ""
        parts.append(reading)
    return katakana_to_hiragana("".join(parts))


_KANA_RUN = re.compile(r"[぀-ヿー]+|[^぀-ヿー]+")
_KANA = re.compile(r"^[぀-ヿー]+$")


def inflected_reading(surface: str, headword: str, reading: str) -> str:
    """The reading of a conjugated word from its dictionary form's: 食べた from 食べる たべる gives たべた. The word itself
    when its reading can't be told."""
    # The kanji of 来る is read differently in each form: 来た きた, 来ない こない.
    if surface != headword and headword.endswith("来る"):
        return kana_reading(surface) or surface
    stem = os.path.commonprefix([surface, headword])  # noqa: RUF071 (strings, not paths: character by character is meant)
    ending = headword[len(stem) :]
    if not stem or HAN_CHARACTER.search(ending) or not reading.endswith(ending):
        return surface
    return reading[: len(reading) - len(ending)] + surface[len(stem) :]


def furigana(word: str, reading: str) -> str:
    """The word with its reading in brackets after its kanji only, as Anki writes furigana: 食[た]べる, 取[と]り扱[あつか]い.
    The kana the word shares with its reading are left bare; when they don't line up with it, the whole word gets it
    (食べる[たべる]). A word in kana only, or without a reading, stays as it is."""
    if not reading or reading == word:
        return word
    runs = _KANA_RUN.findall(word) or [word]
    if all(_KANA.match(run) for run in runs):
        return word
    if any(_KANA.match(run) for run in runs):
        pattern = "".join(re.escape(katakana_to_hiragana(run)) if _KANA.match(run) else "(.+?)" for run in runs)
        match = re.fullmatch(pattern, katakana_to_hiragana(reading))
        if match:
            parts, group = [], 1
            for run in runs:
                if _KANA.match(run):
                    parts.append(run)
                else:
                    parts.append(f"{run}[{reading[match.start(group) : match.end(group)]}]")
                    group += 1
            return "".join(parts)
    return f"{word}[{reading}]"
