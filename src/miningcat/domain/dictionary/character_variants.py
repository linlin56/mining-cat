"""What the dictionaries say of a character that is a variant of another one."""

import re

from miningcat.domain.text.scripts import HAN_CHARACTER

_HAN = HAN_CHARACTER.pattern
# CC-CEDICT writes "variant of 裡|里[lǐ]" (traditional, then simplified), and the Taiwanese dictionaries 「裡」的異體字.
_VARIANT = re.compile(rf"\bvariant of ({_HAN})(?:\|({_HAN}))?(?!\||{_HAN})|「({_HAN})」的異體字")


def forms_named(texts: list[str], simplified: bool = False) -> list[str]:
    """The characters that some definitions say a character is a variant of, each once, the `simplified` forms first or last."""
    forms = []
    for traditional, simple, other in (found for text in texts for found in _VARIANT.findall(text)):
        forms += [simple, traditional, other] if simplified else [traditional, simple, other]
    return list(dict.fromkeys(form for form in forms if form))
