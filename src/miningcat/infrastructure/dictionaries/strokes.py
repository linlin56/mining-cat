"""The stroke orders MiningCat installs in one click (domain/dictionary/recommended.py), read character by character.
They are all in Hanzi Writer's format, with the outlines and the medians of a character's strokes: a JSON line a
character, or a JSON file a character in HanjaMaster's zip."""

import json
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path

from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError

# HanjaMaster keeps the glyphs that differ from the Korean forms in another folder (data/kaiti_alt), which is left out.
_HANJAMASTER_FILE = re.compile(r"[^/]+/data/kaiti/([0-9A-F]{4,6})\.json")


def _strokes(item: dict) -> dict | None:
    """The strokes of a character's JSON, None without any."""
    if not item.get("strokes") or not item.get("medians"):
        return None
    return {"strokes": item["strokes"], "medians": item["medians"]}


def _hanjamaster(path: Path) -> Iterator[tuple[str, dict, float]]:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        for position, name in enumerate(names, 1):
            code_point = _HANJAMASTER_FILE.fullmatch(name)
            if code_point and (drawn := _strokes(json.loads(archive.read(name)))):
                yield chr(int(code_point.group(1), 16)), drawn, position / len(names)


def _hanzi_writer(path: Path) -> Iterator[tuple[str, dict, float]]:
    size = path.stat().st_size or 1
    read = 0
    with path.open("rb") as lines:
        for line in lines:
            read += len(line)
            if not line.strip():
                continue
            item = json.loads(line)
            # A line may hold something else, such as the notice of cantonese-taigi-strokes.
            character = item.get("character")
            if isinstance(character, str) and len(character) == 1 and (drawn := _strokes(item)):
                yield character, drawn, read / size


def characters(source: recommended.RecommendedSource, path: Path) -> Iterator[tuple[str, dict, float]]:
    """(character, its strokes, the part of the file read) of a downloaded stroke order."""
    try:
        yield from _hanjamaster(path) if source.format == recommended.HANJAMASTER else _hanzi_writer(path)
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        raise DictionaryError(f"“{source.title}” couldn't be read: {exc}")
