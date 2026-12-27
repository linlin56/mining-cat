import base64
import io
import json
import re
import sqlite3
import threading
import time
import types
import urllib.error
import zipfile

import pytest
from shared import FakeNllb, FakeQwen

from miningcat.application import anki
from miningcat.application.mining import dictionaries, lookup, preferences, words
from miningcat.domain.cards import note_type
from miningcat.domain.cards.field_text import plain_field_text
from miningcat.domain.dictionary.deinflection import transformer_for
from miningcat.domain.dictionary.language_guess import guess_dictionary_language
from miningcat.domain.languages import language_key
from miningcat.domain.text import chinese_script
from miningcat.domain.text.chinese_script import ChineseScripts, OpenCcConverter
from miningcat.domain.text.readings import reading_match
from miningcat.domain.text.variants import text_variants
from miningcat.infrastructure import http
from miningcat.infrastructure.anki.ankiconnect import AnkiConnect
from miningcat.infrastructure.persistence.database import Database, database
from miningcat.infrastructure.persistence.settings_store import settings
from miningcat.infrastructure.persistence.word_repository import WordRepository

pytest.importorskip("flask")

import fake_ankiconnect

HEADERS = {"X-MiningCat": "1"}


def make_dictionary(path, title, terms, meta=None, tags=None, index_extra=None, images=None):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "index.json", json.dumps({"title": title, "revision": "1", "format": 3, **(index_extra or {})})
        )
        archive.writestr("term_bank_1.json", json.dumps(terms, ensure_ascii=False))
        if meta:
            archive.writestr("term_meta_bank_1.json", json.dumps(meta, ensure_ascii=False))
        if tags:
            archive.writestr("tag_bank_1.json", json.dumps(tags, ensure_ascii=False))
        for name, data in (images or {}).items():
            archive.writestr(name, data)
    return path


ZH_TERMS = [
    ["說", "shuō", "", "", 0, ["to speak; to say"], 0, ""],
    [
        "說話",
        "shuōhuà",
        "",
        "",
        0,
        [{"type": "structured-content", "content": {"tag": "ul", "content": [{"tag": "li", "content": "to talk"}]}}],
        0,
        "",
    ],
    ["说话", "shuōhuà", "", "", 0, ["to talk (simplified)"], 0, ""],
    ["我們", "wǒmen", "", "", 0, ["we"], 0, ""],
]
JA_TERMS = [
    ["食べる", "たべる", "v1 vt", "v1", 100, ["to eat"], 1, ""],
    ["食べ物", "たべもの", "n", "", 50, ["food"], 2, ""],
    ["行く", "いく", "v5k-s", "v5", 90, ["to go"], 3, ""],
    ["区", "く", "n", "", 10, ["ward"], 5, ""],
    ["た", "た", "aux", "", 0, ["past"], 4, ""],
]


@pytest.fixture
def zh_dict(tmp_path):
    return dictionaries.import_dictionary(make_dictionary(tmp_path / "zh.zip", "Test CEDICT", ZH_TERMS))


@pytest.fixture
def ja_dict(tmp_path):
    return dictionaries.import_dictionary(
        make_dictionary(
            tmp_path / "ja.zip",
            "Test JMdict",
            JA_TERMS,
            meta=[["食べる", "freq", 120], ["行く", "freq", {"value": 30, "displayValue": "30★"}]],
            tags=[["v1", "partOfSpeech", 0, "Ichidan verb", 0]],
            images={"img/a.png": b"\x89PNG"},
        )
    )


# These tests cover languages.


def test_language_keys():
    assert language_key("zh-Hant") == "zh"
    assert language_key("zh-HK") == "zh"
    assert language_key("yue-Hant") == "yue"
    assert language_key("ja-JP") == "ja"
    assert language_key("und") == ""


def test_reading_match():
    assert reading_match("huán", "ㄏㄨㄢˊ", "zh") == 2
    assert reading_match("hai2", "hái", "zh") == 2
    assert reading_match("biānr", "ㄅㄧㄢ˙ㄦ", "zh") == 1  # This erhua is written with a neutral tone.
    assert reading_match("hái", "ㄏㄨㄢˊ", "zh") == 0
    assert reading_match("たべる", "タベル", "ja") == 2
    assert reading_match("", "ㄏㄨㄢˊ", "zh") == 0


def test_dictionary_language_guess():
    assert guess_dictionary_language([("食べる", "たべる")]) == "ja"
    assert guess_dictionary_language([("說話", "shuōhuà"), ("我們", "wǒmen")]) == "zh"
    assert guess_dictionary_language([("食飯", "sik6 faan6"), ("我哋", "ngo5 dei6")]) == "yue"
    assert guess_dictionary_language([("사랑", "")]) == "ko"
    # Some dictionaries have の, and a kana among Cantonese words doesn't make them Japanese.
    cantonese = [("食飯", "sik6 faan6"), ("我哋", "ngo5 dei6"), ("佢哋", "keoi5 dei6")] * 10 + [("の", "zi1")]
    assert guess_dictionary_language(cantonese) == "yue"
    assert guess_dictionary_language([("日本", "にほん"), ("学生", "がくせい"), ("先生", "せんせい")]) == "ja"


def test_text_variants():
    assert "たべる" in text_variants("タベル", "ja")
    assert "ガ" in text_variants("ｶﾞ", "ja")  # Half width becomes full width.
    assert "l'homme" in text_variants("L’homme", "fr")


def test_chinese_scripts():
    assert chinese_script.chinese_script("說話") == "traditional"
    assert chinese_script.chinese_script("说话") == "simplified"
    assert chinese_script.chinese_script("說话") == "mixed"
    assert chinese_script.chinese_script("天氣") in ("both", "traditional")
    assert chinese_script.chinese_counterpart("說話") == ("simplified", "说话")
    assert chinese_script.chinese_counterpart("我") is None


# With the real OpenCC tables: characters valid in both scripts don't make a word simplified.
def test_chinese_scripts_with_opencc():
    pytest.importorskip("opencc")
    scripts = ChineseScripts(OpenCcConverter())
    if not any(scripts.converter.tables()):
        pytest.skip("OpenCC character tables not available")
    assert scripts.script("了解") == "both"
    assert scripts.script("里面") == "both"
    assert scripts.script("台灣") == "traditional"
    assert scripts.script("说话") == "simplified"
    assert scripts.counterpart("里边") == ("traditional", "裡邊")
    assert scripts.counterpart("说话", "yue") == ("traditional", "説話")


def test_script_detection_without_tables():
    converter = OpenCcConverter()
    converter._tables = (set(), set())  # This is as when OpenCC has no character tables.
    scripts = ChineseScripts(converter)
    assert scripts.script("說話") == "traditional"
    assert scripts.script("说话") == "simplified"
    assert scripts.script("我") == "both"


def test_words_in_both_scripts_keep_their_form():
    preferences.set_chinese_script_preference("zh", "traditional")
    assert words.preferred_form("zh", "说话") == "說話"
    assert words.preferred_form("zh", "我們") == "我們"
    assert words.preferred_form("zh", "天氣") == "天氣"
    preferences.set_chinese_script_preference("zh", "simplified")
    assert words.preferred_form("zh", "說話") == "说话"
    assert words.preferred_form("zh", "天") == "天"


# These tests cover deinflection.


def test_japanese_deinflection():
    transformer = transformer_for("ja")
    results = {result.text: result for result in transformer.transform("食べなかった")}
    assert "食べる" in results
    names = [description["name"] for description in transformer.describe(tuple(reversed(results["食べる"].trace)))]
    assert names == ["negative", "-た"]
    assert transformer.conditions_match(results["食べる"].conditions, transformer.flags_for_parts_of_speech(["v1"]))
    assert not transformer.conditions_match(
        results["食べる"].conditions, transformer.flags_for_parts_of_speech(["v5k"])
    )


def test_no_transformer_for_chinese():
    assert transformer_for("zh") is None


# These tests cover dictionaries.


def test_import_and_list(zh_dict, ja_dict):
    assert zh_dict["language"] == "zh" and zh_dict["term_count"] == 4
    assert ja_dict["language"] == "ja" and ja_dict["meta_count"] == 2
    assert [dictionary["title"] for dictionary in dictionaries.list_dictionaries()] == ["Test JMdict", "Test CEDICT"]
    assert dictionaries.media_path(ja_dict["id"], "img/a.png").read_bytes() == b"\x89PNG"
    with pytest.raises(dictionaries.DictionaryError):
        dictionaries.media_path(ja_dict["id"], "../../miningcat.db")


def test_duplicate_and_bad_files(tmp_path, zh_dict):
    with pytest.raises(dictionaries.DictionaryError, match="already imported"):
        dictionaries.import_dictionary(make_dictionary(tmp_path / "again.zip", "Test CEDICT", ZH_TERMS))
    (tmp_path / "bad.zip").write_bytes(b"nope")
    with pytest.raises(dictionaries.DictionaryError):
        dictionaries.inspect(tmp_path / "bad.zip")
    with zipfile.ZipFile(tmp_path / "noindex.zip", "w") as archive:
        archive.writestr("term_bank_1.json", "[]")
    with pytest.raises(dictionaries.DictionaryError, match=r"index\.json"):
        dictionaries.inspect(tmp_path / "noindex.zip")


def test_source_language_from_index(tmp_path):
    imported = dictionaries.import_dictionary(
        make_dictionary(
            tmp_path / "x.zip", "X", [["abc", "", "", "", 0, ["x"], 0, ""]], index_extra={"sourceLanguage": "fr"}
        )
    )
    assert imported["language"] == "fr"


def test_disable_reorder_delete(zh_dict, tmp_path):
    other = dictionaries.import_dictionary(
        make_dictionary(tmp_path / "b.zip", "Second", [["說", "shuō", "", "", 0, ["say (2)"], 0, ""]])
    )
    assert [entry["definitions"][0]["dictionary"] for entry in lookup.lookup("zh", "說")["entries"]] == ["Test CEDICT"]
    dictionaries.reorder([other["id"], zh_dict["id"]])
    assert lookup.lookup("zh", "說")["entries"][0]["definitions"][0]["dictionary"] == "Second"
    dictionaries.update_dictionary(other["id"], enabled=False)
    assert [entry["dictionary"] for entry in lookup.lookup("zh", "說")["entries"][0]["definitions"]] == ["Test CEDICT"]
    dictionaries.delete_dictionary(other["id"])
    assert len(dictionaries.list_dictionaries()) == 1


def test_background_import(tmp_path):
    import time

    job = dictionaries.start_import(make_dictionary(tmp_path / "zh.zip", "Bg", ZH_TERMS), "zh", "zh.zip")
    for _ in range(100):
        status = dictionaries.job_status(job)
        if status["done"]:
            break
        time.sleep(0.05)
    assert status["error"] is None and status["dictionary"]["term_count"] == 4


# These tests cover lookups.


def test_chinese_longest_match(zh_dict):
    result = lookup.lookup("zh", "說話的時候")
    assert result["language"] == "zh"
    assert [(entry["expression"], entry["length"]) for entry in result["entries"]] == [("說話", 2), ("說", 1)]
    assert result["entries"][0]["counterpart"] == {"script": "simplified", "expression": "说话"}


def test_japanese_lookup_with_deinflection_and_frequency(ja_dict):
    entries = lookup.lookup("ja", "食べなかったので")["entries"]
    first = entries[0]
    assert (first["expression"], first["source"]) == ("食べる", "食べなかった")
    assert [inflection["name"] for inflection in first["inflections"]] == ["negative", "-た"]
    assert first["frequencies"][0]["display"] == "120"
    assert first["definitions"][0]["tag_info"]["v1"]["notes"] == "Ichidan verb"
    # Katakana text finds the hiragana reading.
    assert lookup.lookup("ja", "タベモノ")["entries"][0]["expression"] == "食べ物"


def test_part_of_speech_must_match(ja_dict):
    entries = lookup.lookup("ja", "行かなかった")["entries"]
    assert entries[0]["expression"] == "行く"
    # A deinflected form only matches entries with a fitting part of speech.
    # The noun 区 (く) only matches the single character く, never an inflected くない or くなかった.
    assert all(
        entry["length"] == 1 for entry in lookup.lookup("ja", "くなかった")["entries"] if entry["expression"] == "区"
    )


def test_lookup_without_dictionary():
    assert lookup.lookup("ko", "사랑")["dictionaries"] == 0
    # A selection still gives an entry to make a card of.
    (entry,) = lookup.lookup_selection("ko", " 사랑 ")["entries"]
    assert entry["free"] and entry["expression"] == "사랑" and entry["definitions"] == []


def test_selection_lookup_is_exact(zh_dict):
    # Only the selection's entries come, not the shorter words it starts with.
    assert [found["expression"] for found in lookup.lookup_selection("zh", "說話")["entries"]] == ["說話"]
    # A selection no dictionary has gives one entry without definitions.
    (entry,) = lookup.lookup_selection("zh", "說我們")["entries"]
    assert entry["free"] and entry["expression"] == "說我們" and entry["length"] == 3 and entry["definitions"] == []
    assert entry["status"]["status"] == "new"
    # It is read word by word when every word has a reading.
    assert entry["reading"] == "shuō wǒmen"
    assert lookup.lookup_selection("zh", "說他")["entries"][0]["reading"] == ""
    assert lookup.lookup_selection("zh", "  ")["entries"] == []


