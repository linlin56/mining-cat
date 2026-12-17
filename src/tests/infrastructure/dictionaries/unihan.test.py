import json
import zipfile

import pytest

from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.infrastructure.dictionaries import word_lists

FILES = {
    "Unihan_Readings.txt": [
        "# a comment",
        "U+5B66\tkDefinition\tlearning, knowledge; school",
        "U+5B66\tkMandarin\txué",
        "U+5B78\tkDefinition\tlearning, knowledge; school",
        "U+5B78\tkMandarin\txué",
        "U+5B78\tkCantonese\thok6",
        "U+5B78\tkHangul\t학:0E",
        "U+5B78\tkJapaneseOn\tGAKU",
        "U+884C\tkMandarin\txíng háng",
        "U+884C\tkHangul\t항:0N 행:0E",
    ],
    "Unihan_IRGSources.txt": ["U+5B78\tkTotalStrokes\t16", "U+5B78\tkIRG_GSource\tG0-5127"],
    "Unihan_Variants.txt": ["U+5B66\tkTraditionalVariant\tU+5B78", "U+5B78\tkSimplifiedVariant\tU+5B66"],
}


@pytest.fixture
def unihan_zip(tmp_path):
    path = tmp_path / "Unihan.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, lines in FILES.items():
            archive.writestr(name, "\n".join(lines) + "\n")
    return path


def characters(path):
    with zipfile.ZipFile(path) as archive:
        index = json.loads(archive.read("index.json"))
        rows = [
            row
            for name in archive.namelist()
            if name.startswith("kanji_bank")
            for row in json.loads(archive.read(name))
        ]
    return index, {row[0]: row for row in rows}


def test_mandarin_characters(unihan_zip, tmp_path):
    target = tmp_path / "out.zip"
    assert word_lists.convert(recommended.get("unihan-zh"), unihan_zip, "zh", target) == target
    index, rows = characters(target)
    assert index["title"] == "Unihan (Mandarin)" and "Unicode" in index["attribution"]
    assert rows["學"] == [
        "學",
        "xué",
        "",
        recommended.UNIHAN_TAG,
        ["learning, knowledge", "school"],
        {"strokes": "16", "simplified": "学"},
    ]
    assert rows["学"][5] == {"traditional": "學"}
    # These are CN's and TW's readings.
    assert rows["行"][1] == "xíng háng"


def test_korean_characters_and_their_hanja_lists(unihan_zip, tmp_path):
    word_lists.convert(recommended.get("unihan-ko"), unihan_zip, "ko", tmp_path / "out.zip")
    _, rows = characters(tmp_path / "out.zip")
    assert set(rows) == {"學", "行"}  # These are the ones with a hangul reading.
    assert rows["學"][1] == "학" and rows["學"][5] == {
        "strokes": "16",
        "hanja": "basic",
    }  # There is no simplified form.
    assert rows["行"][1] == "항 행" and rows["行"][5]["hanja"] == "basic"


def test_japanese_and_cantonese_characters(unihan_zip, tmp_path):
    word_lists.convert(recommended.get("unihan-ja"), unihan_zip, "ja", tmp_path / "ja.zip")
    _, rows = characters(tmp_path / "ja.zip")
    assert set(rows) == {"學"} and rows["學"][1] == ""  # KANJIDIC has the readings in kana.
    word_lists.convert(recommended.get("unihan-yue"), unihan_zip, "yue", tmp_path / "yue.zip")
    _, rows = characters(tmp_path / "yue.zip")
    assert rows["學"][1] == "hok6"


def test_not_unihan(tmp_path):
    path = tmp_path / "Unihan.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("other.txt", "")
    with pytest.raises(DictionaryError, match="couldn't be read"):
        word_lists.convert(recommended.get("unihan-zh"), path, "zh", tmp_path / "out.zip")
