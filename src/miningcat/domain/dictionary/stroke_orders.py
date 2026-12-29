"""The stroke orders each language draws its characters with, by standard (RecommendedSource.stroke_standard)."""

from dataclasses import dataclass

TAIWAN, CHINA, HONG_KONG, TAIGI, JAPAN, KOREA = "taiwan", "china", "hongkong", "taigi", "japan", "korea"
# HanjaMaster has many more hanja than animCJK's Korean file, whose characters were drawn for Korean and come first.
KOREA_HANJAMASTER = "korea-hanjamaster"
# MiningCat offered KanjiVG before animCJK: those who installed it keep its drawings on the character sheets.
KANJIVG = "kanjivg"


@dataclass(frozen=True)
class StrokeOrders:
    """The standards that draw the characters of a language, the first ones first."""

    own: tuple[str, ...]
    # These stand in for the characters the first ones lack, and the writing cards then name them.
    others: tuple[str, ...] = ()
    # The writing cards need one of these, since the other files only complete them.
    required: tuple[str, ...] = ()
    # The character sheets draw with all of them, unless these are given.
    only_sheets: tuple[str, ...] = ()

    @property
    def all(self) -> tuple[str, ...]:
        return self.own + self.others

    @property
    def sheets(self) -> tuple[str, ...]:
        """Those the character sheets draw with, and name next to the drawing."""
        return self.only_sheets or self.all

    @property
    def suggested(self) -> frozenset[str]:
        """Those the guided setup ticks."""
        return frozenset((*self.own, *self.required[:1]))


# The user chooses the standard of Mandarin.
MANDARIN = (TAIWAN, CHINA)
_BY_LANGUAGE = {
    "yue": StrokeOrders((HONG_KONG,), MANDARIN, required=MANDARIN),
    "nan": StrokeOrders((TAIGI, TAIWAN), (CHINA,), required=MANDARIN),
    "ja": StrokeOrders((JAPAN,), required=(JAPAN,), only_sheets=(JAPAN, KANJIVG)),
    "ko": StrokeOrders((KOREA, KOREA_HANJAMASTER), MANDARIN, required=MANDARIN),
}
LANGUAGES = ("zh", *_BY_LANGUAGE)


def languages_drawn_with(standard: str) -> list[str]:
    """The languages that a stroke order draws, since one installed for a language serves the others too."""
    languages = ["zh"] if standard in MANDARIN else []
    return languages + [language for language, orders in _BY_LANGUAGE.items() if standard in orders.sheets]


def of_language(language: str, chosen: str) -> StrokeOrders:
    """The stroke orders of a language, empty for one that is not written with Chinese characters. `chosen`: the
    standard of Mandarin, which no other one replaces on the character sheets."""
    if language == "zh":
        others = tuple(standard for standard in MANDARIN if standard != chosen)
        return StrokeOrders((chosen,), others, required=(chosen,), only_sheets=(chosen,))
    return _BY_LANGUAGE.get(language, StrokeOrders(()))
