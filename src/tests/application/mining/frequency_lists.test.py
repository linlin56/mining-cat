import io
import json
import zipfile

import pytest

from miningcat.application.mining import (
    comprehension,
    dictionaries,
    frequency,
    next_words,
    preferences,
    segmentation,
    words,
)

HEADERS = {"X-MiningCat": "1"}

EN_TERMS = [
    [word, "", "", "", 0, [word], index, ""] for index, word in enumerate(["the", "cat", "dog", "eats", "fish", "a"])
]


@pytest.fixture(autouse=True)
def en_dict(tmp_path):
    path = tmp_path / "en.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("index.json", json.dumps({"title": "Test English", "revision": "1", "format": 3}))
        archive.writestr("term_bank_1.json", json.dumps(EN_TERMS))
    segmentation.clear_cache()
    frequency.clear_cache()
    return dictionaries.import_dictionary(path, "en")


def json_list(tmp_path, items, name="English list.json"):
    path = tmp_path / name
    path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return dictionaries.import_dictionary(path, "en", filename=name)


def known(*expressions, status="known"):
    for expression in expressions:
        words.set_status("en", expression, "", status)


def test_json_list_ranks_words_by_position(tmp_path):
    imported = json_list(tmp_path, ["the", ["cat", ""], "fish", "the", "dog"])
    assert imported["title"] == "English list" and imported["meta_count"] == 4  # The repeated "the" counts once.
    assert frequency.ranks(imported["id"], imported["imported"]) == {"the": 1, "cat": 2, "fish": 3, "dog": 5}
    assert [ref["id"] for ref in frequency.references("en")] == [imported["id"]]


def test_text_list_and_errors(tmp_path):
    path = tmp_path / "top.txt"
    path.write_text("# my list\nthe\t1000\ncat,812\n\nfish\n", encoding="utf-8")
    imported = dictionaries.import_dictionary(path, "en", filename="top.txt")
    assert frequency.ranks(imported["id"], imported["imported"]) == {"the": 1, "cat": 2, "fish": 3}

    empty = tmp_path / "empty.json"
    empty.write_text("[]", encoding="utf-8")
    with pytest.raises(dictionaries.DictionaryError, match="no words"):
        dictionaries.import_dictionary(empty, "en", filename="empty.json")
    with pytest.raises(dictionaries.DictionaryError, match="already imported"):
        dictionaries.import_dictionary(path, "en", filename="top.txt")


def test_occurrence_based_yomitan_list(tmp_path):
    path = tmp_path / "counts.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "index.json",
            json.dumps({"title": "Counts", "revision": "1", "format": 3, "frequencyMode": "occurrence-based"}),
        )
        archive.writestr(
            "term_meta_bank_1.json",
            json.dumps(
                [
                    ["cat", "freq", 50],
                    ["the", "freq", {"value": 900, "displayValue": "900"}],
                    ["dog", "freq", {"reading": "", "frequency": 7}],
                ]
            ),
        )
    imported = dictionaries.import_dictionary(path, "en")
    assert frequency.ranks(imported["id"], imported["imported"]) == {"the": 1, "cat": 2, "dog": 3}


def test_the_limit_grows_with_the_words_known(tmp_path):
    json_list(tmp_path, ["the", "cat", "fish"])
    assert frequency.frontier("en")["limit"] == frequency.LIMIT_BASE
    known("the", "cat")
    known("dog")  # A word not in the list doesn't count.
    known("fish", status="learning")
    result = frequency.frontier("en")
    assert result["known"] == 2 and result["limit"] == frequency.LIMIT_BASE + 2 * frequency.LIMIT_PER_KNOWN_WORD


