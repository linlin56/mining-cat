"""Romanized Taigi read by OCR, repaired."""

import re
import unicodedata

from miningcat.domain.text.taigi.romanization import MARK_TONES, NASAL, POJ_DOT, detect, respell

# The Vietnamese OCR model, the richest in marks, reads romanized Taigi with look-alike marks, as measured on hard subs.
# It reads the macron of the 7th tone as a tilde, a breve or a hook above.
# It adds a second Vietnamese mark to the circumflex of the 5th tone, as in ồ.
# It reads POJ's o͘ as ơ, and the vertical line of the 8th tone as a grave, a hook or an acute.
# About a third of the macrons and vertical lines are not seen at all.
# POJ's breve for the 6th tone is out of use, so a breve is a misread macron.
_OCR_MACRONS = "\u0303\u0306\u0309"

_CIRCUMFLEX = "\u0302"

_HORN = "\u031b"

_VERTICAL_LINE = "\u030d"

_OCR_SYLLABLE = re.compile(r"[A-Za-z\u0300-\u036f\u207f]+")


def repair_ocr(text: str) -> str:
    """Romanized Taigi read by OCR, with Tâi-lô / POJ marks for the look-alikes it read: ã -> ā, ồ -> ô, ơ -> o͘, any mark
    on a checked syllable (-p, -t, -k, -h) -> a̍ (only the 8th tone is marked there), and digits read for letters
    (b6 -> bo, 1ang -> lang). The words are then written as usual in their system. A mark the OCR missed stays missing."""
    nfd = unicodedata.normalize("NFD", text)
    if _tone_numbers(nfd):  # Tone numbers mean there is no mark to repair and the digits are not misread letters.
        return text
    not_after_letter = r"(?<![\w\u0300-\u036f])"
    nfd = re.sub(rf"\|(?=[a-z])|{not_after_letter}1(?=[a-z])", "l", nfd)
    nfd = re.sub(
        rf"(?<=[A-Za-z])[06](?![\w\u0300-\u036f])|(?<=[A-Za-z])[06](?=[a-z])|{not_after_letter}[06](?=[a-z])", "o", nfd
    )
    # The OCR reads POJ's nasal mark before a hyphen as a quote or a space, as in chiâ"-chò or Siu -beh.
    marks = "".join(MARK_TONES)
    nfd = re.sub(rf'(?<=[a-z{marks}])["\u201d ](?=-[a-z])', NASAL, nfd)
    nfc = unicodedata.normalize("NFC", _OCR_SYLLABLE.sub(lambda match: _repair_syllable(match.group()), nfd))
    system = detect(nfc)
    return respell(nfc, system) if system in ("tailo", "poj") else nfc


def _tone_numbers(nfd: str) -> bool:
    """Whether the text is written with tone numbers (tsiah8): then its digits aren't misread letters."""
    syllables = re.findall(r"[A-Za-z\u0300-\u036f\u207f]+\d?", nfd)
    return bool(syllables) and sum(syllable[-1].isdigit() for syllable in syllables) * 2 >= len(syllables)


def _repair_syllable(syllable: str) -> str:
    syllable = syllable.replace("o" + _HORN, "o" + POJ_DOT).replace(_HORN, "")
    # Each letter is kept with the list of its combining marks.
    letters: list[list] = []
    for character in syllable:
        if unicodedata.combining(character) and letters:
            letters[-1][1].append(character)
        else:
            letters.append([character, []])
    tone_marks = [
        (index, letter_mark)
        for index, (_, marks) in enumerate(letters)
        for letter_mark in marks
        if letter_mark in MARK_TONES or letter_mark in _OCR_MACRONS
    ]
    if not tone_marks:
        return syllable
    # A circumflex is kept, or else the first mark that is not a breve, because a Vietnamese acute comes with a breve.
    carrier, mark = next(
        ((index, tone_mark) for index, tone_mark in tone_marks if tone_mark == _CIRCUMFLEX), None
    ) or next(((index, tone_mark) for index, tone_mark in tone_marks if tone_mark != "\u0306"), tone_marks[0])
    plain = "".join(letter for letter, _ in letters).lower().replace(NASAL, "")
    if plain[-1:] in ("p", "t", "k", "h"):
        mark = _VERTICAL_LINE
    elif mark in _OCR_MACRONS:
        mark = "\u0304"
    out = []
    for index, (letter, marks) in enumerate(letters):
        # Marks that are not tones, like POJ's dot or the diaeresis of u, stay.
        kept = [
            letter_mark for letter_mark in marks if letter_mark not in MARK_TONES and letter_mark not in _OCR_MACRONS
        ]
        if index == carrier:
            kept.append(mark)
        out.append(letter + "".join(kept))
    return "".join(out)
