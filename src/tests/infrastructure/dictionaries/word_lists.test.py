import io
import json
import urllib.error
import zipfile
from xml.sax.saxutils import escape

import pytest

from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.infrastructure.dictionaries import remote, word_lists
from miningcat.infrastructure.files import xlsx

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def make_xlsx(path, rows, shared=True):
    """A workbook of one sheet: the strings shared (as Excel writes them) or inline, numbers as numbers."""
    strings, cells_xml = [], []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            if value is None:
                continue
            ref = f"{chr(ord('A') + c)}{r}"
            if isinstance(value, int):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            elif shared:
                strings.append(value)
                cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        cells_xml.append(f'<row r="{r}">{"".join(cells)}</row>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{MAIN}" xmlns:r="{RELS}"><sheets><sheet name="list" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        z.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{MAIN}"><sheetData>{"".join(cells_xml)}</sheetData></worksheet>',
        )
        if shared:
            items = "".join(f"<si><t>{escape(s)}</t></si>" for s in strings)
            z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{MAIN}">{items}</sst>')
    return path


def make_yomitan(path, banks: dict):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("index.json", json.dumps({"title": "Test", "revision": "1", "format": 3}))
        for name, rows in banks.items():
            z.writestr(name, json.dumps(rows, ensure_ascii=False))
    return path


def words_of(words):
    return [(w.word, w.label) for w in word_lists._ranked(words)]


def test_xlsx_rows(tmp_path):
    rows = [["序號", "詞語"], [1, "愛", None, "end"]]
    for shared in (True, False):
        path = make_xlsx(tmp_path / f"{shared}.xlsx", rows, shared)
        assert list(xlsx.rows(path)) == [["序號", "詞語"], ["1", "愛", "", "end"]]
    with pytest.raises(xlsx.XlsxError):
        list(xlsx.rows(tmp_path / "True.xlsx", sheet=1))
    with zipfile.ZipFile(tmp_path / "True.xlsx", "a") as z:  # a shared string out of range
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{MAIN}"></sst>')
    with pytest.raises(xlsx.XlsxError):
        list(xlsx.rows(tmp_path / "True.xlsx"))
    (tmp_path / "bad.xlsx").write_text("not a zip")
    with pytest.raises(xlsx.XlsxError):
        list(xlsx.rows(tmp_path / "bad.xlsx"))


def test_tbcl_levels_rank_the_easy_words_first(tmp_path):
    path = make_xlsx(
        tmp_path / "tbcl.xlsx",
        [
            ["序號", "詞語", "等級", "注音", "漢語拼音"],
            [1, "厚顏無恥", "精熟 第7級", "", ""],
            [2, "爸爸／爸", "基礎 第1級", "", ""],
            [3, "面", "基礎 第1*級", "", ""],
            [4, "得1", "基礎 第1級", "", ""],
            [5, "得2", "基礎 第2級", "", ""],
        ],
    )
    assert words_of(word_lists.tbcl_levels(path)) == [
        ("爸爸", "TBCL 1"),
        ("爸", "TBCL 1"),
        ("得", "TBCL 1"),  # 得2 is the same word for the ranks: its first place counts
        ("面", "TBCL 1"),  # the level's starred words after its others
        ("厚顏無恥", "TBCL 7"),
    ]


def test_tbcl_frequency_and_ngsl_and_word_counts(tmp_path):
    path = make_xlsx(tmp_path / "freq.xlsx", [["綜合\n序位", "詞"], [2, "是"], [1, "的"], ["", "空"]])
    assert words_of(word_lists.tbcl_frequency(path)) == [("的", ""), ("是", "")]

    csv = tmp_path / "ngsl.csv"
    csv.write_text("Lemma,SFI Rank,SFI\nbe,2,86.8\nthe,1,87.8\n,3,1\n", encoding="utf-8")
    assert words_of(word_lists.ngsl(csv)) == [("the", ""), ("be", "")]

    counts = tmp_path / "fr_50k.txt"
    counts.write_text("de 8435682\nje 8308698\n\n12 5\n", encoding="utf-8")
    assert words_of(word_lists.word_counts(counts)) == [("de", ""), ("je", "")]


