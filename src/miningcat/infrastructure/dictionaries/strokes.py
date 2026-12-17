"""The stroke orders MiningCat installs in one click (domain/dictionary/recommended.py), read character by character:
Hanzi Writer's data (Make Me a Hanzi's graphics.txt, taiwan-strokes' graphics.jsonl), a JSON line a character with
its strokes' outlines and medians, and KanjiVG's XML, each kanji's strokes as SVG paths in writing order."""

import gzip
import json
import re
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree

from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError

_KANJIVG_ID = "kvg:kanji_"
_STROKE_NUMBER = re.compile(r"-s(\d+)$")


def _stroke_number(path_id: str) -> int:
    found = _STROKE_NUMBER.search(path_id)
    return int(found.group(1)) if found else 0


def _hanzi_writer(path: Path) -> Iterator[tuple[str, dict, float]]:
    size = path.stat().st_size or 1
    read = 0
    with path.open("rb") as lines:
        for line in lines:
            read += len(line)
            if not line.strip():
                continue
            item = json.loads(line)
            character = item.get("character")
            if isinstance(character, str) and len(character) == 1 and item.get("strokes") and item.get("medians"):
                yield character, {"strokes": item["strokes"], "medians": item["medians"]}, read / size


def _kanjivg(path: Path) -> Iterator[tuple[str, dict, float]]:
    """Each <kanji id="kvg:kanji_05b66"> (its variants, kvg:kanji_05b66-Kaisho, left out): the d of its paths."""
    size = path.stat().st_size or 1
    with path.open("rb") as raw, gzip.GzipFile(fileobj=raw) as stream:
        for _, element in ElementTree.iterparse(stream):
            if element.tag != "kanji":
                continue
            code = element.get("id", "").removeprefix(_KANJIVG_ID)
            # Strokes are sorted by their numbers (kvg:05b66-s1, -s2), since one component's strokes can come between another's.
            numbered = [
                (_stroke_number(path_element.get("id", "")), path_element.get("d"))
                for path_element in element.iter("path")
                if path_element.get("d")
            ]
            paths = [path_data for _, path_data in sorted(numbered, key=lambda item: item[0])]
            if code and "-" not in code and paths:
                yield chr(int(code, 16)), {"paths": paths}, raw.tell() / size
            element.clear()


_READERS = {recommended.HANZI_WRITER: _hanzi_writer, recommended.KANJIVG: _kanjivg}


def characters(source: recommended.RecommendedSource, path: Path) -> Iterator[tuple[str, dict, float]]:
    """(character, its strokes, the part of the file read) of a downloaded stroke order."""
    try:
        yield from _READERS[source.format](path)
    except (ValueError, OSError, EOFError, ElementTree.ParseError) as exc:
        raise DictionaryError(f"“{source.title}” couldn't be read: {exc}")
