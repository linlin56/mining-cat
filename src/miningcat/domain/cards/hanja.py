"""The hanja of a Korean word next to its hangul: 紹介하다 for 소개하다, each hanja read as one syllable."""

import re
from dataclasses import dataclass

from miningcat.domain.text.scripts import CHINESE_CHARACTERS, HAN_CHARACTER, HANGUL

# KRDICT marks the origins whose reading changed or that are only related to the word: 盟誓▽하다, ←bira.
_MARKS = re.compile(r"[▽▼←]")
_HANGUL_ENDING = re.compile(rf"[^{CHINESE_CHARACTERS}/]*$")


@dataclass(frozen=True)
class Segment:
    """A part of a word: its hanja with their hangul (紹介, 소개), or a part that is only in hangul (하다, 하다)."""

    text: str
    hangul: str

    @property
    def is_hanja(self) -> bool:
        return bool(HAN_CHARACTER.match(self.text))


def written_form(origin: str) -> str:
    """The first form a dictionary gives of a word in hanja: 納付하다 for 納付/納附하다, "" without any hanja."""
    # The brackets tell how the language it comes from writes it, as in oden[御田].
    if "[" in origin:
        return ""
    first, *others = _MARKS.sub("", origin).split("/")
    first = first.strip()
    if others:
        # The ending shared by the forms is only written after the last one.
        ending = _HANGUL_ENDING.search(others[-1]).group().strip()
        first += "" if first.endswith(ending) else ending
    return first if HAN_CHARACTER.search(first) else ""


def _aligned(hanja: str, hangul: str) -> bool:
    """Whether both forms have one syllable for each hanja, and the same hangul around them."""
    letters, syllables = hanja.replace(" ", ""), hangul.replace(" ", "")
    return len(letters) == len(syllables) and all(
        HANGUL.match(syllable) if HAN_CHARACTER.match(letter) else letter == syllable
        for letter, syllable in zip(letters, syllables)
    )


def segments(hanja: str, hangul: str) -> list[Segment]:
    """The parts of a word in their order, aligned by position: 紹介하다 and 소개하다 give (紹介, 소개) and (하다, 하다).

    The hangul between two hanja is kept, and so are the spaces of the hangul form, which the hanja form lacks. The word stays whole when both forms don't match."""
    if not _aligned(hanja, hangul):
        return [Segment(hanja, hangul)]
    parts: list[Segment] = []
    letters = iter(hanja.replace(" ", ""))
    for syllable in hangul:
        part = Segment(" ", " ") if syllable == " " else Segment(next(letters), syllable)
        if parts and parts[-1].is_hanja == part.is_hanja:
            parts[-1] = Segment(parts[-1].text + part.text, parts[-1].hangul + part.hangul)
        else:
            parts.append(part)
    return parts


def hanja_field(hanja: str, hangul: str) -> str:
    """The word in hanja with their hangul in brackets, as the cards keep it: 紹介[소개]하다. Without brackets when both
    forms don't match."""
    if not _aligned(hanja, hangul):
        return hanja
    return "".join(f"{part.text}[{part.hangul}]" if part.is_hanja else part.text for part in segments(hanja, hangul))