def test_selection_lookup_reads_japanese_words(ja_dict):
    # The conjugated ending is kept, with the kana as they are.
    assert lookup.lookup_selection("ja", "食べた区")["entries"][0]["reading"] == "たべたく"
    assert lookup.lookup_selection("ja", "食べ物た")["entries"][0]["reading"] == "たべものた"
    assert lookup.lookup_selection("ja", "食べ猫")["entries"][0]["reading"] == ""


def test_latin_lookup_uses_word_boundaries(tmp_path):
    dictionaries.import_dictionary(
        make_dictionary(
            tmp_path / "fr.zip",
            "FR",
            [
                ["chat", "", "", "", 0, ["cat"], 0, ""],
                ["cha", "", "", "", 0, ["tea?"], 0, ""],
                ["pomme de terre", "", "", "", 0, ["potato"], 0, ""],
                ["pomme", "", "", "", 0, ["apple"], 0, ""],
            ],
        ),
        "fr",
    )
    assert [entry["expression"] for entry in lookup.lookup("fr", "chats dorment")["entries"]] == ["chat"]
    assert lookup.lookup("fr", "Pomme de terre cuite")["entries"][0]["expression"] == "pomme de terre"


# These tests cover words.


def test_word_statuses_are_per_language():
    words.set_status("zh", "說", "shuō", "known")
    assert words.status_of("zh", "說", "shuō")["status"] == "known"
    assert words.status_of("yue", "說", "syut3")["status"] == "new"
    words.set_status("zh", "說", "Shuō", None)
    assert words.status_of("zh", "說", "shuō")["status"] == "new"


def test_word_without_reading_matches_any_reading():
    words.set_status("zh", "天氣", "", "learning", source="anki")
    assert words.status_of("zh", "天氣", "tiānqì")["status"] == "learning"
    words.set_status("zh", "天氣", "tiān qì", "known")
    assert words.list_words("zh")[0]["reading"] == "tiānqì"


def test_words_sorted_by_date_added():
    # An Anki note's id is its creation time in ms, so the word was added then, not when it was synced.
    words.set_status("zh", "早", "zǎo", "learning", source="anki", anki_note_id=1_600_000_000_000)
    words.set_status("zh", "晚", "wǎn", "learning")
    words.set_status("zh", "中", "zhōng", "learning", source="anki", anki_note_id=1_700_000_000_000)
    assert [word["expression"] for word in words.list_words("zh", order="added")] == ["晚", "中", "早"]
    assert [word["expression"] for word in words.list_words("zh", order="added_asc")] == ["早", "中", "晚"]
    assert words.list_words("zh", order="added_asc")[0]["added"] == 1_600_000_000


def test_other_script_is_linked():
    words.set_status("zh", "说话", "shuōhuà", "known")
    status = words.status_of("zh", "說話", "shuōhuà")
    assert status["status"] == "new"
    assert status["linked"] == {"script": "simplified", "expression": "说话", "status": "known"}


def test_script_preference(zh_dict):
    assert words.preferred_form("zh", "说话") == "说话"
    preferences.set_chinese_script_preference("zh", "traditional")
    assert words.preferred_form("zh", "说话") == "說話"
    entry = next(candidate for candidate in lookup.lookup("zh", "说话")["entries"] if candidate["expression"] == "说话")
    assert entry["form"] == "說話"
    with pytest.raises(words.WordError):
        preferences.set_chinese_script_preference("ja", "traditional")


def test_anki_state_never_overrides_manual_known():
    words.set_status("zh", "我們", "", "known")
    assert words.apply_anki_state("zh", "我們", "", 1, interval=2) == "known"
    assert words.apply_anki_state("zh", "天氣", "", 2, interval=30) == "known"
    assert words.apply_anki_state("zh", "公園", "", 3, interval=2) == "learning"
    assert words.statuses_for("zh", ["我們", "天氣", "公園", "其他"]) == {
        "我們": "known",
        "天氣": "known",
        "公園": "learning",
    }


# These tests cover Anki.


@pytest.fixture
def fake_anki():
    server, fake, url = fake_ankiconnect.serve()
    anki.save_config({"url": url})
    yield fake
    server.shutdown()


def setup_chinese_notes():
    fields = anki.guess_field_templates(["Hanzi", "Zhuyin", "Meaning", "Sentence", "Picture", "Sentence Audio"])
    anki.save_config(
        {
            "notes": {
                "zh": {"deck": "Mining::Chinese", "model": "Chinese (MiningCat test)", "fields": fields, "tags": "mc"}
            }
        }
    )
    return fields


def test_guess_field_templates():
    assert anki.guess_field_templates(["Hanzi", "Zhuyin", "Meaning", "Sentence", "Picture", "Sentence Audio"]) == {
        "Hanzi": "{word}",
        "Zhuyin": "{zhuyin}",
        "Meaning": "{definition}",
        "Sentence": "{sentence}",
        "Picture": "{image}",
        "Sentence Audio": "{sentence_audio}",
    }
    assert anki.guess_field_templates(["Front", "Back"]) == {"Front": "{word}", "Back": "{definition}"}
    assert anki.guess_field_templates(["A", "B"]) == {"A": "{word}", "B": "{definition}"}
    assert anki.guess_field_templates(["Word", "Translation"]) == {"Word": "{word}", "Translation": "{definition}"}


# Note types where "Translation" is the sentence's, the definition goes to "Definitions".
def test_guess_field_templates_with_a_sentence_translation_field():
    fields = [
        "Sentence",
        "Translation",
        "Target Word",
        "Definitions",
        "Screenshot",
        "Sentence Audio",
        "Word Audio",
        "Images",
        "Example Sentences",
        "Zhuyin",
        "Is Vocabulary Card",
    ]
    assert anki.guess_field_templates(fields) == {
        "Sentence": "{sentence}",
        "Translation": "{sentence_translation}",
        "Target Word": "{word}",
        "Definitions": "{definition}",
        "Screenshot": "{image}",
        "Sentence Audio": "{sentence_audio}",
        "Word Audio": "{audio}",
        "Images": "",
        "Example Sentences": "",
        "Zhuyin": "{zhuyin}",
        "Is Vocabulary Card": "",
    }


def test_guess_field_templates_of_miningcat_note_type():
    fields = note_type.FIELDS + ["My field"]
    zh = anki.guess_field_templates(fields, "zh")
    assert zh["Word"] == "{word}" and zh["Word with reading"] == "{word_readings}"
    assert zh["Sentence"] == "{sentence_readings}" and zh["Language"] == "{language}"
    assert zh["My field"] == ""
    fr = anki.guess_field_templates(fields, "fr")
    assert fr["Sentence"] == "{sentence}" and fr["Word with reading"] == ""
    # Japanese cards show the word's furigana and the sentence as it is.
    ja = anki.guess_field_templates(fields, "ja")
    assert ja["Word with reading"] == "{word_readings}" and ja["Sentence"] == "{sentence}"
    assert anki.guess_field_templates(["Expression", "Lang"])["Lang"] == "{language}"


def test_note_type_templates():
    templates = note_type.templates({"zh": "zhuyin"})["cards"]["Recognition"]
    assert '"zh": "zhuyin"' in templates["Front"] and "__OPTIONS__" not in templates["Back"]
    for name in note_type.FIELDS:
        assert "{{" + name + "}}" in templates["Front"] + templates["Back"]
    # Without a sentence the front asks for the word alone, with no reading to give it away.
    assert "Word with reading" not in templates["Front"].split("<script>")[0]


def test_japanese_cards_get_the_furigana_of_their_word():
    from miningcat.application.anki.note_fields import derived_fields
    from miningcat.domain.text.japanese_reading import furigana

    assert derived_fields("ja", {"word": "食べる", "reading": "たべる"}) == {"word_readings": "食[た]べる", "pitch": ""}
    assert furigana("取り扱い", "とりあつかい") == "取[と]り扱[あつか]い"
    assert furigana("お姉さん", "おねえさん") == "お姉[ねえ]さん"
    assert furigana("日本", "にほん") == "日本[にほん]"
    assert (
        furigana("ＣＤプレーヤー", "シーディープレーヤー") == "ＣＤ[シーディー]プレーヤー"
    )  # This is how the reading writes it.
    assert (
        furigana("食べる", "くう") == "食べる[くう]"
    )  # The kana don't line up, so the reading goes over the whole word.
    assert furigana("たべる", "たべる") == furigana("たべる", "") == "たべる"


def test_deck_is_created(fake_anki):
    assert anki.create_deck("ja") == {"deck": "Japanese - MiningCat"}
    preferences.set_chinese_script_preference("zh", "traditional")
    assert anki.create_deck("zh") == {"deck": "Mandarin (traditional) - MiningCat"}
    assert anki.create_deck("zh") == {
        "deck": "Mandarin (traditional) - MiningCat"
    }  # The deck is already there, so it is kept.
    preferences.set_chinese_script_preference("zh", "both")
    assert anki.create_deck("zh")["deck"] == "Mandarin - MiningCat"
    assert {"Japanese - MiningCat", "Mandarin (traditional) - MiningCat"} <= set(anki.status()["decks"])


def test_note_type_is_created_then_updated(fake_anki):
    result = anki.install_note_type("zh")
    assert result["model"] == "MiningCat" and fake_anki.models["MiningCat"] == note_type.FIELDS
    assert result["templates"]["Sentence"] == "{sentence_readings}"
    assert "mc-readings" in fake_anki.templates["MiningCat"]["templates"]["Recognition"]["Back"]
    # An older note type (the .apkg's first) gets the fields it lacks, and the user's own are kept.
    fake_anki.models["MiningCat"] = ["Word", "Reading", "Definition", "Sentence", "My field"]
    fake_anki.templates["MiningCat"]["css"] = "old"
    result = anki.install_note_type("fr")
    assert fake_anki.models["MiningCat"][:5] == ["Word", "Reading", "Definition", "Sentence", "My field"]
    assert set(note_type.FIELDS) <= set(fake_anki.models["MiningCat"])
    assert result["templates"]["My field"] == "" and result["templates"]["Sentence"] == "{sentence}"
    assert fake_anki.templates["MiningCat"]["css"] != "old"


def test_card_is_sent_to_miningcat_note_type(fake_anki):
    preferences.set_chinese_script_preference("zh", "traditional")
    setup = anki.install_note_type("zh")
    anki.save_config(
        {"notes": {"zh": {"deck": "Mining::Chinese", "model": setup["model"], "fields": setup["templates"]}}}
    )
    card = anki.create_card(
        "zh", {"word": "公園", "reading": "gōngyuán", "definition": "park", "sentence": "去<b>公園</b>"}, {}
    )
    fields = fake_anki.notes[card["anki_note_id"]]["fields"]
    assert fields["Word"] == "公園" and fields["Word with reading"] == "公園[gong1 yuan2]"
    assert fields["Sentence"].startswith("去") and "<b>公園[gong1 yuan2]</b>" in fields["Sentence"]
    assert fields["Language"] == "zh-Hant"


def test_status_reports_decks(fake_anki):
    status = anki.status()
    assert status["connected"] and "Mining::Chinese" in status["decks"]


def test_card_is_sent_with_media(fake_anki):
    setup_chinese_notes()
    png = "data:image/png;base64," + __import__("base64").b64encode(b"\x89PNGdata").decode()
    card = anki.create_card(
        "zh",
        {"word": "公園", "reading": "gōngyuán", "definition": "park", "sentence": "去<b>公園</b>散步"},
        {"image": {"data": png, "name": "x.png"}},
        "book",
    )
    assert card["status"] == "sent" and card["anki_note_id"]
    note = fake_anki.notes[card["anki_note_id"]]
    assert note["fields"]["Hanzi"] == "公園"
    assert note["fields"]["Sentence"] == "去<b>公園</b>散步"
    assert note["fields"]["Picture"].startswith('<img src="miningcat_')
    assert note["tags"][:2] == ["mc", "book"]
    assert re.fullmatch(r"mining-cat-card::[0-9a-f]{32}", note["tags"][2])
    filename = card["media"]["image"]["filename"]
    assert filename in fake_anki.media
    assert words.status_of("zh", "公園", "gōngyuán")["status"] == "learning"


# Word audio from Wiktionary is a link, so MiningCat downloads it and sends the file.
# Wikimedia refuses Anki when it downloads every link of a big import.
def test_card_is_sent_with_linked_audio(fake_anki, monkeypatch):
    setup_chinese_notes()
    audio_url = "https://upload.wikimedia.org/wikipedia/commons/transcoded/e/e4/Zh-zh%C5%8Dngy%C4%81ng.oga/Zh-zh%C5%8Dngy%C4%81ng.oga.mp3"
    monkeypatch.setattr(http, "get", lambda url, timeout=8: b"ID3 audio")
    card = anki.create_card("zh", {"word": "中央", "definition": "center"}, {"audio": {"url": audio_url}})
    assert card["status"] == "sent", card["error"]
    assert fake_anki.media[card["media"]["audio"]["filename"]] == {"data": base64.b64encode(b"ID3 audio").decode()}
    downloaded = anki.card_media_dir() / card["media"]["audio"]["filename"]
    assert downloaded.exists()
    anki.delete_card(card["id"])
    assert not downloaded.exists()


