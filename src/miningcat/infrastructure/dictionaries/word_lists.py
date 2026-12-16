"""Word lists published in their own formats (spreadsheets, CSV, "word count" text, level lists) made Yomitan
frequency lists: ranked words, each with the label the popup shows (its rank, or its level: "TBCL 3", "N5", "초급").

A level list is ranked by level, the easiest words first, so that MiningCat recommends them first; within a level the
words keep the list's order."""

import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.domain.text.scripts import HAN
from miningcat.infrastructure.dictionaries.yomitan_archive import YomitanArchive
from miningcat.infrastructure.files import xlsx

BANK_SIZE = 10_000


@dataclass(frozen=True)
class ListedWord:
    word: str
    level: int = 0  # 1 the easiest (0: a frequency list, its order alone counts)
    label: str = ""  # shown in the popup instead of the rank
    reading: str = ""


def _ranked(words: list[ListedWord]) -> list[ListedWord]:
    """The words by level, then in the list's order; a word listed twice keeps its first place."""
    ordered = sorted(enumerate(words), key=lambda item: (item[1].level, item[0]))
    seen, result = set(), []
    for _, word in ordered:
        key = (word.word, word.reading)
        if word.word and key not in seen:
            seen.add(key)
            result.append(word)
    return result


def word_counts(path: Path) -> list[ListedWord]:
    """FrequencyWords' "word count" lines, the most frequent first."""
    words = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        parts = line.split()
        if parts and not parts[0].isdigit():
            words.append(ListedWord(parts[0]))
    return words


def ngsl(path: Path) -> list[ListedWord]:
    """NGSL's statistics: "Lemma,SFI Rank,..." rows."""
    rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig", errors="replace"))))
    ranked = []
    for row in rows[1:]:
        if len(row) >= 2 and row[0].strip() and row[1].strip().isdigit():
            ranked.append((int(row[1]), row[0].strip()))
    return [ListedWord(word) for _, word in sorted(ranked)]


_TBCL_LEVEL = re.compile(r"第\s*(\d)\s*(\*?)\s*級")
_TBCL_INDEX = re.compile(r"\d+$")  # 得1, 得2: the homographs' numbers


def tbcl_levels(path: Path) -> list[ListedWord]:
    """TBCL's word list: 序號, 詞語 (爸爸／爸), 等級 (基礎 第1級, 第1*級...), the main sheet only."""
    words = []
    for row in xlsx.rows(path):
        if len(row) < 3 or not (level := _TBCL_LEVEL.search(row[2])):
            continue
        number = int(level.group(1))
        # the level's starred words (第1*級) come after its others
        rank = number * 2 + (1 if level.group(2) else 0)
        for form in re.split(r"[／/]", row[1]):
            form = _TBCL_INDEX.sub("", form.strip())
            if form:
                words.append(ListedWord(form, rank, f"TBCL {number}"))
    return words


def tbcl_frequency(path: Path) -> list[ListedWord]:
    """NAER's 通用詞頻表: 綜合序位 (the overall rank), 詞, then each corpus' figures."""
    ranked = []
    for row in xlsx.rows(path):
        if len(row) >= 2 and row[0].strip().isdigit() and row[1].strip():
            ranked.append((int(row[0]), row[1].strip()))
    return [ListedWord(word) for _, word in sorted(ranked)]


def jlpt_levels(path: Path) -> list[ListedWord]:
    """yomitan-jlpt-vocab: a Yomitan zip whose frequencies are the levels, {"value": -5, "displayValue": "N5"}."""
    words = []
    with YomitanArchive.open(path) as archive:
        for bank in archive.banks("term_meta_bank"):
            for row in archive.rows(bank):
                if not isinstance(row, list) or len(row) < 3 or not isinstance(row[2], dict):
                    continue
                frequency = row[2].get("frequency", row[2])
                label = str(frequency.get("displayValue") or "") if isinstance(frequency, dict) else ""
                level = re.fullmatch(r"N([1-5])", label)
                if level:
                    level_number = int(level.group(1))
                    words.append(
                        ListedWord(str(row[0]), 6 - level_number, f"JLPT N{level_number}", row[2].get("reading") or "")
                    )
    return words


_KOREAN_AFFIX = re.compile(r"[\u3131-\u318e\-~]")
_KRDICT_LEVELS = {"★★★": (1, "초급"), "★★": (2, "중급"), "★": (3, "고급")}


def krdict_levels(path: Path) -> list[ListedWord]:
    """KRDICT's Yomitan zip: the term tags give each word's level (★★★ beginner, ★★ intermediate, ★ advanced).
    The words written in hanja (紹介하다) are listed in hangul, their reading."""
    words = []
    with YomitanArchive.open(path) as archive:
        for bank in archive.banks("term_bank"):
            for row in archive.rows(bank):
                if not isinstance(row, list) or len(row) < 8:
                    continue
                tags = str(row[7] or "").split()
                found = [_KRDICT_LEVELS[tag] for tag in tags if tag in _KRDICT_LEVELS]
                if not found:
                    continue
                word = str(row[0])
                if HAN.search(word):
                    word = str(row[1] or "")
                # not the endings and affixes (ㅁ직하, -스럽다), that are no words to learn
                if word and not HAN.search(word) and not _KOREAN_AFFIX.search(word):
                    level, label = min(found)
                    words.append(ListedWord(word, level, label))
    return words


CONVERTERS = {
    recommended.WORD_COUNTS: word_counts,
    recommended.NGSL: ngsl,
    recommended.TBCL_LEVELS: tbcl_levels,
    recommended.TBCL_FREQUENCY: tbcl_frequency,
    recommended.JLPT_LEVELS: jlpt_levels,
    recommended.KRDICT_LEVELS: krdict_levels,
}


def write_frequency_list(
    source: recommended.RecommendedSource, words: list[ListedWord], language: str, target: Path
) -> None:
    """A Yomitan zip of the words' ranks (1 the first), labelled with their levels when they have some."""
    ranked = _ranked(words)
    if not ranked:
        raise DictionaryError(f"“{source.title}” has no words: its format may have changed.")
    index = {
        "title": source.title,
        "revision": date.today().isoformat(),
        "format": 3,
        "author": "MiningCat",
        "url": source.source_url,
        "description": source.description,
        "attribution": source.attribution or source.license,
        "sourceLanguage": language,
        "frequencyMode": "rank-based",
    }
    rows = []
    for rank, word in enumerate(ranked, start=1):
        frequency = {"value": rank, "displayValue": word.label} if word.label else rank
        data = {"reading": word.reading, "frequency": frequency} if word.reading else frequency
        rows.append([word.word, "freq", data])
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.json", json.dumps(index, ensure_ascii=False))
        for start in range(0, len(rows), BANK_SIZE):
            bank = rows[start : start + BANK_SIZE]
            archive.writestr(f"term_meta_bank_{start // BANK_SIZE + 1}.json", json.dumps(bank, ensure_ascii=False))


def convert(source: recommended.RecommendedSource, downloaded: Path, language: str, target: Path) -> Path:
    """The file to import for a source: the download itself (a Yomitan zip), or the list built from it at `target`."""
    if source.format == recommended.YOMITAN:
        return downloaded
    try:
        words = CONVERTERS[source.format](downloaded)
    except (xlsx.XlsxError, UnicodeDecodeError, zipfile.BadZipFile, ValueError) as exc:
        if isinstance(exc, DictionaryError):
            raise
        raise DictionaryError(f"“{source.title}” couldn't be read: {exc}")
    write_frequency_list(source, words, language, target)
    return target