def test_only_frequent_words_are_recommended(tmp_path, monkeypatch):
    monkeypatch.setattr(frequency, "LIMIT_BASE", 10)
    monkeypatch.setattr(frequency, "LIMIT_PER_KNOWN_WORD", 0)
    json_list(
        tmp_path, ["the", "cat", "eats", "fish"] + [f"w{index}" for index in range(40)] + ["dog"]
    )  # The word dog is number 45.
    known("the", "cat", "eats")
    text = "The cat eats fish. The dog eats the cat."
    result = comprehension.evaluate("en", comprehension.profile("en", [text]))
    assert result["i1"] == 2 and result["recommended"] == 1  # The word dog is too rare for now.
    assert result["frequency"]["limit"] == 10

    colours = segmentation.colour("en", text)
    ranks = {word["headword"]: word["rank"] for word in colours["words"]}
    assert ranks["fish"] == 4 and ranks["dog"] == 45 and colours["frequency"]["limit"] == 10


def test_without_a_list_every_i1_sentence_is_recommended():
    known("the", "cat", "eats")
    result = comprehension.evaluate("en", comprehension.profile("en", ["The cat eats fish. The dog eats the cat."]))
    assert result["recommended"] == result["i1"] == 2 and result["frequency"] is None


def test_choosing_another_list(tmp_path):
    first = json_list(tmp_path, ["cat", "the"], "A.json")
    second = json_list(tmp_path, ["the", "cat"], "B.json")
    assert [ref["id"] for ref in frequency.references("en")] == [
        first["id"]
    ]  # The first list is used until one is chosen.
    frequency.choose("en", [second["id"]])
    assert frequency.Ranker("en").rank("cat") == 2
    dictionaries.update_dictionary(second["id"], enabled=False)  # A disabled list isn't used.
    assert frequency.references("en") == [] and frequency.frontier("en") is None
    with pytest.raises(ValueError):
        frequency.choose("en", [999])


def test_combining_lists(tmp_path):
    first = json_list(tmp_path, ["the", "cat", "fish"], "A.json")
    second = json_list(tmp_path, ["dog", "the", "eats"], "B.json")
    frequency.choose("en", [first["id"], second["id"]])
    ranker = frequency.Ranker("en")
    # The best ranks are the 1 (and 2), dog 1, cat 2, eats 3 and fish 3, with equal averages sorted by spelling.
    assert [ranker.rank(word) for word in ("the", "dog", "cat", "eats", "fish")] == [1, 2, 3, 4, 5]
    assert ranker.frontier["title"] == "A + B" and ranker.frontier["words"] == 5
    known("dog", "fish")
    assert frequency.frontier("en")["known"] == 2


def test_a_deleted_list_is_no_longer_combined(tmp_path):
    first = json_list(tmp_path, ["the", "cat"], "A.json")
    second = json_list(tmp_path, ["dog", "fish"], "B.json")
    frequency.choose("en", [first["id"], second["id"]])
    dictionaries.delete_dictionary(second["id"])
    assert frequency.frontier("en")["dictionaries"] == [{"id": first["id"], "title": "A"}]
    assert frequency.Ranker("en").rank("dog") is None


def test_no_list_chosen(tmp_path):
    json_list(tmp_path, ["the", "cat"])
    frequency.choose("en", [])
    assert frequency.frontier("en") is None and frequency.Ranker("en").frequent("cat")


def test_chinese_ranks_ignore_the_script(tmp_path):
    path = tmp_path / "zh.json"
    path.write_text(json.dumps(["的", "说"], ensure_ascii=False), encoding="utf-8")
    dictionaries.import_dictionary(path, "zh", filename="zh.json")
    assert frequency.Ranker("zh").rank("說") == 2


@pytest.mark.parametrize("learnt, word", [("traditional", "說"), ("simplified", "说"), ("both", "說")])
def test_a_simplified_and_a_traditional_list_combined(tmp_path, learnt, word):
    preferences.set_chinese_script_preference("zh", learnt)
    ids = []
    for name, items in (("Simplified.json", ["说", "的", "话"]), ("Traditional.json", ["說", "的", "話"])):
        path = tmp_path / name
        path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        ids.append(dictionaries.import_dictionary(path, "zh", filename=name)["id"])
    frequency.choose("zh", ids)
    ranker = frequency.Ranker("zh")
    # The words 说 and 說 are one word (#1 in both lists), in the script learnt.
    assert ranker.frontier["words"] == 3 and word in ranker.table
    assert [ranker.rank(expression) for expression in ("說", "说", "的", "話", "话")] == [1, 1, 2, 3, 3]