def test_card_waits_when_its_audio_cant_be_downloaded(fake_anki, monkeypatch):
    setup_chinese_notes()

    def refused(url, timeout=8):
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)

    monkeypatch.setattr(http, "get", refused)
    card = anki.create_card(
        "zh", {"word": "中央", "definition": "center"}, {"audio": {"url": "https://upload.wikimedia.org/a.mp3"}}
    )
    assert card["status"] == "pending" and "next sync" in card["error"]
    monkeypatch.setattr(http, "get", lambda url, timeout=8: b"ID3")
    assert anki.send_pending() == {"sent": 1, "failed": 0, "pending": 0}


def test_linked_media_keep_only_a_media_extension():
    from miningcat.application.anki.card_media import store_media

    jpod = "https://assets.languagepod101.com/dictionary/japanese/audiomp3.php?kanji=食べる&kana=たべる"
    assert store_media("audio", {"url": jpod})["filename"].endswith(".mp3")  # It is not .php, which Anki wouldn't play.
    assert store_media("audio", {"url": "https://x/Fr-manger.ogg"})["filename"].endswith(".ogg")
    assert store_media("image", {"url": "https://x/page.html"})["filename"].endswith(".jpg")
    assert store_media("image", {"url": "https://x/a.PNG"})["filename"].endswith(".png")


def test_wikimedia_refusals_are_retried(monkeypatch):
    calls, waits = [], []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"audio"

    def urlopen(request, timeout, context):
        calls.append(request.full_url)
        if len(calls) < 3:
            raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {"Retry-After": "5"}, None)
        return Answer()

    monkeypatch.setattr(http.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(http.time, "sleep", waits.append)
    assert http.get("https://upload.wikimedia.org/a.mp3") == b"audio"
    assert len(calls) == 3 and [wait for wait in waits if wait >= 5] == [5, 5]  # This is the Retry-After asked for.

    calls.clear()
    monkeypatch.setattr(
        http.urllib.request,
        "urlopen",
        lambda request, timeout, context: (_ for _ in ()).throw(
            urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)
        ),
    )
    with pytest.raises(urllib.error.HTTPError):
        http.get("https://upload.wikimedia.org/b.mp3")  # A missing file isn't retried.


def test_same_sentence_of_another_word_isnt_a_duplicate(fake_anki):
    # Migaku's note type starts with the sentence, the only field Anki compares.
    fake_anki.models["Migaku"] = ["Sentence", "Target Word"]
    anki.save_config(
        {
            "notes": {
                "zh": {
                    "deck": "Mining::Chinese",
                    "model": "Migaku",
                    "fields": {"Sentence": "{sentence}", "Target Word": "{word}"},
                }
            }
        }
    )
    sentence = "感冒一定愛配溫開水"
    assert anki.create_card("zh", {"word": "開水", "sentence": sentence}, {})["status"] == "sent"
    other = anki.create_card("zh", {"word": "配", "sentence": sentence}, {})
    assert other["status"] == "sent" and not other["duplicate"]
    again = anki.create_card("zh", {"word": "配", "sentence": sentence}, {})
    assert again["status"] == "sent" and again["duplicate"]


def test_duplicate_is_sent_with_a_warning(fake_anki):
    # A word can have several cards, for other meanings or other examples.
    setup_chinese_notes()
    first = anki.create_card("zh", {"word": "公園", "definition": "park"}, {})
    second = anki.create_card("zh", {"word": "公園", "definition": "park"}, {})
    assert not first["duplicate"]
    assert second["status"] == "sent" and second["duplicate"]
    assert first["anki_note_id"] != second["anki_note_id"]


def test_another_card_of_a_known_word_leaves_it_known(fake_anki):
    setup_chinese_notes()
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    first = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "公園"}, interval=250)
    anki.sync()
    card = anki.create_card("zh", {"word": "公園", "definition": "public garden"}, {})
    assert card["status"] == "sent" and card["word_status"] == "known"
    with database.session() as conn:
        assert WordRepository(conn).find("zh", "公園")["anki_note_id"] == first  # It is still its first note.


def test_duplicate_check_failing_doesnt_stop_the_card(fake_anki, monkeypatch):
    setup_chinese_notes()
    invoke = AnkiConnect.invoke

    def failing_search(self, action, **params):
        if action == "findNotes":
            raise anki.AnkiError("bad search")
        return invoke(self, action, **params)

    monkeypatch.setattr(AnkiConnect, "invoke", failing_search)
    card = anki.create_card("zh", {"word": "公園"}, {})
    assert card["status"] == "sent" and not card["duplicate"]


def test_concurrent_sends_add_one_note(fake_anki):
    setup_chinese_notes()
    card = anki.create_card("zh", {"word": "公園", "definition": "park"}, {}, send=False)
    handle = fake_anki.handle

    def slow_handle(action, params):
        if action == "addNote":
            time.sleep(0.3)
        return handle(action, params)

    fake_anki.handle = slow_handle
    senders = [threading.Thread(target=anki.send_card, args=(card["id"],)) for _ in range(2)]
    for sender in senders:
        sender.start()
    for sender in senders:
        sender.join()
    assert list(fake_anki.notes) == [anki.get_card(card["id"])["anki_note_id"]]


def test_resend_after_a_timeout_adds_one_note(fake_anki, monkeypatch):
    setup_chinese_notes()
    # Another note of the deck must not be taken for the card's.
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "公園"})
    card = anki.create_card("zh", {"word": "公園", "definition": "park"}, {}, send=False)
    invoke = AnkiConnect.invoke

    def lost_answer(client, action, timeout=10, **params):
        result = invoke(client, action, timeout=timeout, **params)
        if action == "addNote":
            raise anki.AnkiUnavailable("Anki isn't reachable (timed out).")
        return result

    monkeypatch.setattr(AnkiConnect, "invoke", lost_answer)
    assert anki.send_card(card["id"])["status"] == "pending"
    added = max(fake_anki.notes)
    monkeypatch.setattr(AnkiConnect, "invoke", invoke)
    assert anki.send_pending() == {"sent": 1, "failed": 0, "pending": 0}
    assert len(fake_anki.notes) == 2
    assert anki.get_card(card["id"])["anki_note_id"] == added


def test_a_card_that_never_reached_anki_is_added_later(fake_anki, monkeypatch):
    setup_chinese_notes()
    card = anki.create_card("zh", {"word": "公園", "definition": "park"}, {}, send=False)
    invoke = AnkiConnect.invoke

    def lost_request(client, action, timeout=10, **params):
        if action == "addNote":
            raise anki.AnkiUnavailable("Anki isn't reachable (refused).")
        return invoke(client, action, timeout=timeout, **params)

    monkeypatch.setattr(AnkiConnect, "invoke", lost_request)
    assert anki.send_card(card["id"])["status"] == "pending"
    monkeypatch.setattr(AnkiConnect, "invoke", invoke)
    assert anki.send_card(card["id"])["status"] == "sent"
    assert len(fake_anki.notes) == 1


def test_card_waits_while_anki_is_closed(fake_anki):
    setup_chinese_notes()
    anki.save_config({"url": "http://127.0.0.1:9"})
    card = anki.create_card("zh", {"word": "散步", "definition": "walk"}, {})
    assert card["status"] == "pending" and "reachable" in card["error"]
    assert words.status_of("zh", "散步")["status"] == "learning"
    with pytest.raises(anki.AnkiUnavailable):
        anki.sync()


def test_card_waits_without_note_setup(fake_anki):
    card = anki.create_card("ja", {"word": "猫"}, {})
    assert card["status"] == "pending" and "Settings" in card["error"]


def test_sync_sends_pending_cards_and_reads_statuses(fake_anki):
    setup_chinese_notes()
    url = anki.get_config()["url"]
    anki.save_config({"url": "http://127.0.0.1:9"})
    anki.create_card("zh", {"word": "散步", "definition": "walk"}, {})
    anki.save_config({"url": url, "sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "<b>我們</b>"}, interval=40)
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "天氣"}, interval=3)
    fake_anki.add_existing(
        "Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "暫停"}, interval=50, suspended=True
    )
    report = anki.sync()
    assert report["cards"]["sent"] == 1
    assert report["languages"]["zh"]["notes"] == 4  # There are 3 existing notes plus the card just sent.
    assert words.status_of("zh", "我們")["status"] == "known"
    assert words.status_of("zh", "天氣")["status"] == "learning"
    assert words.status_of("zh", "暫停")["status"] == "learning"  # Suspended cards don't count.
    # A card made in MiningCat matures in Anki.
    note_id = anki.list_cards("sent")[0]["anki_note_id"]
    for card in fake_anki.cards.values():
        if card["note"] == note_id:
            card["interval"] = 25
    anki.sync()
    assert words.status_of("zh", "散步")["status"] == "known"


def set_interval(fake_anki, note_id, interval):
    for card in fake_anki.cards.values():
        if card["note"] == note_id:
            card.update(interval=interval, queue=2)


def test_sync_follows_the_sent_cards_after_the_first_sync(fake_anki):
    setup_chinese_notes()
    card = anki.create_card("zh", {"word": "公園", "definition": "park"}, {})
    anki.sync()
    assert words.status_of("zh", "公園") == {"status": "learning", "source": "anki"}
    set_interval(fake_anki, card["anki_note_id"], 60)
    anki.sync()
    assert words.status_of("zh", "公園")["status"] == "known"
    set_interval(fake_anki, card["anki_note_id"], 2)
    anki.sync()
    assert words.status_of("zh", "公園")["status"] == "learning"


@pytest.mark.parametrize("status", ["known", "ignored", "learning"])
def test_sync_of_the_sent_cards_leaves_the_words_marked_by_hand(fake_anki, status):
    setup_chinese_notes()
    card = anki.create_card("zh", {"word": "公園", "definition": "park"}, {})
    anki.sync()
    words.set_status("zh", "公園", "", status)
    set_interval(fake_anki, card["anki_note_id"], 60 if status != "known" else 1)
    anki.sync()
    assert words.status_of("zh", "公園") == {"status": status, "source": "manual"}


@pytest.mark.parametrize(("deck_interval", "card_interval"), [(60, 3), (3, 60)])
def test_sync_word_in_a_deck_and_on_a_sent_card_takes_the_longest_interval(fake_anki, deck_interval, card_interval):
    setup_chinese_notes()
    anki.save_config({"sync": {"zh": [{"deck": "Default", "field": "Hanzi"}]}})
    card = anki.create_card("zh", {"word": "公園", "definition": "park"}, {})
    fake_anki.add_existing("Default", "Chinese (MiningCat test)", {"Hanzi": "公園"}, interval=deck_interval)
    set_interval(fake_anki, card["anki_note_id"], card_interval)
    anki.sync()
    [first] = words.list_words("zh")
    assert first["status"] == "known" and first["anki_interval"] == 60
    anki.sync()
    # The word isn't written again, so the two notes don't take it in turn.
    assert words.list_words("zh") == [first]


def test_sync_word_no_longer_on_its_note_doesnt_take_its_interval(fake_anki):
    setup_chinese_notes()
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    card = anki.create_card("zh", {"word": "公園", "definition": "park"}, {})
    anki.sync()
    # The card's note now holds a word that another note has with a longer interval.
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "天氣"}, interval=90)
    fake_anki.notes[card["anki_note_id"]]["fields"]["Hanzi"] = "天氣"
    set_interval(fake_anki, card["anki_note_id"], 60)
    anki.sync()
    assert words.status_of("zh", "天氣")["status"] == "known"
    assert words.status_of("zh", "公園")["status"] != "known"


def test_sync_word_with_several_sent_cards_takes_the_longest_interval(fake_anki):
    setup_chinese_notes()
    anki.create_card("zh", {"word": "公園", "definition": "park"}, {})
    second = anki.create_card("zh", {"word": "公園", "definition": "garden"}, {})
    set_interval(fake_anki, second["anki_note_id"], 60)
    anki.sync()
    assert words.status_of("zh", "公園")["status"] == "known"


def test_sync_word_with_several_notes_takes_the_longest_interval(fake_anki):
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "少"}, interval=250)
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "少"}, interval=5)
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "那"}, interval=30)
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "那"}, interval=40)
    report = anki.sync()["languages"]["zh"]
    assert words.status_of("zh", "少")["status"] == "known"  # This is not the last note's status.
    assert report == {
        "notes": 4,
        "known": 2,
        "learning": 0,
        "kept": 0,
    }  # These are words, as the home page counts them.


def test_sync_reads_again_only_the_notes_changed_in_anki(fake_anki):
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "我們"}, interval=40)
    edited = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "天氣"}, interval=3)
    anki.sync()
    fake_anki.notes[edited]["fields"]["Hanzi"] = "天"
    fake_anki.calls.clear()
    anki.sync()
    read = [note for action, params in fake_anki.calls if action == "notesInfo" for note in params["notes"]]
    assert read == [edited]
    assert words.status_of("zh", "我們")["status"] == "known" and words.status_of("zh", "天")["status"] == "learning"
    assert not any(action == "cardsInfo" for action, _ in fake_anki.calls)  # The intervals come from getIntervals.


