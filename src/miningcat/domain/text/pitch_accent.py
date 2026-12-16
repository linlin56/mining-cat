"""Japanese pitch accent. Dictionaries give a word's accent as its downstep position: the mora after which the pitch
drops, 0 when it doesn't (たべる 2: ta BE ꜜ ru). Its pattern follows from it: heiban (0), atamadaka (1), nakadaka
(inside the word), odaka (after its last mora), and kifuku for the verbs and i-adjectives with a drop, whose accent
moves as they conjugate. MiningCat's note type writes it in the word's brackets after a ";", the k of kifuku before
it: 食[た;k2]べる, 日本[にほん;2], ここ[ここ;0] (a word in kana only: its reading is itself, not shown)."""

import re
from collections.abc import Iterable

PATTERNS = ("heiban", "atamadaka", "nakadaka", "odaka", "kifuku")

_SMALL_KANA = set("ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ")

# Parts of speech (Yomitan's deinflection rules) that conjugate: verbs and i-adjectives. A noun taking する (vs)
# isn't one: it keeps the accent of the noun.
_CONJUGATED = re.compile(r"^(v1|v5\w*|vk|vz|vs-[is]|adj-i)$")

_MARKER = re.compile(r"^(k?)(\d+)$")


def morae(kana: str) -> list[str]:
    """The morae of a kana reading: a small kana belongs to the one before it (きょう: きょ, う)."""
    out: list[str] = []
    for ch in kana:
        if ch in _SMALL_KANA and out:
            out[-1] += ch
        else:
            out.append(ch)
    return out


def conjugated(rules: Iterable[str]) -> bool:
    """Whether a word with these parts of speech is a verb or an i-adjective."""
    return any(_CONJUGATED.match(rule) for rule in rules)


def pattern(reading: str, position: int, is_conjugated: bool = False) -> str:
    """The pattern of the accent of a word read `reading` (kana), "" when the position doesn't fit it."""
    count = len(morae(reading))
    if position < 0 or (count and position > count):
        return ""
    if position == 0:
        return "heiban"
    if is_conjugated:
        return "kifuku"
    if position == 1:
        return "atamadaka"
    return "odaka" if position == count else "nakadaka"


def marker(position: int, is_conjugated: bool = False) -> str:
    """How a card writes the accent: "2", "k2" for a verb or an i-adjective with a drop."""
    return f"k{position}" if is_conjugated and position > 0 else str(position)


def parse_marker(text: str) -> tuple[int, bool] | None:
    """(position, kifuku) of a marker written on a card, None when it isn't one."""
    match = _MARKER.match(text.strip().lower())
    return (int(match.group(2)), bool(match.group(1))) if match else None


_KANA_WORD = re.compile(r"^[぀-ヿー]+$")


def with_pitch(word_readings: str, text: str) -> str:
    """The word with its furigana (食[た]べる) and its accent in its first brackets (食[た;k2]べる); a word in kana
    only gets brackets of its own (ここ[ここ;0]: a note type that doesn't know the accent shows its reading, not
    "[;0]"). Left as it is when `text` isn't a marker, or the word is neither."""
    parsed = parse_marker(text or "")
    if not parsed or not word_readings:
        return word_readings
    written = marker(*parsed)
    if "]" in word_readings:
        return word_readings.replace("]", f";{written}]", 1)
    if _KANA_WORD.match(word_readings):
        return f"{word_readings}[{word_readings};{written}]"
    return word_readings
