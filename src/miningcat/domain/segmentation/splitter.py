"""Splitting a text into dictionary words: the best split of runs of characters in languages written without
spaces, whole words (or expressions of a few words) in the others."""

import re

from miningcat.domain.dictionary.deinflection import LanguageTransformer
from miningcat.domain.languages import is_no_space
from miningcat.domain.segmentation.lexicon import Lexicon, match

MAX_WORDS = 4

# A word is made of letters, marks, digits, and the Japanese long vowel and iteration marks.
_WORD_CHAR = re.compile(r"[\wー々〻ゝゞヽヾ'’\-]", re.UNICODE)

_WORD_RUN = re.compile(_WORD_CHAR.pattern + "+", re.UNICODE)

_SPACE_WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)

_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)

# Korean particles and copula endings after nouns (친구와, 밥을) are recognised as such and never coloured.
# Wiktionary-based dictionaries do not always have them as entries.
KO_PARTICLES = frozenset(
    "은 는 이 가 을 를 의 에 에서 에게 께 께서 한테 와 과 랑 이랑 하고 도 만 까지 부터 로 으로 처럼 보다 "
    "마다 조차 밖에 이나 나 이나마 이든지 든지 요 이요 야 아 이야 이다 입니다 이에요 예요 였다 이었다".split()
)

# Korean words carry their particles and endings, so they are split inside like Japanese text.
_SPLIT_INSIDE_WORDS = {"ko"}

_PARTICLE = ""

# Taigi text has runs of Hanji, and romanized words with tone marks whose syllables are joined by hyphens.
_HAN_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003134f]+")
_ROMAN_WORD = re.compile(r"[^\W\d_](?:[^\W_]|[\u0300-\u036f])*(?:-+[^\W\d_](?:[^\W_]|[\u0300-\u036f])*)*")


# The best split has fewer words, rare words cost more, and a character no dictionary knows costs the most.
# Chinese has no rare words in CC-CEDICT, so its best split has the longest words.
# A Korean particle after a word costs little, so that 밥을 is 밥 + 을 and not a dialect verb 밥다.
def _cost(lex: Lexicon, headword: str | None) -> float:
    if headword is None:
        return 3.0
    if headword == _PARTICLE:
        return 0.3
    return 1.6 if headword in lex.rare else 1.0


# Dynamic programming from the end finds the best split, and on equal costs the longest first word wins like a greedy match.
def _split_run(run: str, offset: int, lex: Lexicon, transformer, memo: dict) -> list[tuple[int, int, str | None]]:
    run_length = len(run)
    best: list[tuple[float, int, str | None]] = [(0.0, 0, None)] * (run_length + 1)
    for start in range(run_length - 1, -1, -1):
        choice = (_cost(lex, None) + best[start + 1][0], 1, None)
        for length in range(min(lex.max_chars, run_length - start), 0, -1):
            piece = run[start : start + length]
            if piece not in memo:
                memo[piece] = match(lex, piece, transformer)
            options = [memo[piece]] if memo[piece] is not None else []
            if start > 0 and lex.language == "ko" and piece in KO_PARTICLES:
                options.append(_PARTICLE)
            for headword in options:
                cost = _cost(lex, headword) + best[start + length][0]
                if cost < choice[0]:
                    choice = (cost, length, headword)
        best[start] = choice
    tokens, start = [], 0
    while start < run_length:
        _, length, headword = best[start]
        if headword != _PARTICLE and (headword is not None or _LETTER.match(run[start])):
            tokens.append((offset + start, length, headword))
        start += length
    return tokens


# Each word of a text written without spaces is a start, a length, and a headword or None.
def _segment_no_space(text: str, lex: Lexicon, transformer) -> list[tuple[int, int, str | None]]:
    tokens = []
    memo: dict[str, str | None] = {}
    for run in _WORD_RUN.finditer(text):
        tokens += _split_run(run.group(), run.start(), lex, transformer, memo)
    return tokens


# Languages with spaces have whole words, or a few words making a dictionary expression like "a lot of".
def _segment_words(text: str, lex: Lexicon, transformer) -> list[tuple[int, int, str | None]]:
    spans = [
        (word_match.start(), word_match.end())
        for word_match in _SPACE_WORD.finditer(text)
        if _LETTER.search(word_match.group())
    ]
    tokens = []
    span_index = 0
    while span_index < len(spans):
        start = spans[span_index][0]
        found = None
        for count in range(min(MAX_WORDS, len(spans) - span_index), 0, -1):
            end = spans[span_index + count - 1][1]
            # An expression never spans a line or sentence break.
            if count > 1 and re.search(r"[\n.!?;:。！？]", text[start:end]):
                continue
            headword = match(lex, text[start:end], transformer)
            if headword is not None:
                found = (start, end - start, headword, count)
                break
        if found is None:
            tokens.append((start, spans[span_index][1] - start, None))
            span_index += 1
        else:
            tokens.append(found[:3])
            span_index += found[3]
    return tokens


# Taigi Hanji are split like Chinese, and romanized words are looked up whole by their reading in Hanji dictionaries.
def _segment_taigi(text: str, lex: Lexicon) -> list[tuple[int, int, str | None]]:
    tokens = []
    memo: dict[str, str | None] = {}
    position = 0
    for run in [*_HAN_RUN.finditer(text), None]:
        end = run.start() if run else len(text)
        for word in _ROMAN_WORD.finditer(text, position, end):
            tokens.append((word.start(), len(word.group()), match(lex, word.group())))
        if run:
            tokens += _split_run(run.group(), run.start(), lex, None, memo)
            position = run.end()
    return tokens


def split_words(lex: Lexicon, text: str, transformer: LanguageTransformer | None) -> list[tuple[int, int, str | None]]:
    """Words of `text` as (start, length, headword), headword None for a word missing from the dictionaries."""
    if not lex.entries:
        return []
    if lex.language == "nan":
        return _segment_taigi(text, lex)
    if is_no_space(lex.language) or lex.language in _SPLIT_INSIDE_WORDS:
        return _segment_no_space(text, lex, transformer)
    return _segment_words(text, lex, transformer)