def test_jlpt_levels_put_n5_first(tmp_path):
    def row(word, reading, level):
        return [word, "freq", {"reading": reading, "frequency": {"value": -level, "displayValue": f"N{level}"}}]

    path = make_yomitan(
        tmp_path / "jlpt.zip",
        {
            "term_meta_bank_1.json": [
                row("相", "あい", 1),
                row("会う", "あう", 5),
                ["x", "freq", 3],
                row("青", "あお", 5),
            ]
        },
    )
    words = word_lists._ranked(word_lists.jlpt_levels(path))
    assert [(w.word, w.reading, w.label) for w in words] == [
        ("会う", "あう", "JLPT N5"),
        ("青", "あお", "JLPT N5"),
        ("相", "あい", "JLPT N1"),
    ]


def test_krdict_levels_in_hangul(tmp_path):
    def term(word, reading, tags):
        return [word, reading, "Noun", "", 0, ["…"], 1, tags]

    path = make_yomitan(
        tmp_path / "krdict.zip",
        {
            "term_bank_1.json": [
                term("궁전", "", "★"),
                term("紹介하다", "소개하다", "★★"),
                term("가게", "", "★★★"),
                term("ㅁ직하", "", "★"),  # an ending
                term("맨-", "", "★★★"),  # a prefix
                term("없음", "", ""),  # no level
                ["short"],
            ]
        },
    )
    assert words_of(word_lists.krdict_levels(path)) == [("가게", "초급"), ("소개하다", "중급"), ("궁전", "고급")]


def test_convert_writes_a_yomitan_frequency_list(tmp_path):
    source = recommended.get("tbcl-levels")
    downloaded = make_xlsx(
        tmp_path / "download", [["序號", "詞語", "等級"], [1, "愛", "基礎 第1級"], [2, "八", "基礎 第2級"]]
    )
    target = word_lists.convert(source, downloaded, "zh", tmp_path / "list.zip")
    with zipfile.ZipFile(target) as z:
        index = json.loads(z.read("index.json"))
        bank = json.loads(z.read("term_meta_bank_1.json"))
    assert index["title"] == source.title and index["sourceLanguage"] == "zh" and "NAER" in index["attribution"]
    assert bank == [
        ["愛", "freq", {"value": 1, "displayValue": "TBCL 1"}],
        ["八", "freq", {"value": 2, "displayValue": "TBCL 2"}],
    ]

    # a Yomitan zip is imported as it is
    assert word_lists.convert(recommended.get("jitendex"), downloaded, "ja", tmp_path / "x.zip") == downloaded

    with pytest.raises(DictionaryError, match="no words"):
        word_lists.convert(source, make_xlsx(tmp_path / "empty", [["序號"]]), "zh", tmp_path / "e.zip")
    (tmp_path / "broken").write_text("not a workbook")
    with pytest.raises(DictionaryError, match="couldn't be read"):
        word_lists.convert(source, tmp_path / "broken", "zh", tmp_path / "b.zip")


def test_resolve_download_addresses(monkeypatch):
    answers = {
        "https://example.org/index.json": json.dumps({"downloadUrl": "https://example.org/dict.zip"}),
        "https://example.org/empty.json": json.dumps({}),
        remote.GITHUB_API.format("me/dicts"): json.dumps(
            {
                "assets": [
                    {"name": "README", "browser_download_url": "x"},
                    {"name": "KO-EN.1.zip", "browser_download_url": "y"},
                ]
            }
        ),
    }
    monkeypatch.setattr(remote.http, "get", lambda url, timeout=8: answers[url].encode())
    Download = recommended.Download
    assert remote.resolve(Download(url="https://example.org/a.zip")) == "https://example.org/a.zip"
    assert remote.resolve(Download(index_url="https://example.org/index.json")) == "https://example.org/dict.zip"
    assert remote.resolve(Download(github=("me/dicts", r"^KO-EN\.\d+\.zip$"))) == "y"
    answers["https://example.org/html"] = "<html>"
    answers[remote.GITHUB_API.format("limited/dicts")] = json.dumps({"message": "API rate limit exceeded"})
    with pytest.raises(DictionaryError, match="rate limit"):
        remote.resolve(Download(github=("limited/dicts", "x")))

    def refused(url, timeout=8):
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, io.BytesIO(b'{"message": "API rate limit exceeded"}'))

    monkeypatch.setattr(remote.http, "get", refused)
    with pytest.raises(DictionaryError, match="403 \\(API rate limit exceeded\\)"):
        remote.resolve(Download(github=("me/dicts", "x")))
    monkeypatch.setattr(remote.http, "get", lambda url, timeout=8: answers[url].encode())
    for missing in (
        Download(index_url="https://example.org/html"),
        Download(index_url="https://example.org/empty.json"),
        Download(github=("me/dicts", r"^nothing$")),
        Download(),
    ):
        with pytest.raises(DictionaryError):
            remote.resolve(missing)
