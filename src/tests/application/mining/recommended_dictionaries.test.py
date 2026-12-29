import json
import shutil
import time
import zipfile

import pytest

from miningcat.application.mining import dictionaries, frequency, preferences
from miningcat.application.mining.dictionaries import recommended
from miningcat.domain.dictionary import recommended as catalog
from miningcat.domain.words.status import WordError
from miningcat.infrastructure.dictionaries import remote

HEADERS = {"X-MiningCat": "1"}


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    """The files the sources would download, by source id: never the network."""
    files = {}

    def fetch(download, target, progress=None):
        for source_id, path in files.items():
            if catalog.get(source_id).download == download:
                if progress:
                    progress(5, 10)
                    progress(10, 0)
                shutil.copy(path, target)
                return
        raise AssertionError("no such download")

    monkeypatch.setattr(remote, "fetch", fetch)
    return files


def yomitan(path, title, terms=(), meta=()):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("index.json", json.dumps({"title": title, "revision": "1", "format": 3}))
        if terms:
            archive.writestr("term_bank_1.json", json.dumps(list(terms), ensure_ascii=False))
        if meta:
            archive.writestr("term_meta_bank_1.json", json.dumps(list(meta), ensure_ascii=False))
    return path


def test_install_a_dictionary_and_a_list(tmp_path, downloads):
    downloads["cc-cedict"] = yomitan(tmp_path / "cedict.zip", "CC-CEDICT", [["愛", "ài", "", "", 0, ["love"], 1, ""]])
    words = tmp_path / "ko_50k.txt"
    words.write_text("내가 39801\n그 35563\n", encoding="utf-8")
    downloads["frequency-words-ko"] = words

    steps = []
    installed = recommended.install("cc-cedict", "zh", lambda fraction, message: steps.append((fraction, message)))
    assert installed["title"] == "CC-CEDICT" and installed["language"] == "zh" and installed["term_count"] == 1
    assert steps[0] == (0.25, "Downloading… 0.0 / 0.0 MB") and steps[-1][0] == 1.0
    assert [source["installed"] for source in recommended.sources("zh") if source["id"] == "cc-cedict"] == [True]
    with pytest.raises(dictionaries.DictionaryError, match="already installed"):
        recommended.install("cc-cedict", "zh", lambda *_: None)

    # A list is added to the lists the recommendations combine.
    frequency.choose("ko", [])
    listed = recommended.install("frequency-words-ko", "ko", lambda *_: None)
    assert listed["title"] == "Korean subtitle frequencies" and listed["meta_count"] == 2
    assert [ref["id"] for ref in frequency.references("ko")] == [listed["id"]]
    assert frequency.ranks(listed["id"], listed["imported"]) == {"내가": 1, "그": 2}

    # Once deleted it can be installed again, even when another dictionary took its id, since SQLite reuses it.
    dictionaries.delete_dictionary(installed["id"])
    dictionaries.delete_dictionary(listed["id"])
    assert not next(source for source in recommended.sources("zh") if source["id"] == "cc-cedict")["installed"]
    other = dictionaries.import_dictionary(
        yomitan(tmp_path / "other.zip", "Other", [["好", "hǎo", "", "", 0, ["good"], 1, ""]]), "zh"
    )
    assert other["id"] == installed["id"]
    assert not next(source for source in recommended.sources("zh") if source["id"] == "cc-cedict")["installed"]

    with pytest.raises(dictionaries.DictionaryError, match="Unknown"):
        recommended.install("cc-cedict", "ja", lambda *_: None)


def test_sources_imported_by_hand_are_installed(tmp_path):
    path = tmp_path / "zhuyin.zip"
    with zipfile.ZipFile(path, "w") as archive:
        index = {"title": "CC-CEDICT Zhuyin [2026-10-04]", "revision": "2026-10-04", "format": 3}
        archive.writestr("index.json", json.dumps(index))
        archive.writestr(
            "term_bank_1.json", json.dumps([["愛", "ㄞˋ", "", "", 0, ["love"], 1, ""]], ensure_ascii=False)
        )
    dictionaries.import_dictionary(path, "zh")
    installed = {source["id"] for source in recommended.sources("zh") if source["installed"]}
    assert installed == {"cc-cedict-zhuyin"}  # It is not the pinyin CC-CEDICT, titled "CC-CEDICT".
    assert not any(source["installed"] for source in recommended.sources("yue"))
    # Installing it again would import a second copy.
    with pytest.raises(dictionaries.DictionaryError, match="already installed"):
        recommended.install("cc-cedict-zhuyin", "zh", lambda *_: None)


