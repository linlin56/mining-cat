import json
import zipfile

import pytest

from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.infrastructure.dictionaries import strokes


def test_hanzi_writer_lines(tmp_path):
    path = tmp_path / "graphics.jsonl"
    lines = [
        {"notice": "Arphic Public License"},
        {"character": "十", "strokes": ["M 0 0 Z", "M 1 1 Z"], "medians": [[[0, 0]], [[1, 1]]], "radStrokes": [0]},
        {"character": "⿰", "strokes": [], "medians": []},
    ]
    path.write_text("\n".join(json.dumps(line, ensure_ascii=False) for line in lines) + "\n\n", encoding="utf-8")
    found = {character: data for character, data, _ in strokes.characters(recommended.get("strokes-taiwan"), path)}
    assert found == {"十": {"strokes": ["M 0 0 Z", "M 1 1 Z"], "medians": [[[0, 0]], [[1, 1]]]}}


def test_hanjamaster_has_a_file_for_each_character(tmp_path):
    path = tmp_path / "hanjamaster.zip"
    drawn = {"strokes": ["M 0 0 Z"], "medians": [[[0, 0]]]}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("repository-1/data/kaiti/_index.json", json.dumps(["4ECB"]))
        archive.writestr("repository-1/data/kaiti/4ECB.json", json.dumps({**drawn, "notice": "Arphic"}))
        # This glyph differs from the Korean form.
        archive.writestr("repository-1/data/kaiti_alt/7D39.json", json.dumps(drawn))
    source = recommended.get("strokes-korea-hanjamaster")
    assert {character: data for character, data, _ in strokes.characters(source, path)} == {"介": drawn}
    path.write_bytes(b"not a zip")
    with pytest.raises(DictionaryError, match="couldn't be read"):
        list(strokes.characters(source, path))


def test_not_a_stroke_order(tmp_path):
    path = tmp_path / "graphics.txt"
    path.write_bytes(b"not JSON")
    with pytest.raises(DictionaryError, match="couldn't be read"):
        list(strokes.characters(recommended.get("strokes-japan"), path))