def test_next_words_are_the_most_frequent_without_a_status(tmp_path):
    assert next_words.next_words("en") == {"frontier": None, "words": []}
    json_list(tmp_path, ["the", "Cat", "Fish", "fish", "eats", "dog"])
    known("the")
    known("cat", status="ignored")  # Words are saved lowercase, so Cat is the same word.
    known("eats", status="learning")
    result = next_words.next_words("en", 5)
    # Fish is looked up and saved once, as the dictionary's fish.
    assert [(word["rank"], word["expression"], word["meaning"]) for word in result["words"]] == [
        (3, "fish", "fish"),
        (6, "dog", "dog"),
    ]
    assert [word["expression"] for word in next_words.next_words("en", 1)["words"]] == ["fish"]
    known("fish")
    assert [word["expression"] for word in next_words.next_words("en")["words"]] == ["dog"]


def test_next_chinese_words_in_the_script_learnt(tmp_path):
    preferences.set_chinese_script_preference("zh", "traditional")
    path = tmp_path / "zh.zip"
    with zipfile.ZipFile(path, "w") as archive:  # This is a Simplified dictionary.
        archive.writestr("index.json", json.dumps({"title": "Simplified", "revision": "1", "format": 3}))
        archive.writestr(
            "term_bank_1.json", json.dumps([["说", "shuō", "", "", 0, ["to speak"], 0, ""]], ensure_ascii=False)
        )
    dictionaries.import_dictionary(path, "zh")
    path = tmp_path / "zh.json"
    path.write_text(json.dumps(["话", "说"], ensure_ascii=False), encoding="utf-8")
    dictionaries.import_dictionary(path, "zh", filename="zh.json")
    words.set_status("zh", "話", "", "known")  # It is known in Traditional, so the list's 话 is the same word.
    result = next_words.next_words("zh")
    assert [(word["expression"], word["meaning"]) for word in result["words"]] == [("說", "to speak")]


def test_lookup_and_settings_api(tmp_path, monkeypatch):
    pytest.importorskip("flask")
    from miningcat.interfaces.web import app as web_app
    from miningcat.interfaces.web.jobs import AppState

    client = web_app.create_app(AppState()).test_client()
    imported = json_list(tmp_path, ["the", "cat"])
    data = client.post("/api/dict/lookup", json={"language": "en", "text": "cat"}, headers=HEADERS).get_json()
    assert data["entries"][0]["frequency_rank"] == 2 and data["frequency"]["dictionaries"] == [
        {"id": imported["id"], "title": "English list"}
    ]

    lists = client.get("/api/frequency/lists?language=en").get_json()
    assert lists["chosen"] == [imported["id"]] and lists["frontier"]["words"] == 2
    assert [(entry["has_terms"], entry["meta_count"]) for entry in lists["lists"]] == [(False, 2)]
    assert client.post("/api/frequency/list", json={"language": "en", "ids": [999]}, headers=HEADERS).status_code == 400
    chosen = client.post("/api/frequency/list", json={"language": "en", "ids": []}, headers=HEADERS).get_json()
    assert chosen["frontier"] is None
    assert client.get("/api/frequency/next?language=en&count=many").status_code == 400

    # A JSON list goes through the same import as dictionaries.
    client.post("/api/profile", json={"language": "en"}, headers=HEADERS)
    upload = {"file": (io.BytesIO((tmp_path / "English list.json").read_bytes()), "Other.json")}
    res = client.post("/api/dict/import", data=upload, headers=HEADERS, content_type="multipart/form-data").get_json()
    assert res["title"] == "Other" and res["language"] == "en"