def test_lists_chosen_but_disabled_stay_chosen(tmp_path, downloads):
    first = dictionaries.import_dictionary(yomitan(tmp_path / "a.zip", "A", meta=[["the", "freq", 1]]), "en")
    second = dictionaries.import_dictionary(yomitan(tmp_path / "b.zip", "B", meta=[["cat", "freq", 1]]), "en")
    frequency.choose("en", [first["id"], second["id"]])
    dictionaries.update_dictionary(first["id"], enabled=False)
    words = tmp_path / "en_50k.txt"
    words.write_text("you 100\n", encoding="utf-8")
    downloads["frequency-words-en"] = words
    listed = recommended.install("frequency-words-en", "en", lambda *_: None)
    dictionaries.update_dictionary(first["id"], enabled=True)
    assert [ref["id"] for ref in frequency.references("en")] == [first["id"], second["id"], listed["id"]]

    # Deleting a list leaves the chosen lists.
    dictionaries.delete_dictionary(second["id"])
    assert [ref["id"] for ref in frequency.references("en")] == [first["id"], listed["id"]]


def test_a_list_imported_by_hand_joins_the_lists_used(tmp_path):
    first = dictionaries.import_dictionary(yomitan(tmp_path / "a.zip", "A", meta=[["the", "freq", 1]]), "en")
    path = tmp_path / "b.txt"
    path.write_text("cat\n", encoding="utf-8")
    job = dictionaries.start_import(path, "en", "b.txt")
    for _ in range(100):
        status = dictionaries.job_status(job)
        if status["done"]:
            break
        time.sleep(0.02)
    listed = status["dictionary"]
    # No list was ever chosen, so the first list was used, and it stays with the new one.
    assert [ref["id"] for ref in frequency.references("en")] == [first["id"], listed["id"]]
    # A pitch accent dictionary has no frequencies, so it isn't a list to use.
    pitch = dictionaries.import_dictionary(
        yomitan(tmp_path / "p.zip", "P", meta=[["the", "pitch", {"reading": "the", "pitches": [{"position": 0}]}]]),
        "en",
    )
    frequency.add_list("en", pitch["id"])
    assert pitch["id"] not in [ref["id"] for ref in frequency.references("en")]


def test_a_source_is_installed_once_at_a_time(monkeypatch):
    monkeypatch.setattr(recommended, "_running", {"ngsl"})
    for start in (recommended.install, lambda source, language: recommended.start_install(source, language)):
        with pytest.raises(dictionaries.DictionaryError, match="being installed"):
            start("ngsl", "en", *([lambda *_: None] if start is recommended.install else []))


def test_the_cc_cedict_ticked_follows_the_reading_system():
    def ticked():
        return {
            source["id"]: source["checked"]
            for source in recommended.sources("zh")
            if source["id"].startswith("cc-cedict")
        }

    assert ticked() == {"cc-cedict": True, "cc-cedict-zhuyin": False, "cc-cedict-hanzi": True}
    preferences.set_reading_system("zh", "zhuyin")
    assert ticked() == {"cc-cedict": False, "cc-cedict-zhuyin": True, "cc-cedict-hanzi": True}
    # Definitions are in English by default: Taigi's Mandarin dictionary is offered, not ticked.
    assert {source["id"]: source["checked"] for source in recommended.sources("nan")} == {
        "taigi-en": True,
        "taigi-zh": False,
        "strokes-taiwan": True,
        "strokes-china": False,
        "strokes-taigi": True,
    }


def test_the_stroke_order_ticked_follows_the_standard_chosen():
    def ticked():
        return {
            source["id"]: source["checked"]
            for source in recommended.sources("zh")
            if source["id"].startswith("strokes-")
        }

    assert preferences.stroke_order("zh") == "china" and ticked() == {"strokes-taiwan": False, "strokes-china": True}
    # By default, those who learn traditional characters get Taiwan's stroke order.
    preferences.set_chinese_script_preference("zh", "traditional")
    assert ticked() == {"strokes-taiwan": True, "strokes-china": False}
    preferences.set_stroke_order("zh", "china")
    assert ticked() == {"strokes-taiwan": False, "strokes-china": True}
    with pytest.raises(WordError, match="stroke order"):
        preferences.set_stroke_order("zh", "japan")
    # The other languages have no choice to make.
    assert preferences.stroke_order("ja") == "" and preferences.stroke_orders("ja").own == ("japan",)


