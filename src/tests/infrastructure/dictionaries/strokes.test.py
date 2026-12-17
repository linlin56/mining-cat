import gzip
import json

import pytest

from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.infrastructure.dictionaries import strokes

KANJIVG = """<?xml version="1.0" encoding="UTF-8"?>
<kanjivg xmlns:kvg='http://kanjivg.tagaini.net'>
<kanji id="kvg:kanji_05341">
<g id="kvg:05341" kvg:element="十">
  <path id="kvg:05341-s2" d="M2,2"/>
  <path id="kvg:05341-s1" d="M1,1"/>
</g>
</kanji>
<kanji id="kvg:kanji_05341-Kaisho"><g><path id="kvg:05341-Kaisho-s1" d="M9,9"/></g></kanji>
</kanjivg>
"""


def test_hanzi_writer_lines(tmp_path):
    path = tmp_path / "graphics.jsonl"
    lines = [
        {"character": "十", "strokes": ["M 0 0 Z", "M 1 1 Z"], "medians": [[[0, 0]], [[1, 1]]], "radStrokes": [0]},
        {"character": "⿰", "strokes": [], "medians": []},
    ]
    path.write_text("\n".join(json.dumps(line, ensure_ascii=False) for line in lines) + "\n\n", encoding="utf-8")
    found = {character: data for character, data, _ in strokes.characters(recommended.get("strokes-taiwan"), path)}
    assert found == {"十": {"strokes": ["M 0 0 Z", "M 1 1 Z"], "medians": [[[0, 0]], [[1, 1]]]}}


def test_kanjivg_strokes_in_their_order(tmp_path):
    path = tmp_path / "kanjivg.xml.gz"
    path.write_bytes(gzip.compress(KANJIVG.encode()))
    # The variant (Kaisho) is left out, and the strokes are sorted by their numbers.
    ((character, data, read),) = strokes.characters(recommended.get("kanjivg"), path)
    assert (character, data, read) == ("十", {"paths": ["M1,1", "M2,2"]}, 1.0)


def test_not_a_stroke_order(tmp_path):
    path = tmp_path / "kanjivg.xml.gz"
    path.write_bytes(b"not gzip")
    with pytest.raises(DictionaryError, match="couldn't be read"):
        list(strokes.characters(recommended.get("kanjivg"), path))