def test_sync_reads_the_notes_again_when_a_card_was_deleted_or_added_without_editing_them(fake_anki, monkeypatch):
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    note = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "我們"}, interval=3)
    first = fake_anki.notes[note]["cards"][0]
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "天氣"}, interval=3)
    anki.sync()
    monkeypatch.setattr(fake_anki, "_mod", lambda note_id: 1)  # The cards changed, but not the notes' mod time.
    anki.sync()
    # A new card type adds a card the saved note doesn't have.
    fake_anki.cards[first + 1000] = {"note": note, "interval": 40, "queue": 2, "deck": "Mining::Chinese"}
    fake_anki.notes[note]["cards"].append(first + 1000)
    anki.sync()
    assert words.status_of("zh", "我們")["status"] == "known"
    # After Tools › Empty Cards, the saved note still has the card, whose review log Anki keeps.
    del fake_anki.cards[first + 1000]
    fake_anki.deleted_logged[first + 1000] = 40
    fake_anki.notes[note]["cards"].remove(first + 1000)
    anki.sync()
    assert words.status_of("zh", "我們")["status"] == "learning"
    assert words.status_of("zh", "天氣")["status"] == "learning"


def test_sync_takes_the_interval_of_the_card_when_the_review_log_doesnt_tell_it(fake_anki):
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})

    def add(word: str, interval: int, logged: int | None) -> None:
        note = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": word}, interval=interval)
        fake_anki.cards[fake_anki.notes[note]["cards"][0]]["logged"] = logged

    add("我們", 30, -600)  # In relearning, the log tells the step in seconds and the card keeps its interval.
    add("天氣", 25, 0)  # It was rescheduled with no review logged.
    add("公園", 40, None)  # It was imported with its interval and no review logged, so getIntervals refuses it.
    add("散步", 0, 30)  # It was reset without its log telling.
    fake_anki.add_existing(
        "Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "暫停"}
    )  # A new card has getIntervals' 0.
    anki.sync()
    assert [words.status_of("zh", expression)["status"] for expression in ("我們", "天氣", "公園", "散步", "暫停")] == [
        "known",
        "known",
        "known",
        "learning",
        "learning",
    ]


def test_sync_with_an_ankiconnect_too_old_for_note_mod_times(fake_anki):
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    fake_anki.has_mod_times = False
    note = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "我們"}, interval=3)
    anki.sync()
    fake_anki.notes[note]["fields"]["Hanzi"] = "天氣"
    anki.sync()  # The notes are all read again.
    assert zh_rows() == [("天氣", "", "anki", "learning")]


def test_sync_reads_a_deck_whose_name_is_a_search_wildcard(fake_anki):
    fake_anki.decks["Mining_Chinese"] = 9
    anki.save_config({"sync": {"zh": [{"deck": "Mining_Chinese", "field": "Hanzi"}]}})
    fake_anki.add_existing("Mining_Chinese", "Chinese (MiningCat test)", {"Hanzi": "我們"}, interval=30)
    anki.sync()
    assert words.status_of("zh", "我們")["status"] == "known"


def test_sync_leaves_the_words_anki_doesnt_change(fake_anki):
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    note = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "我們"}, interval=3)
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "天氣"}, interval=3)
    anki.sync()
    with database.session() as conn:
        conn.execute("UPDATE words SET updated = 1")
    fake_anki.cards[fake_anki.notes[note]["cards"][0]]["interval"] = 40
    anki.sync()
    updated = {word["expression"]: word["updated"] for word in words.list_words("zh")}
    assert updated["天氣"] == 1 and updated["我們"] > 1
    # A note's word renamed in Anki is a change, whatever its interval.
    fake_anki.notes[note]["fields"]["Hanzi"] = "我"
    with database.session() as conn:
        conn.execute("UPDATE words SET updated = 1")
    anki.sync()
    assert {word["expression"]: word["updated"] > 1 for word in words.list_words("zh")} == {"我": True, "天氣": False}


ZHUYIN_SYNC = {"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi", "reading_field": "Zhuyin"}]}}


def zh_rows() -> list[tuple]:
    return sorted(
        (word["expression"], word["reading"], word["source"], word["status"]) for word in words.list_words("zh")
    )


def zh_ids() -> list[int]:
    return sorted(word["id"] for word in words.list_words("zh"))


def test_sync_note_with_a_reading_edited_in_anki_counts_once(fake_anki):
    anki.save_config(ZHUYIN_SYNC)
    note = fake_anki.add_existing(
        "Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "功夫", "Zhuyin": "ㄍㄨㄥ˙ㄈㄨ"}, interval=30
    )
    anki.sync()
    ids = zh_ids()
    fake_anki.notes[note]["fields"]["Zhuyin"] = "ㄍㄨㄥㄈㄨ"
    assert anki.sync()["deleted"] == 0  # It is the same word, so there is nothing to ask.
    assert zh_rows() == [("功夫", "ㄍㄨㄥㄈㄨ", "anki", "known")] and anki.deleted_words() == []
    assert zh_ids() == ids  # The same row is given the new reading.


def test_sync_card_in_a_deck_writing_its_reading_another_way_counts_once(fake_anki):
    # A card sent with a pinyin reading has the same pronunciation as its note's deck field in zhuyin.
    anki.save_config(ZHUYIN_SYNC)
    note = fake_anki.add_existing(
        "Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "行", "Zhuyin": "ㄒㄧㄥˊ"}, interval=30
    )
    words.set_status("zh", "行", "xíng", "learning", source="card", anki_note_id=note)
    anki.sync()
    anki.sync()
    assert zh_rows() == [("行", "xíng", "anki", "known")]
    assert words.status_of("zh", "行", "xíng")["status"] == "known"


def test_sync_removes_the_words_a_note_was_saved_twice_under(fake_anki):
    # It was saved before the edits in Anki were followed, with the note's word in pinyin and another neutral tone.
    anki.save_config(ZHUYIN_SYNC)
    note = fake_anki.add_existing(
        "Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "功夫", "Zhuyin": "ㄍㄨㄥㄈㄨ"}, interval=30
    )
    with database.session() as conn:
        repository = WordRepository(conn)
        for reading in ("gōngfu", "ㄍㄨㄥ˙ㄈㄨ", "ㄍㄨㄥㄈㄨ"):
            repository.insert("zh", "功夫", reading, "known", "anki", note, 30, 1.0)
    assert anki.sync()["deleted"] == 0
    assert zh_rows() == [("功夫", "ㄍㄨㄥㄈㄨ", "anki", "known")]


def test_sync_note_with_its_word_emptied_in_anki_asks_for_it(fake_anki):
    anki.save_config(ZHUYIN_SYNC)
    note = fake_anki.add_existing(
        "Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "功夫", "Zhuyin": "ㄍㄨㄥㄈㄨ"}, interval=30
    )
    anki.sync()
    fake_anki.notes[note]["fields"]["Hanzi"] = ""
    assert anki.sync()["deleted"] == 1 and zh_rows() == []
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Word"}]}})  # The note hasn't this field.
    fake_anki.notes[note]["fields"]["Hanzi"] = "功夫"
    anki.sync()
    assert zh_rows() == []  # It is not a word removed in Anki, so nothing changes.


def test_sync_note_with_a_word_edited_in_anki_asks_for_the_old_one(fake_anki):
    anki.save_config(ZHUYIN_SYNC)
    note = fake_anki.add_existing(
        "Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "功夫", "Zhuyin": "ㄍㄨㄥㄈㄨ"}, interval=30
    )
    anki.sync()
    fake_anki.notes[note]["fields"].update(Hanzi="工夫")
    words.set_status("zh", "工夫", "ㄍㄨㄥㄈㄨ", "known")  # A status set by hand stays, and the note counts once.
    assert anki.sync()["deleted"] == 1
    assert zh_rows() == [("工夫", "ㄍㄨㄥㄈㄨ", "manual", "known")]
    assert [word["expression"] for word in anki.deleted_words("zh")] == ["功夫"]


def test_sync_note_read_twice_keeps_both_words(fake_anki):
    # When two sources read the same note (a deck and its subdeck), both words stay sync after sync.
    anki.save_config(
        {"sync": {"zh": [{"deck": "Mining", "field": "Hanzi"}, {"deck": "Mining::Chinese", "field": "Simplified"}]}}
    )
    fake_anki.add_existing(
        "Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "學習", "Simplified": "学习"}, interval=30
    )
    anki.sync()
    ids = sorted(word["id"] for word in words.list_words("zh"))
    anki.sync()
    assert sorted(word["id"] for word in words.list_words("zh")) == ids and len(ids) == 2


def test_sync_without_reading_keeps_the_note_of_each_reading(fake_anki):
    first = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "行"}, interval=30)
    other = fake_anki.add_existing(
        "Other", "Chinese (MiningCat test)", {"Hanzi": "行"}, interval=3
    )  # This deck is not synced.
    with database.session() as conn:
        repository = WordRepository(conn)
        repository.insert("zh", "行", "ㄏㄤˊ", "learning", "anki", other, 3, 1.0)
        repository.insert("zh", "行", "ㄒㄧㄥˊ", "learning", "anki", first, 3, 2.0)
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    anki.sync()
    assert zh_rows() == [("行", "ㄏㄤˊ", "anki", "learning"), ("行", "ㄒㄧㄥˊ", "anki", "known")]


def test_sync_without_reading_keeps_each_note_of_the_word(fake_anki):
    # Two notes of 行, one per reading, are in a deck synced without its reading field.
    # The longest interval is the word's, and the other note's reading stays.
    first = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "行"}, interval=30)
    second = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "行"}, interval=3)
    with database.session() as conn:
        repository = WordRepository(conn)
        repository.insert("zh", "行", "ㄏㄤˊ", "learning", "anki", second, 3, 1.0)
        repository.insert("zh", "行", "ㄒㄧㄥˊ", "learning", "anki", first, 3, 2.0)
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    anki.sync()
    anki.sync()
    assert zh_rows() == [("行", "ㄏㄤˊ", "anki", "learning"), ("行", "ㄒㄧㄥˊ", "anki", "known")]


def test_sync_word_without_reading_isnt_another_notes(fake_anki):
    # With one deck read with readings and another without, the second one's note doesn't take the first one's word.
    anki.save_config(
        {
            "sync": {
                "zh": [
                    {"deck": "Mining::Chinese", "field": "Hanzi", "reading_field": "Zhuyin"},
                    {"deck": "Other", "field": "Hanzi"},
                ]
            }
        }
    )
    first = fake_anki.add_existing(
        "Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "行", "Zhuyin": "ㄏㄤˊ"}, interval=30
    )
    fake_anki.add_existing("Other", "Chinese (MiningCat test)", {"Hanzi": "行"}, interval=3)
    anki.sync()
    rows = {word["reading"]: word for word in words.list_words("zh")}
    assert (
        sorted(rows) == ["", "ㄏㄤˊ"] and rows["ㄏㄤˊ"]["anki_note_id"] == first and rows["ㄏㄤˊ"]["status"] == "known"
    )


def test_plain_field_values():
    assert plain_field_text("<b>漢字</b>&nbsp;") == "漢字"
    assert plain_field_text("漢字[かんじ]") == "漢字"
    assert plain_field_text("[sound:a.mp3]word") == "word"


def test_config_validation():
    with pytest.raises(anki.AnkiError):
        anki.save_config({"url": "ftp://x"})
    assert anki.save_config({"known_interval": 99999})["known_interval"] == 3650


def test_sentence_audio_format():
    assert anki.card_audio() == ("mp3", 96, True)  # This is as before the setting.
    assert anki.save_config({"audio_format": "opus"})["audio_bitrate"] == 64  # A new format starts at its default.
    assert anki.save_config({"audio_bitrate": 48})["audio_format"] == "opus"
    assert anki.card_audio() == ("opus", 48, True)
    with pytest.raises(anki.AnkiError, match="Unknown audio format"):
        anki.save_config({"audio_format": "flac"})
    with pytest.raises(anki.AnkiError, match="bitrate"):
        anki.save_config({"audio_format": "mp3", "audio_bitrate": 48})
    assert anki.save_config({"audio_voice_filter": False})["audio_bitrate"] == 48
    for wrong in (
        {"audio_bitrate": 96.9},
        {"audio_bitrate": "48"},
        {"audio_bitrate": True},
        {"audio_voice_filter": "false"},
    ):
        with pytest.raises(anki.AnkiError):
            anki.save_config(wrong)
    assert anki.card_audio() == ("opus", 48, False)


def test_an_unknown_sentence_audio_format_falls_back_to_the_default():
    from miningcat.infrastructure.persistence.settings_store import settings

    settings.set("anki", {**anki.get_config(), "audio_format": "flac", "audio_bitrate": 999})
    assert anki.card_audio() == ("mp3", 96, True)
    settings.set("anki", {**anki.get_config(), "audio_format": "opus", "audio_bitrate": 320})
    assert anki.card_audio() == ("opus", 64, True)  # The format doesn't have this bitrate.


def test_apkg_export(tmp_path):
    pytest.importorskip("genanki")
    card = anki.create_card(
        "zh",
        {"word": "公園", "reading": "gōngyuán", "definition": "park"},
        {"audio": {"data": "data:audio/mpeg;base64,SUQz", "name": "a.mp3"}},
        send=False,
    )
    path = anki.export_apkg().path
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        assert "collection.anki2" in names
        media = json.loads(archive.read("media"))
        assert card["media"]["audio"]["filename"] in media.values()
        collection = tmp_path / "collection.anki2"
        collection.write_bytes(archive.read("collection.anki2"))
    with sqlite3.connect(collection) as db:
        note = db.execute("select flds from notes").fetchone()[0].split("\x1f")
    fields = dict(zip(note_type.FIELDS, note))
    assert fields["Word"] == "公園" and fields["Word with reading"] == "公園[gong1 yuan2]"
    assert fields["Word audio"] == f"[sound:{card['media']['audio']['filename']}]" and fields["Language"].startswith(
        "zh"
    )
    assert anki.get_card(card["id"])["status"] == "exported"
    with pytest.raises(anki.AnkiError, match="no cards"):
        anki.export_apkg()


