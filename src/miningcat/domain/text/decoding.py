"""Decoding the text files that don't tell their encoding."""

import re
from dataclasses import dataclass
from itertools import islice

# A text is judged on that many of its characters beyond ASCII, wherever they are: the first pages may have none.
_SAMPLE_CHARS = 20_000
_KANA = re.compile(r"[\u3040-\u30ff\uff61-\uff9f]")
_BEYOND_ASCII = re.compile(r"[^\x00-\x7f]")

# These are among the most frequent characters of Chinese (both scripts, Cantonese included) and Japanese texts.
_COMMON_HAN = frozenset(
    "的一是不了人我在有他這这中大來来上國国個个到說说們们為为子和你地出道也時时年得就那要下以生會会自著着去之過过家學学對对可"
    "她里裡裏後后小麼么心多天而能好都然沒没日於于起還还發发成事只作當当想看文無无開开手十用主行方又如前所本見见經经頭头面"
    "公同三已老從从動动兩两長长知把間间分樣样今明因點点話话很再問问回高現现什真些情意但身實实吧媽妈被車车聽听水吃走給给"
    "嘅係唔咗佢喺哋啲咁睇冇嚟話日本語言私彼女何気思者度場合入気食物行見書東京先生車店員"
)
# These are among the most frequent syllables of Korean texts.
_COMMON_HANGUL = frozenset(
    "이다는을를의에가고지하한기사리도로나어은들자해서그대아인게있것시니부정스안여보수구일장주라만면제상으요거무소마오전우과와"
    "내생저너말일없았었했습입합됩니까세러모든때더신난할될갈볼중연원학교성문화물동방경적조선국관람미비위유"
)

_CYRILLIC = "абвгдеёжзийклмнопрстуфхцчшщъыьэюяіїєґ"
# Each language using the Latin alphabet has letters of its own beyond a to z.
_LATIN_LETTERS = {
    "fr": "àâæçéèêëîïôœùûüÿ",
    "de": "äöüß",
    "es": "áéíñóúü¿¡ªº",
    "pt": "áâãàçéêíóôõúüªº",
    "it": "àèéìíîòóùú",
    "nl": "áèéëïíóöúü",
    "en": "éèêëïöçàâñ",
    # Danish and Norwegian, then Swedish and Finnish: books are read in them although they aren't study languages.
    "da": "æøåéóòô",
    "sv": "åäöé",
    "pl": "ąćęłńóśźż",
    "cs": "áčďéěíňóřšťúůýž",
}

# These signs are used by every language, so they say little about the encoding (U+2014 is the em dash).
_NEUTRAL_SIGNS = frozenset("“”‘’„‚«»‹›–\u2014…·•°€£©®™№§\u00a0\u00ad")
_NEUTRAL_VALUE = 0.5
_FREQUENT, _USUAL, _RARE = 1.0, 0.6, 0.1
_CAPITAL_AFTER_CAPITAL = 0.4
# The hint decides between close scores, and never against clearly better evidence.
_HINT_BONUS = 0.1


@dataclass(frozen=True)
class _Encoding:
    name: str
    # The study languages written with it.
    languages: tuple[str, ...]
    # The first bytes of its everyday characters, for the encodings that sort the rare ones apart.
    usual_lead_bytes: range = range(0)


# The first encoding wins when two of them score the same.
_ENCODINGS = (
    _Encoding("big5", ("zh", "yue"), range(0xA4, 0xC7)),
    _Encoding("gb18030", ("zh", "yue"), range(0xB0, 0xD8)),
    _Encoding("shift_jis", ("ja",), range(0x88, 0x98)),
    _Encoding("euc-kr", ("ko",)),
    _Encoding("cp1252", ("fr", "de", "es", "pt", "it", "nl", "en", "da", "sv")),
    _Encoding("cp1250", ("pl", "cs")),
    _Encoding("cp1251", ("ru", "uk")),
)