def graphics(path, strokes):
    """A stroke order in Hanzi Writer's format, from {character: its only stroke}."""
    lines = [{"notice": "A licence"}]
    lines += [
        {"character": character, "strokes": [drawn], "medians": [[[0, 0]]]} for character, drawn in strokes.items()
    ]
    path.write_text("\n".join(json.dumps(line, ensure_ascii=False) for line in lines), encoding="utf-8")
    return path


def test_the_languages_share_their_stroke_orders(tmp_path, downloads):
    from miningcat.application.mining import lookup

    downloads["strokes-taiwan"] = graphics(tmp_path / "taiwan", {"字": "M 1 1 Z", "攞": "M 1 1 Z"})
    downloads["strokes-cantonese"] = graphics(tmp_path / "cantonese", {"佢": "M 2 2 Z", "攞": "M 2 2 Z"})
    recommended.install("strokes-taiwan", "zh", lambda *_: None)
    recommended.install("strokes-cantonese", "yue", lambda *_: None)
    # Taiwan's was installed for Mandarin, and Cantonese doesn't download it again.
    assert next(source for source in recommended.sources("yue") if source["id"] == "strokes-taiwan")["installed"]
    drawn = {character: lookup.stroke_order("yue", character) for character in "字佢攞"}
    assert [order["credit"][:9] for order in drawn.values()] == ["中華民國教育部《國", "cantonese", "cantonese"]
    # The Cantonese drawings are not Taiwan's, and Mandarin never shows them.
    assert lookup.stroke_order("zh", "佢") is None
    assert lookup.stroke_order("fr", "字") is None


def test_the_strokes_of_kanjivg_still_draw_the_sheets(tmp_path, downloads):
    """KanjiVG was offered before animCJK, whose drawings come first once it is installed."""
    from miningcat.application.mining import lookup
    from miningcat.infrastructure.persistence.database import database
    from miningcat.infrastructure.persistence.dictionary_repository import DictionaryRepository

    with database.session() as conn:
        repository = DictionaryRepository(conn)
        old = repository.add(
            title="KanjiVG stroke order",
            revision="1",
            language="ja",
            author="KanjiVG",
            stroke_standard="japan",
        )
        repository.add_strokes([(old, "字", '{"paths":["M1,1"]}')])
    database.reset_cache()
    assert lookup.stroke_order("ja", "字") == {"data": {"paths": ["M1,1"]}, "credit": "KanjiVG"}
    downloads["strokes-japan"] = graphics(tmp_path / "japan", {"字": "M 3 3 Z"})
    recommended.install("strokes-japan", "ja", lambda *_: None)
    assert lookup.stroke_order("ja", "字")["credit"] == "animCJK"