@pytest.fixture
def offline(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(http, "get", refuse)


LINKED_AUDIO = {"audio": {"url": "https://example.org/weather.mp3"}}


def test_export_keeps_a_card_whose_media_is_unavailable(offline):
    pytest.importorskip("genanki")
    ready = anki.create_card("zh", {"word": "公園"}, {}, send=False)
    missing = anki.create_card("zh", {"word": "天氣"}, LINKED_AUDIO, send=False)
    export = anki.export_apkg()
    assert export.left_out == 1
    with zipfile.ZipFile(export.path) as archive:
        assert json.loads(archive.read("media")) == {}
        assert "天氣".encode() not in archive.read("collection.anki2")
    assert anki.get_card(ready["id"])["status"] == "exported"
    left = anki.get_card(missing["id"])
    assert left["status"] == "pending" and "offline" in left["error"]


def test_export_without_any_card_ready_fails(offline):
    pytest.importorskip("genanki")
    anki.create_card("zh", {"word": "天氣"}, LINKED_AUDIO, send=False)
    with pytest.raises(anki.AnkiError, match="offline"):
        anki.export_apkg()


def test_export_leaves_out_a_card_whose_media_file_is_gone():
    pytest.importorskip("genanki")
    sound = {"audio": {"data": "data:audio/mpeg;base64,SUQz", "name": "a.mp3"}}
    card = anki.create_card("zh", {"word": "公園"}, sound, send=False)
    (anki.card_media_dir() / card["media"]["audio"]["filename"]).unlink()
    with pytest.raises(anki.AnkiError, match="missing"):
        anki.export_apkg()
    assert anki.get_card(card["id"])["status"] == "pending"


# These tests cover the HTTP API.


@pytest.fixture
def client(tmp_path):
    from miningcat.interfaces.web import app as web_app
    from miningcat.interfaces.web.jobs import AppState

    app = web_app.create_app(AppState())
    app.testing = True
    return app.test_client()


def test_http_lookup_status_and_cards(client, zh_dict, fake_anki):
    res = client.post("/api/dict/lookup", json={"language": "zh-Hant", "text": "說話"}, headers=HEADERS).get_json()
    assert res["language"] == "zh" and res["entries"][0]["expression"] == "說話"
    assert (
        client.post("/api/dict/lookup", json={"language": "klingon", "text": "x"}, headers=HEADERS).status_code == 400
    )
    # A known reading from a CSV import picks the entry of that pronunciation.
    entry = client.post(
        "/api/dict/lookup", json={"language": "zh", "text": "說話", "reading": "shuo1hua4"}, headers=HEADERS
    ).get_json()["entries"][0]
    assert entry["reading_match"] == 2
    entry = client.post(
        "/api/dict/lookup", json={"language": "zh", "text": "說話", "reading": "shuòhuà"}, headers=HEADERS
    ).get_json()["entries"][0]
    assert entry["reading_match"] == 1
    # Text selected in the page (Shift) gives exactly it, an entry even when no dictionary has it.
    entries = client.post(
        "/api/dict/lookup", json={"language": "zh", "text": "話我", "exact": True}, headers=HEADERS
    ).get_json()["entries"]
    assert len(entries) == 1 and entries[0]["free"] and entries[0]["display_reading"] == ""

    assert client.post(
        "/api/words/status",
        json={"language": "zh", "expression": "說話", "reading": "shuōhuà", "status": "known"},
        headers=HEADERS,
    ).get_json() == {"status": "known"}
    assert client.get("/api/words?language=zh").get_json()["words"][0]["expression"] == "說話"
    assert client.post(
        "/api/words/statuses", json={"language": "zh", "expressions": ["說話", "x"]}, headers=HEADERS
    ).get_json() == {"statuses": {"說話": "known"}}

    setup_chinese_notes()
    card = client.post(
        "/api/cards", json={"language": "zh", "fields": {"word": "我們", "definition": "we"}}, headers=HEADERS
    ).get_json()["card"]
    assert card["status"] == "sent"
    assert client.get("/api/cards?status=sent").get_json()["cards"][0]["expression"] == "我們"
    assert client.get("/api/anki/status").get_json()["connected"] is True
    assert (
        client.post("/api/anki/deck", json={"language": "zh"}, headers=HEADERS)
        .get_json()["deck"]
        .endswith(" - MiningCat")
    )
    installed = client.post("/api/anki/note-type", json={"language": "zh"}, headers=HEADERS).get_json()
    assert installed["model"] == "MiningCat"
    assert (
        client.get("/api/anki/fields?model=MiningCat&language=zh").get_json()["guess"]["Sentence"]
        == "{sentence_readings}"
    )
    fields = client.get("/api/anki/fields?model=Basic").get_json()
    assert fields["guess"] == {"Front": "{word}", "Back": "{definition}"}
    fake_anki.add_existing("Mining::Japanese", "Basic", {"Front": "猫", "Back": "cat"})
    assert client.get("/api/anki/deck-fields?deck=Mining::Japanese").get_json()["fields"] == ["Front", "Back"]
    assert client.get("/api/anki/deck-fields?deck=Default").get_json()["fields"] == []
    assert client.get("/settings/").status_code == 302  # No language is studied yet, so the home page asks for it.
    client.post("/api/profile", json={"language": "zh"}, headers=HEADERS)
    assert client.get("/settings/").status_code == 200


def test_http_words_limit(client):
    for word in ("公園", "天氣"):
        words.set_status("zh", word, "", "known")
    assert len(client.get("/api/words?limit=1").get_json()["words"]) == 1
    assert client.get("/api/words?limit=-1").get_json()["words"] == []
    res = client.get("/api/words?limit=abc")
    assert res.status_code == 400 and "number" in res.get_json()["error"]


def test_http_export_tells_how_many_cards_were_left_out(client, offline):
    pytest.importorskip("genanki")
    anki.create_card("zh", {"word": "公園"}, {}, send=False)
    anki.create_card("zh", {"word": "天氣"}, LINKED_AUDIO, send=False)
    res = client.post("/api/cards/export", json={"language": "zh"}, headers=HEADERS)
    assert res.status_code == 200 and res.headers["X-MiningCat-Left-Out"] == "1"
    # Only the card without its media is left.
    res = client.post("/api/cards/export", json={}, headers=HEADERS)
    assert res.status_code == 400 and "offline" in res.get_json()["error"]


def test_http_anki_unavailable(client):
    anki.save_config({"url": "http://127.0.0.1:9"})
    res = client.post("/api/anki/sync", json={}, headers=HEADERS)
    assert res.status_code == 503 and res.get_json()["unavailable"] is True


def test_http_dictionary_import(client, tmp_path):
    import time

    data = make_dictionary(tmp_path / "zh.zip", "Upload", ZH_TERMS).read_bytes()
    res = client.post(
        "/api/dict/import",
        data={"file": (io.BytesIO(data), "zh.zip"), "language": ""},
        headers=HEADERS,
        content_type="multipart/form-data",
    ).get_json()
    assert res["language"] == "zh"
    for _ in range(100):
        job = client.get(f"/api/dict/import/{res['job']}").get_json()
        if job["done"]:
            break
        time.sleep(0.05)
    assert job["error"] is None
    assert client.get("/api/dict").get_json()["dictionaries"][0]["title"] == "Upload"


# These tests cover word colours, from segmentation.

from miningcat.application.mining import segmentation


@pytest.fixture(autouse=True)
def _fresh_segmentation():
    segmentation.clear_cache()
    yield
    segmentation.clear_cache()


def words_of(language, text):
    return [
        (text[start : start + length], headword) for start, length, headword in segmentation.segment(language, text)
    ]


def test_chinese_longest_words(zh_dict):
    assert words_of("zh", "我們說話，他說。") == [("我們", "我們"), ("說話", "說話"), ("他", None), ("說", "說")]


def test_no_word_spans_two_paragraphs(zh_dict):
    assert words_of("zh", "我\n們") == [("我", None), ("們", None)]


def test_japanese_deinflection_and_rare_words(tmp_path):
    terms = [
        ["食べる", "たべる", "v1", "v1", 100, ["to eat"], 1, ""],
        ["名前", "なまえ", "n", "", 100, ["name"], 2, ""],
        ["は", "は", "prt", "", 100, ["topic"], 3, ""],
        ["未だ", "まだ", "1 adv uk", "", 100, ["yet"], 4, ""],
        ["浜", "はま", "1 n", "", 100, ["beach"], 5, ""],
        ["浜", "はま", "2 n uk", "", 100, ["beach (kana)"], 5, ""],
        ["はま", "はま", "n", "", -500, ["rare word"], 6, ""],
        ["ハマ", "ハマ", "n", "", 100, ["Hama"], 7, ""],
        ["無い", "ない", "adj-i", "adj-i", 100, ["nonexistent"], 8, ""],
        ["だ", "だ", "cop", "", 100, ["copula"], 9, ""],
    ]
    dictionaries.import_dictionary(make_dictionary(tmp_path / "ja.zip", "JMdict", terms))
    # The usual kana まだ beats the rare はま, and hiragana は+ま isn't the katakana word ハマ.
    assert words_of("ja", "名前はまだ無い") == [("名前", "名前"), ("は", "は"), ("まだ", "未だ"), ("無い", "無い")]
    assert words_of("ja", "食べていた")[0] == ("食べていた", "食べる")


def test_words_with_spaces_and_expressions(tmp_path):
    terms = [
        ["manger", "", "v", "v", 0, ["to eat"], 1, ""],
        ["pomme de terre", "", "n", "", 0, ["potato"], 2, ""],
        ["pomme", "", "n", "", 0, ["apple"], 3, ""],
    ]
    dictionaries.import_dictionary(make_dictionary(tmp_path / "fr.zip", "Wiktionnaire", terms), language="fr")
    assert words_of("fr", "Nous mangeons une pomme de terre. Pomme\nde terre") == [
        ("Nous", None),
        ("mangeons", "manger"),
        ("une", None),
        ("pomme de terre", "pomme de terre"),
        ("Pomme", "pomme"),
        ("de", None),
        ("terre", None),
    ]


def test_segmentation_follows_dictionary_changes(tmp_path, zh_dict):
    assert words_of("zh", "說話") == [("說話", "說話")]
    dictionaries.update_dictionary(zh_dict["id"], enabled=False)
    assert words_of("zh", "說話") == []


def test_colours_use_the_saved_form(zh_dict):
    preferences.set_chinese_script_preference("zh", "traditional")
    words.set_status("zh", "說話", "", "learning")
    result = segmentation.colour("zh", "说话，说话")
    assert result["words"] == [{"headword": "说话", "form": "說話", "status": "learning", "rank": None}]
    assert result["tokens"] == [[0, 2, 0], [3, 2, 0]]


def test_http_segment(client, zh_dict):
    words.set_status("zh", "我們", "", "known")
    res = client.post(
        "/api/words/segment", json={"language": "zh-Hant", "text": "我們說話"}, headers=HEADERS
    ).get_json()
    assert res["language"] == "zh"
    assert [word["status"] for word in res["words"]] == ["known", "new"]
    assert client.post("/api/words/segment", json={"language": "zh", "text": 3}, headers=HEADERS).status_code == 400
    assert (
        client.post(
            "/api/words/segment", json={"language": "zh", "text": "x" * (2_000_001)}, headers=HEADERS
        ).status_code
        == 400
    )


# These tests cover zhuyin.


def test_readings_shown_in_the_chosen_system():
    preferences.set_reading_system("zh", "pinyin")
    assert words.display_reading("zh", "行", "ㄒㄧㄥˊ") == "xíng"  # A zhuyin dictionary is read in pinyin.
    preferences.set_reading_system("zh", "zhuyin")
    assert words.display_reading("zh", "行", "xing2") == "ㄒㄧㄥˊ"
    assert words.display_reading("zh", "行", "ㄒㄧㄥˊ") == "ㄒㄧㄥˊ"


def test_zhuyin_field_of_a_card():
    setup = {"fields": {"Hanzi": "{word}", "Zhuyin": "{zhuyin}"}}
    fields = {"word": "說話", "reading": "shuōhuà"}
    assert anki.note_fields(setup, fields, {}, "zh") == {"Hanzi": "說話", "Zhuyin": "ㄕㄨㄛ ㄏㄨㄚˋ"}
    assert anki.note_fields(setup, fields, {}, "ja")["Zhuyin"] == ""


# These tests cover Korean.

from miningcat.domain.text import hangul


@pytest.mark.parametrize(
    "text, jamo",
    [
        ("한글", "ㅎㅏㄴㄱㅡㄹ"),
        ("와", "ㅇㅗㅏ"),
        ("값", "ㄱㅏㅂㅅ"),
        ("먹었다", "ㅁㅓㄱㅇㅓㅆㄷㅏ"),
        ("ㄳ ㅘ a", "ㄱㅅ ㅗㅏ a"),
    ],
)
def test_hangul_round_trip(text, jamo):
    assert hangul.disassemble(text) == jamo
    assert hangul.assemble(jamo) == text


def test_hangul_assembles_partial_jamo():
    assert hangul.assemble("ㅁㅓㄱㄷㅏ") == "먹다"
    assert hangul.assemble("ㄱㅏㅂㅅㅇㅣ") == "값이"
    assert hangul.assemble("ㅗㅏ") == "ㅘ"
    assert hangul.assemble("ㄹㄱ") == "ㄺ"


def test_korean_deinflection():
    transformer = transformer_for("ko")
    for inflected, base in (("먹었다", "먹다"), ("갔어요", "가다"), ("예뻤다", "예쁘다"), ("공부했습니다", "공부하다")):
        assert base in {result.text for result in transformer.transform(inflected)}


@pytest.fixture
def ko_dict(tmp_path):
    terms = [
        ["친구", "", "n", "n", 0, ["friend"], 1, ""],
        ["밥", "", "n", "n", 0, ["rice"], 2, ""],
        ["밥다", "", "v dialect", "v", 0, ["(dialect) a verb"], 3, ""],
        ["먹다", "", "v", "v", 0, ["to eat"], 4, ""],
        ["와", "", "intj", "intj", 0, ["wow"], 5, ""],
    ]
    return dictionaries.import_dictionary(make_dictionary(tmp_path / "ko.zip", "Korean", terms), language="ko")


def test_korean_segmentation_splits_particles(ko_dict):
    assert words_of("ko", "친구와 밥을 먹었어요") == [("친구", "친구"), ("밥", "밥"), ("먹었어요", "먹다")]


def test_korean_lookup_finds_the_word_before_its_particle(ko_dict):
    entries = lookup.lookup("ko", "친구와 같이")["entries"]
    assert entries[0]["expression"] == "친구"
    entries = lookup.lookup("ko", "먹었어요")["entries"]
    assert entries[0]["expression"] == "먹다" and entries[0]["inflections"]


# These tests cover character dictionaries.


def make_kanji_dictionary(path, title, rows, meta=None):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("index.json", json.dumps({"title": title, "revision": "1", "format": 3}))
        archive.writestr("kanji_bank_1.json", json.dumps(rows, ensure_ascii=False))
        if meta:
            archive.writestr("kanji_meta_bank_1.json", json.dumps(meta, ensure_ascii=False))
    return path


def test_kanji_dictionary_import_and_lookup(tmp_path, ja_dict):
    path = make_kanji_dictionary(
        tmp_path / "kanji.zip",
        "KANJIDIC",
        [
            [
                "食",
                "ショク ジキ",
                "く.う た.べる",
                "jouyou",
                ["eat", "food"],
                {"strokes": "9", "grade": "2", "skip": "2-2-7"},
            ],
            ["食べ物", "", "", "", ["a whole word: skipped"], {}],
        ],
        meta=[["食", "freq", 328]],
    )
    info = dictionaries.import_dictionary(path)
    assert info["language"] == "ja" and info["kanji_count"] == 1 and info["term_count"] == 0
    entry = lookup.lookup("ja", "食べる")["entries"][0]
    assert entry["characters"] == [
        {
            "character": "食",
            "entries": [
                {
                    "onyomi": ["ショク", "ジキ"],
                    "kunyomi": ["く.う", "た.べる"],
                    "meanings": ["eat", "food"],
                }
            ],
            "stats": {"strokes": "9", "grade": "2"},
            "frequencies": ["KANJIDIC 328"],
        }
    ]
    dictionaries.delete_dictionary(info["id"])
    assert lookup.lookup("ja", "食べる")["entries"][0]["characters"] == []


def test_unihan_only_fills_in_what_the_other_character_dictionaries_lack(tmp_path, ja_dict):
    dictionaries.import_dictionary(
        make_kanji_dictionary(
            tmp_path / "kanji.zip", "KANJIDIC", [["食", "ショク", "た.べる", "", ["eat"], {"strokes": "9"}]]
        )
    )
    unihan_rows = [
        ["食", "", "", "unihan", ["eat", "meal"], {"strokes": "10", "traditional": "飠"}],
        ["物", "", "", "unihan", ["thing"], {"strokes": "8"}],
    ]
    dictionaries.import_dictionary(make_kanji_dictionary(tmp_path / "unihan.zip", "Unihan", unihan_rows), language="ja")
    food, thing = lookup.lookup("ja", "食べ物")["entries"][0]["characters"]
    # These are KANJIDIC's readings and meanings, its stroke count first, and Unihan's other figures.
    assert food["entries"] == [{"onyomi": ["ショク"], "kunyomi": ["た.べる"], "meanings": ["eat"]}]
    assert food["stats"] == {"strokes": "9", "traditional": "飠"}
    # For a character KANJIDIC lacks, Unihan's meanings are used.
    assert thing["entries"] == [{"onyomi": [], "kunyomi": [], "meanings": ["thing"]}]


def test_character_readings_in_the_users_reading_system(tmp_path, zh_dict):
    dictionaries.import_dictionary(
        make_kanji_dictionary(
            tmp_path / "hanzi.zip",
            "Hanzi",
            [
                ["說", "shuō", "", "", ["to speak"], {}],
                ["說", "shuō", "", "", ["to speak", "to explain"], {}],
                ["說", "shuì", "", "", ["to persuade"], {}],
            ],
        ),
        language="zh",
    )
    preferences.set_reading_system("zh", "zhuyin")
    (sheet,) = lookup.lookup("zh", "說")["entries"][0]["characters"]
    # One reading has its meanings merged.
    assert sheet["entries"] == [
        {"onyomi": ["ㄕㄨㄛ"], "kunyomi": [], "meanings": ["to speak", "to explain"]},
        {"onyomi": ["ㄕㄨㄟˋ"], "kunyomi": [], "meanings": ["to persuade"]},
    ]


def test_korean_words_get_their_hanja_and_its_characters(tmp_path):
    head = {
        "tag": "div",
        "data": {"class": "head"},
        "content": [{"tag": "span", "data": {"class": "origin"}, "content": "學校"}],
    }
    sense = {"tag": "div", "data": {"class": "sense"}, "content": "school"}
    krdict = [
        [
            "학교",
            "",
            "n",
            "n",
            0,
            [{"type": "structured-content", "content": {"tag": "div", "content": [head, sense]}}],
            1,
            "",
        ],
        [
            "컴퓨터",
            "",
            "n",
            "n",
            0,
            [
                {
                    "type": "structured-content",
                    "content": [{"tag": "span", "data": {"class": "origin"}, "content": "computer"}, "computer"],
                }
            ],
            2,
            "",
        ],
        ["學校", "학교", "n", "n", 0, [{"type": "structured-content", "content": [head, sense]}], 3, ""],
    ]
    dictionaries.import_dictionary(make_dictionary(tmp_path / "ko.zip", "KRDICT", krdict), language="ko")
    dictionaries.import_dictionary(
        make_kanji_dictionary(
            tmp_path / "unihan.zip", "Unihan", [["學", "학", "", "unihan", ["learning"], {"hanja": "basic"}]]
        ),
        language="ko",
    )
    entry = lookup.lookup("ko", "학교")["entries"][0]
    assert entry["hanja"] == "學校"
    assert [character["character"] for character in entry["characters"]] == ["學"]
    assert entry["characters"][0]["entries"][0]["onyomi"] == ["학"]
    # KRDICT's words written in hanja have the word's characters.
    written = lookup.lookup("ko", "學校")["entries"][0]
    assert written["hanja"] == "" and [character["character"] for character in written["characters"]] == ["學"]
    # A loanword's origin isn't hanja.
    assert lookup.lookup("ko", "컴퓨터")["entries"][0]["hanja"] == ""


def test_hanzi_dictionary_language_from_pinyin(tmp_path):
    path = make_kanji_dictionary(
        tmp_path / "hanzi.zip",
        "Hanzi",
        [["說", "shuō", "", "", ["to speak"], {}], ["話", "huà", "", "", ["speech"], {}]],
    )
    assert dictionaries.inspect(path)["language"] == "zh"


def test_empty_dictionary_is_refused(tmp_path):
    path = tmp_path / "empty.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "index.json", json.dumps({"title": "Empty", "revision": "1", "format": 3, "sourceLanguage": "ja"})
        )
    with pytest.raises(dictionaries.DictionaryError, match="no terms"):
        dictionaries.import_dictionary(path)


