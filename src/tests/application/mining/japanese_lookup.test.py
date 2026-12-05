import json
import zipfile

from miningcat.application.mining import dictionaries, lookup


def make_dictionary(path, title, terms, language="ja"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("index.json", json.dumps({"title": title, "revision": "1", "format": 3}))
        z.writestr("term_bank_1.json", json.dumps(terms, ensure_ascii=False))
    return dictionaries.import_dictionary(path, language)


def term(expression, reading, glossary, tags=""):
    return [expression, reading, tags, "", 0, glossary, 0, ""]


def senses(*texts):
    return [
        {
            "type": "structured-content",
            "content": [
                {"tag": "ol", "content": [{"tag": "li", "content": t} for t in texts]},
                {"tag": "div", "data": {"content": "backlink"}, "content": "Wiktionary"},
            ],
        }
    ]


def found(text):
    return [(e["expression"], e["reading"]) for e in lookup.lookup("ja", text)["entries"]]


# The Japanese Wiktionary defines 食べる under たべる: its 食べる only links there ("→ たべる", "たべるの漢字表記")
WIKTIONARY = [
    term("食べる", "", [["たべる", ["kanji"]]], "non-lemma"),
    term("食べる", "", senses("たべるの漢字表記。")),
    term("たべる", "", senses("食物を口に入れて、かみ、飲み込む。")),
    term("かく", "", senses("文字や絵をしるす。", "爪などでこする。")),
    term("掻く", "かく", senses("爪などでこする。")),
    term("ひ", "", senses("燃えて熱や光を出すもの。")),  # 火's kana entry, read like 日
]


def test_a_japanese_word_is_also_looked_up_by_its_kana_reading(tmp_path):
    make_dictionary(tmp_path / "wiktionary.zip", "Wiktionary", WIKTIONARY)
    # the entry of 食べる, links only, isn't shown: たべる is
    assert found("食べる") == [("たべる", "たべる")]
    # the entry written in kana, not every word read the same: 書く finds かく, not 掻く
    assert found("書く") == [("かく", "かく")]


def test_the_word_as_written_comes_before_its_kana_reading(tmp_path):
    make_dictionary(tmp_path / "wiktionary.zip", "Wiktionary", WIKTIONARY)
    make_dictionary(tmp_path / "jmdict.zip", "JMdict", [term("食べる", "たべる", ["to eat"], "v1")])
    assert found("食べる") == [("食べる", "たべる"), ("たべる", "たべる")]
    # the entry found by the reading says how the word is written (the popup's badge)
    entries = lookup.lookup("ja", "食べる")["entries"]
    assert [e["written"] for e in entries] == [None, "食べる"]
    # and is saved as written, たべる its reading: its card and its status are 食べる's
    assert [(e["form"], e["reading"]) for e in entries] == [("食べる", "たべる"), ("食べる", "たべる")]


def test_a_single_character_isnt_looked_up_by_its_reading(tmp_path):
    # 日 reads ひ, にち, か…: the kana entry ひ is 火's
    make_dictionary(tmp_path / "wiktionary.zip", "Wiktionary", WIKTIONARY)
    assert found("日") == []


def test_an_entry_linking_to_a_word_not_shown_stays(tmp_path):
    # no Italian deinflection: the link of the inflected form is the way to its lemma
    make_dictionary(
        tmp_path / "it.zip",
        "Wiktionary",
        [term("parlo", "", [["parlare", ["first-person singular present"]]], "non-lemma")],
        "it",
    )
    entries = lookup.lookup("it", "parlo")["entries"]
    assert [(e["expression"], e["definitions"][0]["glossary"]) for e in entries] == [
        ("parlo", [["parlare", ["first-person singular present"]]])
    ]