def test_stroke_orders_are_drawn_in_the_standard_chosen(tmp_path, downloads):
    from miningcat.application.mining import lookup

    def drawn_with(name, strokes):
        path = tmp_path / name
        line = {"character": "十", "strokes": strokes, "medians": [[[0, 0]]] * len(strokes)}
        path.write_text(json.dumps(line, ensure_ascii=False) + "\n", encoding="utf-8")
        return path

    downloads["strokes-taiwan"] = drawn_with("tw.jsonl", ["M 1 1 Z", "M 2 2 Z"])
    downloads["strokes-china"] = drawn_with("cn.jsonl", ["M 9 9 Z", "M 8 8 Z"])
    dictionaries.import_dictionary(
        yomitan(tmp_path / "w.zip", "Words", [["十", "shí", "", "", 0, ["ten"], 1, ""]]), "zh"
    )
    hanzi = tmp_path / "hanzi.zip"
    with zipfile.ZipFile(hanzi, "w") as archive:
        archive.writestr("index.json", json.dumps({"title": "Hanzi", "revision": "1", "format": 3}))
        archive.writestr("kanji_bank_1.json", json.dumps([["十", "shí", "", "", ["ten"], {}]], ensure_ascii=False))
    dictionaries.import_dictionary(hanzi, "zh")

    taiwan = recommended.install("strokes-taiwan", "zh", lambda *_: None)
    assert taiwan["stroke_count"] == 1 and taiwan["term_count"] == 0 and taiwan["author"].startswith("中華民國教育部")
    recommended.install("strokes-china", "zh", lambda *_: None)
    installed = {source["id"] for source in recommended.sources("zh") if source["installed"]}
    assert {"strokes-taiwan", "strokes-china"} <= installed

    def sheet():
        (found,) = lookup.lookup("zh", "十")["entries"][0]["characters"]
        return found

    # The lookup only says which stroke order draws the character, and its strokes come when its sheet opens.
    preferences.set_stroke_order("zh", "taiwan")
    assert sheet()["strokes"]
    order = lookup.stroke_order("zh", "十")
    assert order["data"]["strokes"] == ["M 1 1 Z", "M 2 2 Z"] and order["credit"].startswith("中華民國教育部")
    preferences.set_stroke_order("zh", "china")
    assert sheet()["strokes"]
    assert lookup.stroke_order("zh", "十") == {
        "data": {"strokes": ["M 9 9 Z", "M 8 8 Z"], "medians": [[[0, 0]]] * 2},
        "credit": "Make Me a Hanzi",
    }
    # The other standard never stands in, so there is no drawing when the chosen one is disabled or deleted.
    china = next(
        dictionary for dictionary in dictionaries.list_dictionaries() if dictionary["title"] == "Stroke order (China)"
    )
    dictionaries.update_dictionary(china["id"], enabled=False)
    assert "strokes" not in sheet() and lookup.stroke_order("zh", "十") is None
    dictionaries.delete_dictionary(china["id"])
    assert lookup.stroke_order("zh", "十") is None
    # Without a character dictionary, a character with strokes still gets a sheet with its drawing.
    preferences.set_stroke_order("zh", "taiwan")
    hanzi_id = next(
        dictionary["id"] for dictionary in dictionaries.list_dictionaries() if dictionary["title"] == "Hanzi"
    )
    dictionaries.delete_dictionary(hanzi_id)
    assert sheet() == {"character": "十", "entries": [], "stats": {}, "frequencies": [], "strokes": True}
    # The onboarding doesn't take a stroke order for a dictionary.
    from miningcat.application import onboarding

    assert onboarding.status("zh")["dictionaries"] == 1


def test_web_strokes():
    pytest.importorskip("flask")
    from miningcat.interfaces.web import app as web_app
    from miningcat.interfaces.web.jobs import AppState

    app = web_app.create_app(AppState())
    app.testing = True
    client = app.test_client()
    assert client.get("/api/dict/strokes?language=zh&character=十").get_json() == {}
    assert client.get("/api/dict/strokes?language=zh&character=十十").status_code == 400


def test_web_install_is_followed_like_an_import(tmp_path, downloads):
    pytest.importorskip("flask")
    from miningcat.interfaces.web import app as web_app
    from miningcat.interfaces.web.jobs import AppState

    downloads["jlpt-levels"] = yomitan(
        tmp_path / "jlpt.zip",
        "JLPT",
        meta=[["会う", "freq", {"reading": "あう", "frequency": {"value": -5, "displayValue": "N5"}}]],
    )
    app = web_app.create_app(AppState())
    app.testing = True
    client = app.test_client()

    listed = client.get("/api/dict/recommended?language=ja").get_json()["sources"]
    assert {source["id"] for source in listed} >= {"jitendex", "jlpt-levels"}
    job = client.post("/api/dict/recommended/install", json={"language": "ja", "id": "jlpt-levels"}, headers=HEADERS)
    job_id = job.get_json()["job"]
    for _ in range(100):
        status = client.get(f"/api/dict/import/{job_id}").get_json()
        if status["done"]:
            break
        time.sleep(0.05)
    assert status["error"] is None and status["dictionary"]["title"] == "JLPT"  # It is imported as it is.

    refused = client.post("/api/dict/recommended/install", json={"language": "ja", "id": "nope"}, headers=HEADERS)
    assert refused.status_code == 400 and "Unknown" in refused.get_json()["error"]