def test_old_databases_get_new_columns(tmp_path, monkeypatch):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE dictionaries (id INTEGER PRIMARY KEY, title TEXT NOT NULL, revision TEXT, language TEXT NOT NULL,"
        " target_language TEXT, author TEXT, url TEXT, description TEXT, attribution TEXT, enabled INTEGER NOT NULL DEFAULT 1,"
        " priority INTEGER NOT NULL DEFAULT 0, term_count INTEGER NOT NULL DEFAULT 0, meta_count INTEGER NOT NULL DEFAULT 0,"
        " imported REAL NOT NULL)"
    )
    conn.commit()
    conn.close()
    with Database(lambda: path).session() as conn:
        assert "kanji_count" in {row[1] for row in conn.execute("PRAGMA table_info(dictionaries)")}


# These tests cover pronunciations and word audio.


def test_pitch_and_ipa_in_lookups(tmp_path, ja_dict):
    path = tmp_path / "pitch.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "index.json", json.dumps({"title": "Pitch", "revision": "1", "format": 3, "sourceLanguage": "ja"})
        )
        archive.writestr(
            "term_meta_bank_1.json",
            json.dumps(
                [
                    ["食べる", "pitch", {"reading": "たべる", "pitches": [{"position": 2}, {"position": "LHL"}]}],
                    ["食べる", "pitch", {"reading": "くべる", "pitches": [{"position": 0}]}],
                    ["食べる", "ipa", {"reading": "たべる", "transcriptions": [{"ipa": "[ta̠bɛ̝ɾɯ̟ᵝ]"}]}],
                ],
                ensure_ascii=False,
            ),
        )
    dictionaries.import_dictionary(path)
    entry = lookup.lookup("ja", "食べる")["entries"][0]
    assert entry["pronunciations"] == [
        {"dictionary": "Pitch", "reading": "たべる", "pitches": [2, "LHL"], "patterns": ["kifuku", ""]},
        {"dictionary": "Pitch", "reading": "たべる", "ipa": ["[ta̠bɛ̝ɾɯ̟ᵝ]"]},
    ]
    # A verb's card takes the kifuku accent (食[た;k2]べる).
    assert entry["conjugated"] and entry["pitch"] == "k2"


import urllib.parse

from miningcat.application.mining import translation, word_audio
from miningcat.infrastructure.word_audio.japanesepod101 import JapanesePod101Source
from miningcat.infrastructure.word_audio.wikimedia import is_language_file


@pytest.fixture
def fake_web(monkeypatch):
    """Answers word_audio's requests from a table: {url prefix: bytes or dict}."""
    answers = {}

    def get(url, params=None):
        full = f"{url}?{urllib.parse.urlencode(params)}" if params else url
        for prefix, answer in answers.items():
            if prefix in full:
                if isinstance(answer, Exception):
                    raise answer
                return answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        return json.dumps({}).encode()

    monkeypatch.setattr(word_audio, "finder", word_audio.WordAudioFinder(get))
    return answers


def test_japanesepod101_skips_its_missing_clip(fake_web, monkeypatch):
    import hashlib

    fake_web["languagepod101"] = b"real audio"
    assert word_audio.sources("ja", "食べる", "たべる")[0]["name"] == "JapanesePod101"
    missing = b"missing clip"
    monkeypatch.setattr(JapanesePod101Source, "MISSING_SHA256", hashlib.sha256(missing).hexdigest())
    fake_web["languagepod101"] = missing
    word_audio.finder.clear_cache()
    assert word_audio.sources("ja", "食べる", "たべる") == []


def test_wiktionary_and_lingua_libre(fake_web):
    fake_web["prop=images"] = {
        "query": {
            "pages": {
                "1": {
                    "images": [
                        {"title": "File:Fr-manger.ogg"},
                        {"title": "File:en-uk-manger.ogg"},
                        {"title": "File:Manger.jpg"},
                    ]
                }
            }
        }
    }
    fake_web["list=search"] = {
        "query": {
            "search": [
                {"title": "File:LL-Q150 (fra)-Pamputt-manger.wav"},
                {"title": "File:LL-Q150 (fra)-Pamputt-manger des pommes.wav"},
                {"title": "File:LL-Q1860 (eng)-X-manger.wav"},
            ]
        }
    }
    fake_web["prop=imageinfo"] = {
        "query": {
            "pages": {
                "1": {
                    "title": "File:Fr-manger.ogg",
                    "imageinfo": [{"url": "https://upload.wikimedia.org/wikipedia/commons/9/90/Fr-manger.ogg"}],
                },
                "2": {
                    "title": "File:LL-Q150 (fra)-Pamputt-manger.wav",
                    "imageinfo": [
                        {
                            "url": "https://upload.wikimedia.org/wikipedia/commons/1/19/LL-Q150_%28fra%29-Pamputt-manger.wav?utm=x"
                        }
                    ],
                },
            }
        }
    }
    assert word_audio.sources("fr", "manger") == [
        {
            "name": "Wiktionary",
            "url": "https://upload.wikimedia.org/wikipedia/commons/transcoded/9/90/Fr-manger.ogg/Fr-manger.ogg.mp3",
        },
        {
            "name": "Lingua Libre (Pamputt)",
            "url": "https://upload.wikimedia.org/wikipedia/commons/transcoded/1/19/LL-Q150_%28fra%29-Pamputt-manger.wav/LL-Q150_%28fra%29-Pamputt-manger.wav.mp3",
        },
    ]


