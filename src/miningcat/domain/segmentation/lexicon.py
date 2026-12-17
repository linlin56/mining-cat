import re
from dataclasses import dataclass, field

from miningcat.domain.dictionary.deinflection import LanguageTransformer
from miningcat.domain.text import taigi
from miningcat.domain.text.kana import hiragana_to_katakana, katakana_to_hiragana
from miningcat.domain.text.variants import text_variants

# The longest headword tried is counted in characters for no-space languages and in words for the others.
MAX_CHARS = 16

# A word is rare when all its senses have one of these Wiktionary tags.
_RARE_TAGS = frozenset(("dialect", "dialectal", "archaic", "obsolete", "rare", "dated"))

_KANA_END = re.compile(r"[぀-ヿ]$")


def taigi_reading_form(reading: str) -> str:
    """How a Taigi dictionary's reading is kept to find romanized words: lower-case Tâi-lô with tone marks,
    syllables joined by hyphens (tsia̍h-pn̄g, whether the dictionary writes chia̍h-pn̄g or tsiah8 png7)."""
    return re.sub(r"\s+", "-", taigi.respell(reading.strip().lower(), "tailo"))


@dataclass
class Lexicon:
    """The headwords of the enabled dictionaries of a language, as the segmentation needs them."""

    language: str
    signature: tuple
    # Each headword maps to the part of speech flags of its entries for deinflection, or -1 when any form is accepted.
    entries: dict[str, int] = field(default_factory=dict)
    # Taigi maps romanized readings to Hanji headwords, so that romanized text can be read with Hanji dictionaries.
    # Japanese maps kana readings only for words whose main sense is usually written in kana (どこ -> 何処, だけ -> 丈).
    # Any other reading would read kana text as unrelated words, like した as 下 instead of the past of する.
    readings: dict[str, str] = field(default_factory=dict)
    # A split into common words is preferred over headwords whose entries all have a negative score, as in JMdict.
    rare: set[str] = field(default_factory=set)
    max_chars: int = 1


# JMdict-style tags start with the sense number ("1 adv uk"), which is absent when the word has one sense ("n uk").
def _usually_kana(def_tags: str | None, score: int | None) -> bool:
    tags = (def_tags or "").split()
    if "uk" not in tags or (score or 0) < 0:
        return False
    number = next((tag for tag in tags if tag.isdigit()), "1")
    return number == "1"


def _accepts(lex: Lexicon, headword: str, conditions: int, transformer) -> bool:
    flags = lex.entries.get(headword)
    if flags is None:
        return False
    if flags == -1 or conditions == 0 or transformer is None:
        return True
    return transformer.conditions_match(conditions, flags)


# The headword of a text can be the text itself, a spelling variant, a Japanese reading, or a deinflected form.
def match(lex: Lexicon, text: str, transformer=None) -> str | None:
    variants = text_variants(text, lex.language)
    if lex.language == "ja":
        # Katakana text can be a hiragana word (ニャー is にゃー), but hiragana text is not a katakana word (はま is not ハマ).
        katakana = hiragana_to_katakana(text)
        variants = [variant for variant in variants if variant == text or variant != katakana]
    for variant in variants:
        if variant in lex.entries:
            return variant
        if lex.readings and variant in lex.readings:
            return lex.readings[variant]
    if transformer is None:
        return None
    # Japanese inflections always end in kana, so other candidates cannot be deinflected.
    if lex.language == "ja" and not _KANA_END.search(text):
        return None
    for variant in variants:
        for deinflected in transformer.transform(variant)[1:]:
            if _accepts(lex, deinflected.text, deinflected.conditions, transformer):
                return deinflected.text
            if lex.readings and deinflected.conditions and deinflected.text in lex.readings:
                return lex.readings[deinflected.text]
    return None


def build_lexicon(language: str, signature: tuple, rows, transformer: LanguageTransformer | None) -> Lexicon:
    """The lexicon of the headwords of dictionary rows (expression, reading, rules, def_tags, score)."""
    strict = language in ("ja", "ko")
    lex = Lexicon(language, signature)
    best_score: dict[str, int] = {}
    for expression, reading, rules, def_tags, score in rows:
        if not expression:
            continue
        rules = (rules or "").split()
        if transformer is None or (not rules and not strict):
            flags = -1
        else:
            flags = transformer.flags_for_parts_of_speech(rules)
        score = score or 0
        if score >= 0 and _RARE_TAGS.intersection((def_tags or "").split()):
            score = -1
        if score > best_score.get(expression, -1 << 62):
            best_score[expression] = score
        previous = lex.entries.get(expression)
        lex.entries[expression] = -1 if previous == -1 or flags == -1 else (previous or 0) | flags
        if len(expression) > lex.max_chars:
            lex.max_chars = min(len(expression), MAX_CHARS)
        if language == "ja" and reading and reading != expression and _usually_kana(def_tags, score):
            lex.readings.setdefault(katakana_to_hiragana(reading), expression)
        elif language == "nan" and reading and reading != expression and re.search(r"[A-Za-z]", reading):
            lex.readings.setdefault(taigi_reading_form(reading), expression)
    # A reading that is itself a headword stays that headword.
    for reading in [known for known in lex.readings if known in lex.entries]:
        del lex.readings[reading]
    lex.rare = {expression for expression, score in best_score.items() if score < 0}
    # An inflected form is longer than its headword (食べていた, 食べる).
    if transformer is not None:
        lex.max_chars = MAX_CHARS
    return lex