def decode_text(data: bytes, language: str | None = None) -> str:
    """The text of a file in UTF-8 (with or without BOM), UTF-16, or a legacy CJK, Cyrillic or Latin encoding.
    `language`: the study language the text is probably in, which only helps when several encodings are plausible."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    # Several legacy encodings accept the same bytes, so the strict decoding that looks most like a real text wins.
    best, best_score = None, -1.0
    for encoding in _ENCODINGS:
        try:
            text = data.decode(encoding.name)
        except UnicodeDecodeError:
            continue
        score = _plausibility(_beyond_ascii(text), encoding, language)
        if score > best_score:
            best, best_score = text, score
    return best if best is not None else data.decode("utf-8", errors="replace")


def _plausibility(sample: list[tuple[str, str, str]], encoding: _Encoding, hint: str | None) -> float:
    """How much a decoded text (`sample`: see _beyond_ascii) looks like one of the encoding's languages, from 0 to 1
    (more with the hint's bonus)."""
    if encoding.name in ("cp1252", "cp1250"):
        # The letters must all suit one language: a mix of French and Czech letters is a sign of a wrong decoding.
        return max(
            _mean([_letter_value(before, character, _LATIN_LETTERS[language]) for before, character, _ in sample])
            + (_HINT_BONUS if language == hint else 0.0)
            for language in encoding.languages
        )
    values = []
    for before, character, after in sample:
        # A word mixing the Latin alphabet with another script is a sign of a wrong decoding.
        if _is_ascii_letter(before) or _is_ascii_letter(after):
            values.append(0.0)
        elif encoding.name == "cp1251":
            values.append(_letter_value(before, character, _CYRILLIC))
        else:
            values.append(_cjk_value(before, character, after, encoding))
    return _mean(values) + (_HINT_BONUS if hint in encoding.languages else 0.0)


def _mean(values: list[float]) -> float:
    return sum(values) / max(1, len(values))


def _beyond_ascii(text: str) -> list[tuple[str, str, str]]:
    """(character before, character, character after) of the characters that aren't ASCII: the others are the same in
    every encoding."""
    return [
        (text[match.start() - 1 : match.start()], match.group(), text[match.end() : match.end() + 1])
        for match in islice(_BEYOND_ASCII.finditer(text), _SAMPLE_CHARS)
    ]


def _is_ascii_letter(character: str) -> bool:
    return character.isascii() and character.isalpha()


def _letter_value(before: str, character: str, letters: str) -> float:
    if character in _NEUTRAL_SIGNS:
        return _NEUTRAL_VALUE
    if character.lower() not in letters:
        return 0.0
    # Chinese or Korean bytes decode as capitals in the middle of the words.
    if character.isupper() and before.islower():
        return 0.0
    if character.isupper() and before.isupper():
        return _CAPITAL_AFTER_CAPITAL
    return _FREQUENT


def _cjk_value(before: str, character: str, after: str, encoding: _Encoding) -> float:
    if character in _NEUTRAL_SIGNS:
        return _NEUTRAL_VALUE
    if "\u3000" <= character <= "\u303f" or "\uff01" <= character <= "\uff5e":  # CJK punctuation and fullwidth forms.
        return _USUAL
    if "\u3040" <= character <= "\u30ff":  # Kana.
        return _FREQUENT if encoding.name == "shift_jis" else _RARE
    if "\uff61" <= character <= "\uff9f":  # Half-width katakana.
        # The bytes of « and » are also two of them, but quotes stand alone where Japanese letters follow each other.
        in_a_word = _KANA.search(before + after) is not None
        return _USUAL if in_a_word and encoding.name == "shift_jis" else _RARE
    if "\uac00" <= character <= "\ud7a3":  # Hangul.
        return _FREQUENT if character in _COMMON_HANGUL else _USUAL
    if "\u4e00" <= character <= "\u9fff":  # Han characters.
        if character in _COMMON_HAN:
            return _FREQUENT if encoding.usual_lead_bytes else _RARE
        return _USUAL if character.encode(encoding.name)[0] in encoding.usual_lead_bytes else _RARE
    return 0.0