def test_mandarin_audio_excludes_other_chinese_languages():
    assert is_language_file("File:Zh-xièxie.ogg", "zh")
    assert not is_language_file("File:Zh-wuu-謝謝.opus", "zh")
    assert is_language_file("File:Zh-yue-你好.opus", "yue")


def test_mandarin_audio_of_the_reading():
    from miningcat.application.mining.word_audio import _for_reading

    found = [
        {"name": "Wiktionary", "url": "https://x/Zh-zh%C3%B2ng.ogg/Zh-zh%C3%B2ng.ogg.mp3"},
        {
            "name": "Lingua Libre",
            "url": "https://x/LL-Q9192_%28cmn%29-A-%E4%B8%AD.wav/LL-Q9192_%28cmn%29-A-%E4%B8%AD.wav.mp3",
        },
        {"name": "Wiktionary", "url": "https://x/Zh-zh%C5%8Dng.ogg/Zh-zh%C5%8Dng.ogg.mp3"},
    ]
    # For 中 zhōng its recording comes first, zhòng's is left out, and the one named after the characters is kept.
    assert [sound["url"] for sound in _for_reading(found, "ㄓㄨㄥ")] == [found[2]["url"], found[1]["url"]]


def test_offline_audio_is_retried(fake_web):
    import urllib.error

    fake_web["wiktionary"] = urllib.error.URLError("offline")
    fake_web["commons"] = urllib.error.URLError("offline")
    assert word_audio.sources("ko", "먹다") == []
    assert not word_audio.finder.is_cached("ko", "먹다")


def test_http_word_audio(client, monkeypatch):
    monkeypatch.setattr(
        word_audio, "sources", lambda language, expression, reading: [{"name": "X", "url": f"https://x/{expression}"}]
    )
    assert client.get("/api/dict/audio?language=fr&expression=manger").get_json() == {
        "sources": [{"name": "X", "url": "https://x/manger"}]
    }
    assert client.get("/api/dict/audio?language=fr").status_code == 400


def test_tts_voices_by_language():
    from miningcat.application.mining import sentence_tts

    anki.save_config({"tts_use_edge": False})
    assert sentence_tts.voices("zh") == {"voices": [], "default": ""}  # There is no OmniVoice, and Edge isn't used.
    assert sentence_tts.voices("nan")["default"] == "nan-TW-MmsTaigi"  # This is a local voice.
    anki.save_config({"tts_use_edge": True})  # This is the default.
    zh = sentence_tts.voices("zh")
    assert zh["default"] == "zh-TW-HsiaoChenNeural" and "zh-CN-XiaoxiaoNeural" in [
        voice["id"] for voice in zh["voices"]
    ]
    assert sentence_tts.voices("yue")["voices"][0]["id"].startswith("zh-HK-")
    assert sentence_tts.voices("ru")["default"] == "ru-RU-SvetlanaNeural"
    assert sentence_tts.voices("uk")["default"] == "uk-UA-PolinaNeural"
    assert sentence_tts.voices("cs")["default"] == "cs-CZ-VlastaNeural"
    assert sentence_tts.voices("nl")["default"] == "nl-NL-FennaNeural"
    assert sentence_tts.voices("ar") == {"voices": [], "default": ""}


def test_http_sentence_tts(client, monkeypatch):
    from miningcat.application.mining import sentence_tts

    monkeypatch.setattr(
        sentence_tts, "tts", types.SimpleNamespace(synthesize=lambda text, voice: f"{voice}:{text}".encode())
    )
    anki.save_config({"tts_use_edge": True})
    assert client.get("/api/tts/voices?language=ja").get_json()["default"] == "ja-JP-NanamiNeural"
    res = client.post(
        "/api/tts", json={"language": "zh", "text": " 位處大陸\n中央 ", "voice": "zh-TW-YunJheNeural"}, headers=HEADERS
    )
    assert res.status_code == 200
    assert base64.b64decode(res.get_json()["data"].split(",", 1)[1]) == "zh-TW-YunJheNeural:位處大陸 中央".encode()
    assert res.get_json()["notice"] == ""
    assert (
        client.post(
            "/api/tts", json={"language": "zh", "text": "x", "voice": "ja-JP-NanamiNeural"}, headers=HEADERS
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/tts", json={"language": "zh", "text": "  ", "voice": "zh-TW-YunJheNeural"}, headers=HEADERS
        ).status_code
        == 400
    )


def test_default_tag_is_mining_cat():
    anki.save_config({"notes": {"zh": {"deck": "D", "model": "M", "fields": {}}}})
    assert anki.get_config()["notes"]["zh"]["tags"] == "mining-cat"
    # Cards set up with the old default tag get the new one.
    config = anki.get_config()
    config["notes"]["zh"]["tags"] = "miningcat"
    settings.set("anki", config)
    assert anki.get_config()["notes"]["zh"]["tags"] == "mining-cat"


def test_sentence_voice_from_settings(client):
    from miningcat.application.mining import sentence_tts

    anki.save_config({"tts_use_edge": True})
    assert sentence_tts.default_voice("zh") == "zh-TW-HsiaoChenNeural"
    anki.save_config({"tts_voices": {"zh": "zh-CN-YunxiNeural", "ja": ""}})
    assert sentence_tts.default_voice("zh") == "zh-CN-YunxiNeural"
    assert sentence_tts.default_voice("ja") == ""  # There is no automatic reading.
    anki.save_config({"tts_voices": {"zh": "fr-FR-HenriNeural"}})  # This is not a Mandarin voice.
    assert sentence_tts.default_voice("zh") == "zh-TW-HsiaoChenNeural"
    assert client.get("/api/tts/voices?language=ja").get_json()["chosen"] == ""


def test_local_voice_preloaded_with_the_voices(client, monkeypatch):
    from miningcat.infrastructure.speech import mms_tts

    preloaded = []
    monkeypatch.setattr(mms_tts, "preload", preloaded.append)
    anki.save_config({"tts_use_edge": True})
    assert client.get("/api/tts/voices?language=nan").get_json()["chosen"] == "nan-TW-MmsTaigi"
    client.get("/api/tts/voices?language=ja")
    assert preloaded == ["nan-TW-MmsTaigi", "ja-JP-NanamiNeural"]  # The preload() call ignores the Edge voices.


@pytest.fixture
def fake_omnivoice(monkeypatch):
    """OmniVoice installed: the sentences it read ([(text, language, steps)]), and what it read them as."""
    from miningcat.infrastructure.speech import omnivoice_tts

    read = []
    monkeypatch.setattr(omnivoice_tts, "installed", lambda: True)
    monkeypatch.setattr(
        omnivoice_tts,
        "synthesize_mp3",
        lambda text, language, steps: read.append((text, language, steps)) or f"omni:{text}".encode(),
    )
    monkeypatch.setattr(omnivoice_tts, "preload", lambda: read.append("preload"))
    return read


def test_omnivoice_voices(fake_omnivoice):
    from miningcat.application.mining import sentence_tts

    # Only OmniVoice's, unless the settings use edge-tts (the default).
    anki.save_config({"tts_use_edge": False})
    assert sentence_tts.voices("zh") == {
        "voices": [{"id": "zh-OmniVoice", "label": "OmniVoice - Mandarin (local)"}],
        "default": "zh-OmniVoice",
    }
    assert [voice["id"] for voice in sentence_tts.voices("yue")["voices"]] == ["yue-OmniVoice"]
    assert [voice["id"] for voice in sentence_tts.voices("nan")["voices"]] == ["nan-TW-MmsTaigi", "nan-OmniVoice"]
    anki.save_config({"tts_use_edge": True})
    zh = sentence_tts.voices("zh")
    assert zh["default"] == "zh-TW-HsiaoChenNeural"  # Edge's voice comes first because it is faster.
    assert [voice["id"] for voice in zh["voices"]].count(
        "zh-OmniVoice"
    ) == 1  # There is one voice per language, whatever the variants.
    anki.save_config({"tts_voices": {"zh": "zh-CN-YunxiNeural"}, "tts_use_edge": False})
    assert sentence_tts.default_voice("zh") == "zh-OmniVoice"  # Edge's voice comes back with edge-tts.


def test_omnivoice_reads_its_voices(client, monkeypatch, fake_omnivoice):
    from miningcat.application.mining import sentence_tts

    monkeypatch.setattr(
        sentence_tts, "tts", types.SimpleNamespace(synthesize=lambda text, voice: pytest.fail("Edge used"))
    )
    anki.save_config({"tts_use_edge": False})
    assert sentence_tts.synthesize("zh", "位處大陸", "zh-OmniVoice") == sentence_tts.Speech("omni:位處大陸".encode())
    anki.save_config({"tts_steps": 32})
    assert sentence_tts.synthesize("nan", "我欲食飯", "nan-OmniVoice") == sentence_tts.Speech("omni:我欲食飯".encode())
    assert fake_omnivoice == [("位處大陸", "zh", 8), ("我欲食飯", "nan", 32)]
    with pytest.raises(sentence_tts.TtsError, match="Unknown voice"):
        sentence_tts.synthesize("zh", "位處大陸", "zh-TW-HsiaoChenNeural")  # The edge-tts package isn't used.
    fake_omnivoice.clear()
    assert client.get("/api/tts/voices?language=fr").get_json()["chosen"] == "fr-OmniVoice"
    assert fake_omnivoice == ["preload"]  # It loads while the card is made.


def test_omnivoice_takes_over_when_edge_fails(monkeypatch, fake_omnivoice):
    from miningcat.application.mining import sentence_tts

    def edge_down(text, voice):
        raise RuntimeError("403, message='Invalid response status'")

    monkeypatch.setattr(sentence_tts, "tts", types.SimpleNamespace(synthesize=edge_down))
    anki.save_config({"tts_use_edge": True})
    speech = sentence_tts.synthesize("fr", "Bonjour", "fr-FR-DeniseNeural")
    assert speech.audio == b"omni:Bonjour"
    assert "OmniVoice" in speech.notice  # The user is told another voice read it.
    monkeypatch.setattr(sentence_tts, "tts", types.SimpleNamespace(synthesize=lambda text, voice: b"edge"))
    assert sentence_tts.synthesize("fr", "Bonjour", "fr-FR-DeniseNeural") == sentence_tts.Speech(
        b"edge"
    )  # Edge comes first when it works.
    assert fake_omnivoice == [("Bonjour", "fr", 8)]


def test_http_sentence_tts_tells_when_omnivoice_took_over(client, monkeypatch, fake_omnivoice):
    from miningcat.application.mining import sentence_tts

    def edge_down(text, voice):
        raise RuntimeError("403, message='Invalid response status'")

    monkeypatch.setattr(sentence_tts, "tts", types.SimpleNamespace(synthesize=edge_down))
    anki.save_config({"tts_use_edge": True})
    res = client.post(
        "/api/tts", json={"language": "fr", "text": "Bonjour", "voice": "fr-FR-DeniseNeural"}, headers=HEADERS
    )
    assert base64.b64decode(res.get_json()["data"].split(",", 1)[1]) == b"omni:Bonjour"
    assert "OmniVoice" in res.get_json()["notice"]


def test_edge_failure_without_omnivoice(monkeypatch):
    from miningcat.application.mining import sentence_tts

    monkeypatch.setattr(sentence_tts, "tts", types.SimpleNamespace(synthesize=lambda text, voice: b""))
    anki.save_config({"tts_use_edge": True})
    with pytest.raises(sentence_tts.TtsError, match="Edge returned no audio"):
        sentence_tts.synthesize("fr", "Bonjour", "fr-FR-DeniseNeural")
    anki.save_config({"tts_use_edge": False})
    assert sentence_tts.voices("fr") == {"voices": [], "default": ""}  # Settings › Voice offers to install OmniVoice.


def test_local_voice_settings(client, monkeypatch):
    from miningcat.infrastructure.speech import engine_install

    monkeypatch.setattr(engine_install, "installed", lambda engines: False)
    state = client.get("/api/tts/local-voice").get_json()
    assert state == {
        "installed": False,
        "install_command": "make install-omnivoice",
        "steps": [8, 16, 32],
        "chosen_steps": 8,
        "use_edge": True,
    }  # The default is edge-tts.
    assert "mms" not in state
    assert client.get("/api/tts/local-voice?language=nan").get_json()["mms"] == {
        "installed": False,
        "install_command": "make install-taigi",
    }  # This is Taigi's own voice.
    anki.save_config({"tts_use_edge": False, "tts_steps": "16"})
    assert client.get("/api/tts/local-voice").get_json()["chosen_steps"] == 16
    assert anki.get_config()["tts_use_edge"] is False
    with pytest.raises(anki.AnkiError, match="8, 16, 32"):
        anki.save_config({"tts_steps": 12})


def test_new_omnivoice_voice(client, monkeypatch):
    from miningcat.config.paths import paths
    from miningcat.infrastructure.speech import omnivoice_tts

    voice = omnivoice_tts._voice_file("fr")
    voice.parent.mkdir(parents=True)
    voice.write_bytes(b"prompt")
    assert omnivoice_tts._seed("fr") == 0
    assert client.post("/api/tts/new-voice", json={"language": "fr"}, headers=HEADERS).status_code == 200
    assert not voice.exists() and omnivoice_tts._seed("fr") == 1  # Another voice is made up on the next sentence.
    assert voice.parent == paths.user / "voices"


