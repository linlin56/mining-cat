import re
import unicodedata

# A sentence ends at a line break, or at final punctuation followed by its closing quotes or brackets.
_SENTENCE_END = re.compile(r"(?:[。！？!?…]+|\.+(?=\s|$))[」』）)】〉》”’\"']*|\n")

# The abbreviations are the ones of static/components/sentences.js, which cuts the same sentences in the pages.
# These abbreviations come before a name or another word, so their period never ends a sentence.
ABBREVIATIONS = frozenset(
    (
        "M Mr Mrs Ms Dr Prof Mt Lt Sgt Capt Rev Hon Gov MM Mgr Mlle Mme Sr Sra Srta Dra Sig Dott Avv Hr "
        "Hrn Fr bzw vgl evtl ggf inkl zzgl vs cf dhr mevr bijv dr ul św np tzw tzv např "
        "ул вул ім ThS TS TP"
    ).split()
)
# These can end a sentence, so what follows tells: a small letter goes on with the same sentence.
FINAL_ABBREVIATIONS = frozenset(
    "etc usw prof approx U.S U.K U.N E.U D.C L.A N.Y Jr Inc Ltd Co Corp al ecc enz itd itp atd apod a.m p.m т.д т.п др пр".split()
)
# These are ordinary words too, or end a sentence, except before a number.
NUMBER_ABBREVIATIONS = frozenset(
    (
        "ca No Nos no nos Nr nr vol Vol chap Chap ch Ch p pp art Art fig Fig cap Cap pág págs str núm núms S Abb Bd"
    ).split()
)

# The word before a period, after its opening quotes and brackets (an apostrophe inside the word is a part of it).
_LAST_WORD = re.compile(r"(?:^|(?<=\s))[«“‘\"'(\[¿¡„「『（]*(\S*)\Z")
_CHARS_BEFORE = 40
_ELLIPSIS = re.compile(r"(?:…+|\.{2,})[」』）)】〉》”’\"']*")
_LETTER = "[A-Za-zА-ЯЁІЇЄҐа-яёіїєґ]"
# Initials and abbreviations of several parts, spaced or not: "J. K", "z.B", "p. ex".
_PARTS = re.compile(rf"(?:^|(?<=[\s«“‘\"'(\[]))((?:{_LETTER}\.[^\S\n]?)+(?:{_LETTER}|ex|Chr))\Z")
# The next part of one of them: "z. B.", "p. ex.".
_NEXT_PART = re.compile(rf"[^\S\n]*(?:{_LETTER}|ex|Chr)\.")
_WORD_BEFORE = re.compile(r"(\S+)[^\S\n]+\S+\Z")
_NEXT_CHARACTER = re.compile(r"[^\S\n]*(\S)")


def _goes_on(text: str, end: re.Match) -> bool:
    """Whether the sentence goes on after its period or ellipsis: "Mr. Smith", "z. B.", "Well... maybe"."""
    following = _NEXT_CHARACTER.match(text, end.end())
    if following is None:
        return False
    small_letter = unicodedata.category(following[1]) == "Ll"
    if _ELLIPSIS.fullmatch(end[0]):
        return small_letter
    if end[0] != ".":
        return False
    before = text[max(0, end.start() - _CHARS_BEFORE) : end.start()]
    parts = _PARTS.search(before)
    word = re.sub(r"\s", "", parts[1]) if parts else _LAST_WORD.search(before)[1]
    if word in ABBREVIATIONS:
        return True
    if word in NUMBER_ABBREVIATIONS and following[1] in "0123456789":
        return True
    if word in FINAL_ABBREVIATIONS:
        return small_letter
    if parts or _is_initial(before, word):
        return True
    return len(word) == 1 and _NEXT_PART.match(text, end.end()) is not None


def _is_initial(before: str, word: str) -> bool:
    """Whether the word is "St" before a saint's name, or the initial of a name: a letter alone also ends sentences
    ("plan B.", "il y en a."), so an initial starts the text or follows a capital ("George W. Bush")."""
    previous = _WORD_BEFORE.search(before)
    after_capital = previous is not None and unicodedata.category(previous[1][0]) == "Lu"
    if word == "St":
        # A street's name comes before its "St.".
        return not after_capital
    if len(word) != 1 or unicodedata.category(word) != "Lu" or word in "IЯ":
        return False
    return previous is None or after_capital


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of each sentence of `text`, surrounding spaces excluded."""
    spans, start = [], 0
    for match in _SENTENCE_END.finditer(text):
        if _goes_on(text, match):
            continue
        _add_span(spans, text, start, match.end())
        start = match.end()
    _add_span(spans, text, start, len(text))
    return spans


def sentence_around(before: str, word: str, after: str) -> str:
    """The sentence (or sentences) holding `word`, from the text around it: what an e-reader gives of a word looked up."""
    text = before + word + after
    start, end = len(before), len(before) + max(len(word), 1)
    spans = [
        (span_start, span_end) for span_start, span_end in sentence_spans(text) if span_start < end and span_end > start
    ]
    if not spans:
        return word.strip()
    return text[spans[0][0] : spans[-1][1]]


def _add_span(spans: list, text: str, start: int, end: int) -> None:
    piece = text[start:end]
    stripped = piece.strip()
    if stripped:
        start += len(piece) - len(piece.lstrip())
        spans.append((start, start + len(stripped)))


# A period only ends a sentence before a space or the end of the text, so that 3.5 is not cut.
_SPLIT_END = re.compile(r"(?:[。？！?!…]+|\.+(?=[\s」』”’\"')）]|$))[」』”’\"')）]*")
_CLAUSE = re.compile(r"[^，,、；;：:]*(?:[，,、；;：:]+|$)")


def split_sentences(text: str, max_chars: int = 80) -> list[str]:
    """The sentences of a text, for engines working sentence by sentence (speech alignment and synthesis): cut after
    the sentence-final punctuation and at line breaks, and a sentence longer than max_chars after its commas."""
    sentences = []
    for line in text.splitlines():
        ends = [match.end() for match in _SPLIT_END.finditer(line) if not _goes_on(line, match)]
        for start, end in zip([0, *ends], [*ends, len(line)]):
            sentence = line[start:end].strip()
            if not sentence:
                continue
            if len(sentence) <= max_chars:
                sentences.append(sentence)
                continue
            part = ""
            for clause in _CLAUSE.findall(sentence):
                if part and len(part) + len(clause) > max_chars:
                    sentences.append(part.strip())
                    part = ""
                part += clause
            if part.strip():
                sentences.append(part.strip())
    return sentences
