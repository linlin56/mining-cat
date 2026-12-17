"""Unicode's Unihan database made a Yomitan character dictionary (a kanji_bank) for one language: each character's
readings in that language, its English meaning, its stroke count and its traditional or simplified forms.

Its readings: Mandarin's pinyin (CN's then TW's when they differ), Cantonese's jyutping, Korean's hangul, and none in
Japanese (Unihan writes them in romaji: KANJIDIC has them in kana). Its entries are tagged "unihan": the popup only
shows their readings and meanings for the characters no other character dictionary has, and always their stroke counts
and forms."""

import zipfile
from datetime import date
from pathlib import Path

from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.infrastructure.dictionaries import yomitan_zip

_FILES = {
    "Unihan_Readings.txt": {
        "kDefinition",
        "kMandarin",
        "kCantonese",
        "kHangul",
        "kJapaneseOn",
        "kJapaneseKun",
    },
    "Unihan_IRGSources.txt": {"kTotalStrokes"},
    "Unihan_Variants.txt": {"kSimplifiedVariant", "kTraditionalVariant"},
}
# The characters of a language: those Unihan gives a reading in it.
_READ_IN = {
    "zh": ("kMandarin",),
    "yue": ("kCantonese",),
    "ko": ("kHangul",),
    "ja": ("kJapaneseOn", "kJapaneseKun"),
}


def _character(code: str) -> str:
    return chr(int(code[2:], 16))


def _fields(archive: zipfile.ZipFile) -> dict[str, dict[str, str]]:
    """{character: {field: value}} of the fields MiningCat uses."""
    fields: dict[str, dict[str, str]] = {}
    for name, wanted in _FILES.items():
        with archive.open(name) as stream:
            for raw in stream:
                line = raw.decode("utf-8").rstrip("\n")
                if not line.startswith("U+"):
                    continue
                code, field, value = line.split("\t", 2)
                if field in wanted:
                    fields.setdefault(_character(code), {})[field] = value
    return fields


def _readings(language: str, info: dict[str, str]) -> list[str]:
    if language == "ko":
        # An entry such as 학:0E is the hangul, then the lists that have it (see _hanja_list).
        return list(dict.fromkeys(reading.split(":")[0] for reading in info.get("kHangul", "").split()))
    if language in ("zh", "yue"):
        return list(dict.fromkeys(info.get(_READ_IN[language][0], "").split()))
    return []


def _hanja_list(info: dict[str, str]) -> str:
    """Korean's lists of hanja: E the 1,800 basic hanja taught at school (漢文敎育用基礎漢字), N those of given names
    (人名用漢字)."""
    sources = "".join(reading.partition(":")[2] for reading in info.get("kHangul", "").split())
    return "basic" if "E" in sources else "names" if "N" in sources else ""


def _forms(field: str, character: str, info: dict[str, str]) -> str:
    return "".join(form for form in (_character(value) for value in info.get(field, "").split()) if form != character)


def rows(fields: dict[str, dict[str, str]], language: str) -> list[list]:
    """kanji_bank rows: [character, readings, "", tags, meanings, stats]."""
    result = []
    for character, info in fields.items():
        if not any(info.get(field) for field in _READ_IN[language]):
            continue
        meanings = [meaning.strip() for meaning in info.get("kDefinition", "").split(";") if meaning.strip()]
        stats = {
            "strokes": info.get("kTotalStrokes", ""),
            "traditional": _forms("kTraditionalVariant", character, info),
            # Hanja are written in their traditional forms.
            "simplified": _forms("kSimplifiedVariant", character, info) if language != "ko" else "",
            "hanja": _hanja_list(info) if language == "ko" else "",
        }
        stats = {key: value for key, value in stats.items() if value}
        result.append([character, " ".join(_readings(language, info)), "", recommended.UNIHAN_TAG, meanings, stats])
    return result


def write_character_dictionary(source: recommended.RecommendedSource, downloaded: Path, language: str, target: Path):
    try:
        with zipfile.ZipFile(downloaded) as archive:
            fields = _fields(archive)
    except (KeyError, ValueError, zipfile.BadZipFile) as exc:
        raise DictionaryError(f"“{source.title}” couldn't be read: {exc}")
    characters = rows(fields, language)
    if not characters:
        raise DictionaryError(f"“{source.title}” has no characters: its format may have changed.")
    index = {
        "title": source.title,
        "revision": date.today().isoformat(),
        "format": 3,
        "author": "Unicode, Inc.",
        "url": source.source_url,
        "description": source.description,
        "attribution": source.attribution,
        "sourceLanguage": language,
    }
    yomitan_zip.write(target, index, "kanji_bank", characters)