@pytest.fixture
def fake_nllb(monkeypatch):
    nllb = FakeNllb(installed={"nllb-600m"})
    monkeypatch.setattr(translation, "nllb", nllb)
    monkeypatch.setattr(translation, "qwen", FakeQwen(installed=set()))
    return nllb


@pytest.fixture
def fake_qwen(fake_nllb, monkeypatch):
    qwen = FakeQwen(installed={"qwen3-4b"})
    monkeypatch.setattr(translation, "qwen", qwen)
    return qwen


def test_sentence_translation(fake_nllb):
    assert translation.model() == "nllb-600m"
    assert translation.translate("zh", " 我们去\n公园 ") == "[zh>en] 我们去 公园"
    assert translation.translate("zh", "我們去公園") == "[zt>en] 我們去公園"  # These are traditional characters.
    assert translation.translate("yue", "佢哋去飲茶") == "[yue>en] 佢哋去飲茶"
    anki.save_config({"translation_language": "fr"})
    assert translation.translate("ja", "公園") == "[ja>fr] 公園"  # It translates directly, not through English.
    assert translation.translate("fr", "le parc") is None  # It is already in French.
    with pytest.raises(translation.TranslateError, match="no offline translation"):
        translation.translate("nan", "公園")  # This is Taigi.
    anki.save_config({"translation_language": ""})
    assert translation.translate("zh", "公园") is None


def test_translation_model_must_be_downloaded(fake_nllb):
    anki.save_config({"translation_model": "nllb-1.3b"})
    with pytest.raises(translation.TranslateError, match="Settings › Translation"):
        translation.translate("zh", "公園")
    fake_nllb.packages = False
    anki.save_config({"translation_model": "nllb-600m"})
    with pytest.raises(translation.TranslateError, match="make install-translation"):
        translation.translate("zh", "公園")
    assert fake_nllb.batches == []
    with pytest.raises(anki.AnkiError, match="Unknown translation model"):
        anki.save_config({"translation_model": "argos"})


def test_settings_of_argos_are_forgotten(fake_nllb):
    from miningcat.infrastructure.persistence.settings_store import settings

    settings.set("anki", {"translation_engine": "argos", "translation_language": "fr"})
    config = anki.get_config()
    assert "translation_engine" not in config and config["translation_model"] == "nllb-600m"
    assert translation.translate("ja", "公園") == "[ja>fr] 公園"


def test_subtitles_translation(fake_nllb, monkeypatch):
    srt = "1\n00:00:01,000 --> 00:00:02,000\n我們去\n\n2\n00:00:03,000 --> 00:00:04,000\n<i>公園</i>\n\n3\n00:00:05,000 --> 00:00:06,000\n我們去\n"
    steps = []
    translated = translation.translate_srt("zh", srt, lambda done, total: steps.append((done, total)))
    assert translated == (
        "1\n00:00:01,000 --> 00:00:02,000\n[zt>en] 我們去\n\n"
        "2\n00:00:03,000 --> 00:00:04,000\n<i>[zt>en] 公園</i>\n\n"
        "3\n00:00:05,000 --> 00:00:06,000\n[zt>en] 我們去\n"
    )
    assert fake_nllb.batches == [2] and steps == [(2, 2)]  # Each line goes once, all to the engine, in order.
    with pytest.raises(translation.TranslateError, match="already in English"):
        translation.translate_srt("en", "1\n00:00:01,000 --> 00:00:02,000\nHi\n")
    with pytest.raises(translation.TranslateError, match="no text"):
        translation.translate_srt("zh", "")
    anki.save_config({"translation_language": ""})
    with pytest.raises(translation.TranslateError, match="settings"):
        translation.translate_srt("zh", srt)


def test_translation_with_qwen(fake_qwen, fake_nllb):
    anki.save_config({"translation_model": "qwen3-4b"})
    srt = "".join(f"{index}\n00:00:0{index},000 --> 00:00:0{index},500\n第{index}行\n\n" for index in range(1, 6))
    translation.translate_srt("zh", srt)
    assert fake_qwen.batches == [5] and fake_nllb.batches == []  # All the lines go in order, for their context.
    assert translation.translatable("nan")  # These are Taigi's subtitles.
    translation.translate_srt("nan", "1\n00:00:01,000 --> 00:00:02,000\n食飽未\n")

    # The cards' sentences use NLLB, which is fast, unless asked otherwise.
    assert translation.card_model() == "nllb-600m"
    assert translation.translate("ja", "公園") == "[ja>en] 公園" and fake_nllb.batches == [1]
    assert fake_qwen.loaded  # It is still used for the subtitles.
    with pytest.raises(translation.TranslateError, match="no offline translation"):
        translation.translate("nan", "食飽未")  # NLLB has no Taigi.
    fake_nllb.installed_names.add("nllb-1.3b")
    assert translation.card_model() == "nllb-1.3b"  # The larger one was downloaded.
    anki.save_config({"translation_cards_with_context": True})
    assert translation.card_model() == "qwen3-4b" and translation.models()["cards_with_context"]
    assert translation.translate("nan", "食飽未") == "[nan>en] 食飽未" and fake_qwen.batches[-1] == 1

    # Going back to NLLB frees Qwen's memory.
    anki.save_config({"translation_model": "nllb-600m"})
    assert translation.card_model() == "nllb-600m"  # The model of the settings is used, whatever the box.
    translation.translate("ja", "公園")
    assert not fake_qwen.loaded and not translation.translatable("nan")


def test_engine_unloaded_only_when_idle():
    from miningcat.infrastructure.translation.qwen3 import Qwen3

    qwen = Qwen3()
    qwen._loaded = ("qwen3-4b", "model", "tokenizer", "mps")
    with qwen._lock:  # It is translating.
        qwen.unload()
        assert qwen._loaded is not None
    qwen.unload()
    assert qwen._loaded is None


def test_http_translate(client, fake_nllb):
    res = client.get("/api/translate/languages").get_json()
    assert (
        res["chosen"] == "en"
        and "yue" in [language["id"] for language in res["languages"]]
        and "nan" not in [language["id"] for language in res["languages"]]
    )
    res = client.post("/api/translate", json={"language": "zh", "text": "公园"}, headers=HEADERS).get_json()
    assert res == {"translation": "[zh>en] 公园", "target": "en"}
    assert client.post("/api/translate", json={"language": "nan", "text": "公園"}, headers=HEADERS).status_code == 400


def test_translation_models(client, fake_nllb, monkeypatch):
    monkeypatch.setattr(translation, "_install", translation.ModelInstall())
    monkeypatch.setattr(
        translation.threading,
        "Thread",
        lambda target, args=(), **kw: types.SimpleNamespace(start=lambda: target(*args)),
    )
    res = client.get("/api/translate/models").get_json()
    assert res["model"] == "nllb-600m" and res["job"]["state"] == "idle"
    assert [(model["id"], model["installed"], model["context"]) for model in res["models"]] == [
        ("nllb-600m", True, False),
        ("nllb-1.3b", False, False),
        ("qwen3-4b", False, True),
    ]

    # The missing packages come first, then the model.
    pip = []

    def install_packages(name):
        pip.append(name)
        translation._engine(name).packages = True
        return 0

    monkeypatch.setattr(translation.model_install, "install_packages", install_packages)
    fake_nllb.packages = False
    res = client.post("/api/translate/models/nllb-1.3b/install", json={}, headers=HEADERS).get_json()
    assert res["job"]["state"] == "done" and res["job"]["model"] == "nllb-1.3b", res
    assert pip == ["nllb-1.3b"] and fake_nllb.installed("nllb-1.3b")
    translation.qwen.packages = False
    client.post("/api/translate/models/qwen3-4b/install", json={}, headers=HEADERS)
    assert pip[-1] == "qwen3-4b" and translation.qwen.installed("qwen3-4b")  # These are Qwen's packages.
    assert (
        client.post("/api/translate/models/nllb-1.3b/install", json={}, headers=HEADERS).status_code == 400
    )  # It is already there.
    assert client.post("/api/translate/models/argos/install", json={}, headers=HEADERS).status_code == 400

    res = client.post("/api/translate/models/nllb-600m/delete", json={}, headers=HEADERS).get_json()
    assert [(model["id"], model["installed"]) for model in res["models"]] == [
        ("nllb-600m", False),
        ("nllb-1.3b", True),
        ("qwen3-4b", True),
    ]
    assert client.post("/api/translate/models/nllb-600m/delete", json={}, headers=HEADERS).status_code == 400

    # A failed install is reported.
    monkeypatch.setattr(translation.model_install, "install_packages", lambda name: 1)
    fake_nllb.packages = False
    res = client.post("/api/translate/models/nllb-600m/install", json={}, headers=HEADERS).get_json()
    assert res["job"]["state"] == "error" and "pip" in res["job"]["error"]


def test_zhuyin_readings(client, zh_dict, fake_anki):
    lookup_entry = lambda: client.post(
        "/api/dict/lookup", json={"language": "zh", "text": "說話"}, headers=HEADERS
    ).get_json()["entries"][0]
    assert lookup_entry()["display_reading"] == "shuōhuà"
    assert (
        client.post("/api/mining/reading", json={"language": "zh", "system": "zhuyin"}, headers=HEADERS).status_code
        == 200
    )
    assert client.get("/api/mining/languages").get_json()["readings"] == {"zh": "zhuyin", "nan": "tailo"}
    entry = lookup_entry()
    assert entry["reading"] == "shuōhuà" and entry["display_reading"] == "ㄕㄨㄛ ㄏㄨㄚˋ"
    assert (
        client.post("/api/mining/reading", json={"language": "ja", "system": "zhuyin"}, headers=HEADERS).status_code
        == 400
    )

    # The card shows zhuyin, while the word stays identified by its pinyin.
    setup_chinese_notes()
    card = client.post(
        "/api/cards",
        json={
            "language": "zh",
            "key_reading": "shuōhuà",
            "fields": {"word": "說話", "reading": "ㄕㄨㄛ ㄏㄨㄚˋ", "definition": "to talk"},
        },
        headers=HEADERS,
    ).get_json()["card"]
    assert card["reading"] == "shuōhuà" and card["fields"]["reading"] == "ㄕㄨㄛ ㄏㄨㄚˋ"
    assert fake_anki.notes[card["anki_note_id"]]["fields"]["Zhuyin"] == "ㄕㄨㄛ ㄏㄨㄚˋ"
    assert words.status_of("zh", "說話", "shuōhuà")["status"] == "learning"


def test_script_settings_only_for_studied_languages(client, zh_dict):
    languages = {language["id"]: language for language in client.get("/api/mining/languages").get_json()["languages"]}
    assert languages["zh"]["studied"] and not languages["yue"]["studied"] and not languages["nan"]["studied"]


def test_auto_sync_leaves_the_waiting_cards(fake_anki):
    setup_chinese_notes()
    url = anki.get_config()["url"]
    anki.save_config({"url": "http://127.0.0.1:9"})
    anki.create_card("zh", {"word": "散步", "definition": "walk"}, {})
    anki.save_config({"url": url})
    report = anki.auto_sync()
    assert report["cards"] is None and anki.list_cards("pending")[0]["expression"] == "散步"
    assert anki.auto_sync() == {"skipped": True}  # It was just made.


def test_words_of_deleted_notes_lose_their_status(fake_anki):
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    kept = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "我們"}, interval=40)
    deleted = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "天氣"}, interval=40)
    by_hand = fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "散步"}, interval=3)
    anki.sync()
    words.set_status("zh", "散步", "", "known")  # A status set by hand isn't changed by Anki.
    del fake_anki.notes[deleted], fake_anki.notes[by_hand]
    assert anki.sync()["deleted"] == 1
    assert words.status_of("zh", "天氣")["status"] == "new"
    assert words.status_of("zh", "散步")["status"] == "known" and words.status_of("zh", "我們")["status"] == "known"
    waiting = anki.deleted_words("zh")
    assert [word["expression"] for word in waiting] == ["天氣"] and anki.deleted_words("ja") == []
    # A word deleted while the question is asked waits for the next one.
    words.set_status("zh", "我們", "", "learning", source="anki", anki_note_id=kept)
    del fake_anki.notes[kept]
    anki.sync()
    anki.settle_deleted_words("zh", [waiting[0]["id"]], [waiting[0]["id"]])
    assert words.status_of("zh", "天氣") == {"status": "known", "source": "manual"}
    assert [word["expression"] for word in anki.deleted_words("zh")] == ["我們"]


def test_every_note_deleted(fake_anki):
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "我們"}, interval=40)
    anki.sync()
    fake_anki.notes.clear()
    assert anki.sync()["deleted"] == 1 and words.status_of("zh", "我們")["status"] == "new"


def test_nothing_is_forgotten_in_another_profile(fake_anki):
    anki.save_config({"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi"}]}})
    fake_anki.add_existing("Mining::Chinese", "Chinese (MiningCat test)", {"Hanzi": "我們"}, interval=40)
    anki.sync()
    fake_anki.notes.clear()
    fake_anki.profile = "Someone else"
    assert anki.sync()["deleted"] == 0 and words.status_of("zh", "我們")["status"] == "known"
    # When AnkiConnect can't tell the profile, nothing is forgotten if Anki has none of the notes.
    fake_anki.profile = None
    assert anki.sync()["deleted"] == 0 and words.status_of("zh", "我們")["status"] == "known"
