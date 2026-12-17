"""Names replaced in the lines of a game: its characters' names by a pronoun, so that the cards teach the language, not the names.

Each game has its own (its profile's).
"""

import re

# These common pronouns are only offered to save time, and the user can replace a name with anything.
PRONOUNS: dict[str, tuple[str, ...]] = {
    "mandarin_tw": ("我", "你", "妳", "他", "她", "它"),
    "mandarin_cn": ("我", "你", "他", "她", "它"),
    "cantonese_hk": ("我", "你", "佢"),
    "taigi": ("我", "你", "伊", "goá", "lí", "i"),
    "japanese": ("私", "あなた", "彼", "彼女"),
    "korean": ("나", "저", "너", "당신", "그"),
    "vietnamese": ("tôi", "bạn", "anh ấy", "cô ấy", "nó"),
    "russian": ("я", "ты", "он", "она", "оно"),
    "english_us": ("I", "you", "he", "she", "it"),
    "english_uk": ("I", "you", "he", "she", "it"),
    "french": ("je", "tu", "il", "elle"),
    "german": ("ich", "du", "er", "sie", "es"),
    "italian": ("io", "tu", "lui", "lei"),
    "spanish": ("yo", "tú", "él", "ella"),
    "portuguese": ("eu", "tu", "você", "ele", "ela"),
    "polish": ("ja", "ty", "on", "ona", "ono"),
    "czech": ("já", "ty", "on", "ona", "ono"),
    "dutch": ("ik", "jij", "hij", "zij", "het"),
    "ukrainian": ("я", "ти", "він", "вона", "воно"),
}

# A name in a script written with spaces is only replaced as a whole word, so that Ann does not match inside Anna.
# A name in Chinese characters or kana is replaced wherever it is, since these scripts have no spaces.
_SPACED_LETTERS = r"A-Za-z\u00C0-\u024F\u0300-\u036F\u0370-\u04FF\u1E00-\u1EFF"
_SPACED_LETTER = re.compile(f"[{_SPACED_LETTERS}]")
# A pronoun at the start of a line or a sentence, after any opening quotes, takes a capital letter like the name did.
_SENTENCE_START = re.compile(r"(?:^|[.!?…][»”\"’)]*\s+)[«“\"‘(¿¡\s]*$")


def cleaned(pairs) -> dict[str, str]:
    """The replacements of `pairs` ([{"name", "replacement"}], as the GUI sends them), without the ones with no name or nothing to replace it with.

    A name removed without a replacement would leave its comma or its space behind, on the cards.
    """
    replacements = {}
    for pair in pairs if isinstance(pairs, list) else []:
        if not isinstance(pair, dict):
            continue
        name = " ".join(str(pair.get("name") or "").split())
        replacement = str(pair.get("replacement") or "").strip()
        if name and replacement:
            replacements[name] = replacement
    return replacements


def _pattern(name: str) -> str:
    before = f"(?<![{_SPACED_LETTERS}])" if _SPACED_LETTER.match(name[0]) else ""
    after = f"(?![{_SPACED_LETTERS}])" if _SPACED_LETTER.match(name[-1]) else ""
    return before + re.escape(name) + after


def _replacement(match: re.Match, replacements: dict[str, str]) -> str:
    name, replacement = match.group(0), replacements[match.group(0)]
    starts_sentence = _SENTENCE_START.search(match.string[: match.start()]) is not None
    if replacement[:1].islower() and name[:1].isupper() and starts_sentence:
        return replacement[0].upper() + replacement[1:]
    return replacement


def replace_names(text: str, replacements: dict[str, str]) -> str:
    """`text` with each name replaced. The longest names first, when one is the beginning of another."""
    if not text or not replacements:
        return text
    names = sorted(replacements, key=len, reverse=True)
    pattern = re.compile("|".join(_pattern(name) for name in names))
    return pattern.sub(lambda match: _replacement(match, replacements), text)
