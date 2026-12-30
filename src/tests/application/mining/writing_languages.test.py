"""The writing cards of the languages other than Mandarin, and what keeps the languages apart."""

import json
import shutil
import zipfile

import fake_ankiconnect
import pytest

from miningcat.application import anki
from miningcat.application.anki import writing, writing_stats
from miningcat.application.mining import lookup, preferences
from miningcat.application.mining.dictionaries import catalog, importer, recommended
from miningcat.domain.cards import note_type
from miningcat.domain.dictionary import recommended as offered
from miningcat.infrastructure.dictionaries import remote
from miningcat.infrastructure.persistence.settings_store import settings


@pytest.fixture
def fake_anki():
    server, fake, url = fake_ankiconnect.serve()
    anki.save_config({"url": url})
    model = anki.update_note_type("zh")["model"]
    for number, language in enumerate(writing.LANGUAGES):
        deck = f"Languages::{language}"
        fake.decks[deck] = 100 + number
        fields = note_type.field_templates(language)
        anki.save_config({"notes": {language: {"deck": deck, "model": model, "fields": fields}}})
    preferences.set_stroke_order("zh", "taiwan")
    yield fake
    server.shutdown()


@pytest.fixture
def install_strokes(tmp_path, monkeypatch):
    """Installs a stroke order that has the given characters, each drawn with a stroke of its own."""

    def install(source_id, language, characters, drawn):
        path = tmp_path / source_id
        lines = [{"character": character, "strokes": [drawn], "medians": [[[0, 0]]]} for character in characters]
        if offered.get(source_id).format == offered.HANJAMASTER:
            with zipfile.ZipFile(path, "w") as archive:
                for line in lines:
                    archive.writestr(f"repository/data/kaiti/{ord(line['character']):X}.json", json.dumps(line))
        else:
            path.write_text("\n".join(json.dumps(line, ensure_ascii=False) for line in lines), encoding="utf-8")
        monkeypatch.setattr(remote, "fetch", lambda _download, target, _progress=None: shutil.copy(path, target))
        return recommended.install(source_id, language, lambda *_: None)

    return install


def yomitan(path, title, terms=(), characters=()):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("index.json", json.dumps({"title": title, "revision": "1", "format": 3}))
        archive.writestr("term_bank_1.json", json.dumps(list(terms), ensure_ascii=False))
        archive.writestr("kanji_bank_1.json", json.dumps(list(characters), ensure_ascii=False))
    return path


@pytest.fixture
def krdict(tmp_path):
    def term(word, origin):
        content = [{"tag": "span", "data": {"class": "origin"}, "content": origin}] if origin else []
        return [word, "", "", "", 0, [{"type": "structured-content", "content": [*content, "meaning"]}], 1, ""]

    words = [
        ("소개하다", "紹介하다"),
        ("학교", "學校"),
        ("사과", "沙果/砂果"),
        ("사과", "謝過"),
        ("나무", ""),
        ("시내버스", "市內bus"),
    ]
    path = yomitan(tmp_path / "krdict.zip", "KRDICT EN", [term(*word) for word in words])
    return importer.import_dictionary(path, "ko")


def add_note(fake, language, word, interval=30, tag=None, **fields):
    values = {"Word": word, "Reading": "", "Sentence": f"<b>{word}</b>!", "Definition": "", **fields}
    values["Language"] = language if tag is None else tag
    return fake.add_existing(f"Languages::{language}", "MiningCat", values, interval)


def writing_deck(fake, note_id):
    cards = [fake.cards[card_id] for card_id in fake.notes[note_id]["cards"]]
    return next(card["deck"] for card in cards if card.get("template") == "Writing")


def test_two_languages_never_share_their_files(fake_anki, install_strokes):
    install_strokes("strokes-taiwan", "zh", "直", "M 1 1 Z")
    install_strokes("strokes-japan", "ja", "直", "M 3 3 Z")
    mandarin = add_note(fake_anki, "zh", "直", tag="zh-Hant", Reading="zhi2")
    japanese = add_note(fake_anki, "ja", "直", Reading="じか")
    for language, note_id in (("zh", mandarin), ("ja", japanese)):
        assert writing.plan(language)["notes"] == [note_id]
        writing.install(language, "", False)
        assert writing.add_cards(language, [note_id])["added"] == 1
    assert "M 1 1 Z" in fake_anki.media_text("_miningcat-zh-strokes-76f4.js")
    assert "M 3 3 Z" in fake_anki.media_text("_miningcat-ja-strokes-76f4.js")
    # Each language has a deck of its own, although their decks have the same parent.
    assert writing_deck(fake_anki, mandarin) == "Languages::Sentence Writing"
    assert writing_deck(fake_anki, japanese) == "Languages::Japanese Sentence Writing"
    assert writing_stats.summary("ja")["words"]["total"] == writing_stats.summary("zh")["words"]["total"] == 1
    # A change in one language leaves the files of the other one in Anki.
    install_strokes("strokes-china", "zh", "直", "M 9 9 Z")
    preferences.set_stroke_order("zh", "china")
    fake_anki.calls.clear()
    anki.sync()
    changed = [params["filename"] for action, params in fake_anki.calls if action == "storeMediaFile"]
    assert changed == ["_miningcat-zh-strokes-76f4.js"]
    assert {"_miningcat-ja-strokes-76f4.js", "_miningcat-ja-labels.js"} <= set(fake_anki.media)


def test_cantonese_uses_the_missing_characters_then_taiwans(fake_anki, install_strokes):
    install_strokes("strokes-cantonese", "yue", "佢", "M 2 2 Z")
    # This file only completes another one.
    assert "Cantonese" in writing.plan("yue")["blocked"]
    install_strokes("strokes-taiwan", "zh", "字", "M 1 1 Z")
    assert writing.plan("yue")["blocked"] is None
    note_id = add_note(fake_anki, "yue", "佢字嘅", Reading="keoi5 zi6 ge3")
    writing.install("yue", "", False)
    writing.add_cards("yue", [note_id])
    assert fake_anki.notes[note_id]["fields"]["Writing"] == '<span class="mc-gap">keoi5 zi6 ge3</span>!'
    assert "M 2 2 Z" in fake_anki.media_text(f"_miningcat-yue-strokes-{ord('佢'):x}.js")
    assert '"orders": {"字": "Taiwan\'s stroke order"}' in fake_anki.media_text("_miningcat-yue-labels.js")
    # A character without strokes has no file, and its card shows it whole.
    assert f"_miningcat-yue-strokes-{ord('嘅'):x}.js" not in fake_anki.media


def test_taigi_follows_taiwan_without_a_remark(fake_anki, install_strokes):
    install_strokes("strokes-taiwan", "nan", "人", "M 1 1 Z")
    install_strokes("strokes-taigi", "nan", "𪜶", "M 4 4 Z")
    note_id = add_note(fake_anki, "nan", "𪜶人", **{"Word with reading": "𪜶人[in-lâng]"})
    writing.install("nan", "", False)
    writing.add_cards("nan", [note_id])
    assert "in-lâng" in fake_anki.notes[note_id]["fields"]["Writing"]
    assert "_miningcat-nan-strokes-2a736.js" in fake_anki.media
    assert '"orders": {}' in fake_anki.media_text("_miningcat-nan-labels.js")


def test_the_repetition_mark_is_sent_too(fake_anki, install_strokes):
    install_strokes("strokes-japan", "ja", "時々", "M 3 3 Z")
    note_id = add_note(fake_anki, "ja", "時々", Reading="ときどき")
    writing.install("ja", "", False)
    writing.add_cards("ja", [note_id])
    assert {"_miningcat-ja-strokes-6642.js", "_miningcat-ja-strokes-3005.js"} <= set(fake_anki.media)


def test_a_korean_card_asks_for_the_hanja_of_the_dictionary(fake_anki, install_strokes, krdict):
    install_strokes("strokes-korea", "ko", "學", "M 5 5 Z")
    install_strokes("strokes-taiwan", "ko", "學校紹介", "M 1 1 Z")
    introduce, school, _apple, _tree = (
        add_note(fake_anki, "ko", word) for word in ("소개하다", "학교", "사과", "나무")
    )
    # 사과 is 沙果 or 謝過, and 나무 has no hanja.
    assert sorted(writing.plan("ko")["notes"]) == [introduce, school]
    writing.install("ko", "", False)
    assert writing.add_cards("ko", [introduce, school])["added"] == 2
    fields = fake_anki.notes[introduce]["fields"]
    assert fields["Hanja"] == "紹介[소개]하다" and "□□하다" in fields["Writing"]
    # The Korean form comes first, and the card names Taiwan's strokes.
    assert "M 5 5 Z" in fake_anki.media_text(f"_miningcat-ko-strokes-{ord('學'):x}.js")
    assert "學" not in fake_anki.media_text("_miningcat-ko-labels.js") and "校" in fake_anki.media_text(
        "_miningcat-ko-labels.js"
    )
    assert {entry["character"] for entry in writing_stats.summary("ko")["grid"]} == set("學校紹介")
    # The hanja of the note tell which word it is.
    apple = add_note(fake_anki, "ko", "사과", Hanja="沙果")
    assert writing.plan("ko")["notes"] == [apple]


def test_a_korean_word_left_without_hanja_updates_its_front(fake_anki, install_strokes, krdict):
    install_strokes("strokes-taiwan", "zh", "紹介", "M 1 1 Z")
    note = add_note(fake_anki, "ko", "소개하다")
    writing.install("ko", "", False)
    writing.add_cards("ko", [note])
    fields = fake_anki.notes[note]["fields"]
    fields.update({"Word": "나무", "Hanja": "", "Sentence": "<b>나무</b>!"})
    anki.sync()
    assert fields["Writing"].startswith("<b>나무</b>!") and "□" not in fields["Writing"] and fields["Hanja"] == ""


def test_a_refused_card_does_not_stop_the_other_languages(fake_anki, install_strokes, monkeypatch):
    install_strokes("strokes-taiwan", "zh", "直", "M 1 1 Z")
    notes = {language: add_note(fake_anki, language, "直") for language in ("zh", "yue")}
    for language, note in notes.items():
        writing.install(language, "", False)
        writing.add_cards(language, [note])
        fake_anki.notes[note]["fields"]["Sentence"] = "<b>直</b>?"
    refresh = writing._refresh_cards
    monkeypatch.setattr(
        writing,
        "_refresh_cards",
        lambda client, language, current: ["refused"] if language == "zh" else refresh(client, language, current),
    )
    assert anki.auto_sync()["writing_error"] == "refused"
    assert fake_anki.notes[notes["yue"]]["fields"]["Writing"].endswith("?")


def test_a_korean_form_comes_before_taiwans(install_strokes):
    # HanjaMaster is installed first here, and animCJK is still read before it.
    install_strokes("strokes-taiwan", "ko", "學介紹", "M 1 1 Z")
    more = install_strokes("strokes-korea-hanjamaster", "ko", "學介", "M 7 7 Z")
    install_strokes("strokes-korea", "ko", "學", "M 5 5 Z")
    hanja = ["學", "介", "紹"]
    standards, found = writing._drawn_by("ko", hanja), writing._strokes("ko", hanja)
    drawn = {character: (standards[character], found[character]["strokes"]) for character in hanja}
    assert drawn == {
        "學": ("korea", ["M 5 5 Z"]),
        "介": ("korea-hanjamaster", ["M 7 7 Z"]),
        "紹": ("taiwan", ["M 1 1 Z"]),
    }
    # Its strokes are Korean too, so only those of Taiwan are named on the card.
    assert more["stroke_standard"] in preferences.stroke_orders("ko").own


def test_only_the_basic_hanja(fake_anki, install_strokes, krdict, tmp_path):
    install_strokes("strokes-taiwan", "ko", "學校紹介", "M 1 1 Z")
    add_note(fake_anki, "ko", "소개하다")
    school = add_note(fake_anki, "ko", "학교")
    writing.save_settings("ko", "", False, True)
    plan = writing.plan("ko")
    assert "Unihan" in plan["blocked"] and plan["notes"] == []
    basic = [[character, "", "", "unihan", [], {"hanja": "basic"}] for character in "學校介"]
    importer.import_dictionary(yomitan(tmp_path / "unihan.zip", "Unihan (Korean)", characters=basic), "ko")
    # One hanja out of the list leaves the whole word out.
    plan = writing.plan("ko")
    assert plan["blocked"] is None and plan["notes"] == [school] and writing.settings_of("ko")["basic_hanja"] is True


def test_the_next_korean_cards_keep_the_hanja_of_the_popup(fake_anki, install_strokes, krdict):
    install_strokes("strokes-taiwan", "ko", "沙果", "M 1 1 Z")
    setup = anki.get_config()["notes"]["ko"]
    without = {name: template for name, template in setup["fields"].items() if name != "Hanja"}
    anki.save_config({"notes": {"ko": {**setup, "fields": without}}})
    writing.install("ko", "", False)
    anki.create_card("ko", {"word": "사과", "hanja": "沙果/砂果", "sentence": "사과"}, {}, send=True)
    (note,) = fake_anki.notes.values()
    assert note["fields"]["Hanja"] == "沙果[사과]" and note["fields"]["Language"] == "ko"


def test_the_first_writing_cards_are_brought_up_to_date(fake_anki, install_strokes):
    install_strokes("strokes-taiwan", "zh", "直", "M 1 1 Z")
    # This is how the first version left Anki, with files and a card type that knew only Mandarin.
    fake_anki.models["MiningCat"] += ["Writing", "Writing hint"]
    fake_anki.templates["MiningCat"]["templates"]["Writing"] = {"Front": "old", "Back": "old"}
    fake_anki.media = {name: {"data": ""} for name in ("_miningcat-strokes-76f4.js", "_miningcat-labels.js")}
    old = add_note(fake_anki, "zh", "直", tag="", Writing="made")
    writing.save_settings("zh", "", True)
    # The old card type asks for the old files, which stay until it is updated.
    anki.sync()
    assert set(fake_anki.media) == {"_miningcat-strokes-76f4.js", "_miningcat-labels.js"}
    front = fake_anki.notes[old]["fields"]["Writing"]
    assert front.startswith('<span class="mc-gap">')
    plan = writing.plan("zh")
    assert plan["installed"] is False and plan["notes"] == []
    writing.install("zh", "", True)
    assert "mc-strokes" in fake_anki.templates["MiningCat"]["templates"]["Writing"]["Back"]
    assert set(fake_anki.media) == {
        "_miningcat-hanzi-writer.js",
        "_miningcat-zh-labels.js",
        "_miningcat-zh-strokes-76f4.js",
    }
    assert fake_anki.notes[old]["fields"]["Writing"] == front


def test_updating_the_note_type_updates_the_first_writing_cards(fake_anki, install_strokes):
    install_strokes("strokes-taiwan", "zh", "直", "M 1 1 Z")
    fake_anki.models["MiningCat"] += ["Writing", "Writing hint"]
    fake_anki.templates["MiningCat"]["templates"]["Writing"] = {"Front": "old", "Back": "old"}
    fake_anki.media = {"_miningcat-strokes-76f4.js": {"data": ""}}
    add_note(fake_anki, "zh", "直", Writing="made")
    # The card type asks for the Hanja field, and for the files of its new version.
    assert "Hanja" in anki.update_note_type("zh")["fields"]
    assert "_miningcat-zh-strokes-76f4.js" in fake_anki.media
    assert "_miningcat-strokes-76f4.js" not in fake_anki.media


def test_a_new_card_type_updates_the_files_of_every_language(fake_anki, install_strokes):
    install_strokes("strokes-taiwan", "zh", "直", "M 1 1 Z")
    install_strokes("strokes-japan", "ja", "直", "M 3 3 Z")
    for language in ("zh", "ja"):
        note_id = add_note(fake_anki, language, "直", Reading="じか")
        writing.install(language, "", False)
        writing.add_cards(language, [note_id])
    fake_anki.media.clear()
    settings.set("anki_writing_media", {})
    fake_anki.templates["MiningCat"]["templates"]["Writing"] = {"Front": "old", "Back": "old"}
    writing.install("ja", "", False)
    assert {"_miningcat-zh-strokes-76f4.js", "_miningcat-ja-strokes-76f4.js"} <= set(fake_anki.media)


def test_the_popup_tells_the_homonyms_apart(krdict):
    entry = lookup.lookup("ko", "사과")["entries"][0]
    assert entry["hanja"] == "沙果/砂果, 謝過"
    assert [choice["hanja"] for choice in entry["hanja_choices"]] == ["沙果/砂果", "謝過"]
    assert all(choice["meanings"] for choice in entry["hanja_choices"])
    (choice,) = lookup.lookup("ko", "학교")["entries"][0]["hanja_choices"]
    assert choice["hanja"] == "學校"
    # A word that no dictionary writes in hanja has nothing to choose.
    assert lookup.lookup("ko", "나무")["entries"][0]["hanja_choices"] == []


def test_a_stroke_order_belongs_to_every_language_it_draws(install_strokes):
    taiwan = install_strokes("strokes-taiwan", "zh", "直", "M 1 1 Z")
    catalog.update_dictionary(taiwan["id"], enabled=False)
    (listed,) = catalog.list_dictionaries()
    assert listed["languages"] == ["zh", "yue", "nan", "ko"]


def test_a_language_without_strokes_does_not_stop_the_others(fake_anki, install_strokes):
    japan = install_strokes("strokes-japan", "ja", "直", "M 3 3 Z")
    install_strokes("strokes-taiwan", "zh", "直", "M 1 1 Z")
    add_note(fake_anki, "ja", "直", Reading="じか")
    add_note(fake_anki, "zh", "直")
    for language in ("ja", "zh"):
        writing.install(language, "", True)
    catalog.update_dictionary(japan["id"], enabled=False)
    report = anki.sync()
    assert report["writing"] == {"zh": 1} and "Japanese" in report["writing_error"]


def test_a_frequency_list_does_not_check_the_files_again(fake_anki, install_strokes, tmp_path):
    install_strokes("strokes-taiwan", "zh", "直", "M 1 1 Z")
    note_id = add_note(fake_anki, "zh", "直")
    writing.install("zh", "", False)
    writing.add_cards("zh", [note_id])
    path = tmp_path / "frequency.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("index.json", json.dumps({"title": "Frequency", "revision": "1", "format": 3}))
        archive.writestr("term_meta_bank_1.json", json.dumps([["直", "freq", 3]]))
    importer.import_dictionary(path, "zh")
    fake_anki.calls.clear()
    anki.sync()
    assert "getMediaFilesNames" not in [action for action, _ in fake_anki.calls]


def test_the_settings_page_has_the_panel_of_these_languages(fake_anki):
    pytest.importorskip("flask")
    from miningcat.application import study_language
    from miningcat.interfaces.web.app import create_app

    client = create_app().test_client()
    pages = {}
    for language in ("ko", "ja", "fr"):
        study_language.set_current(language)
        pages[language] = client.get("/settings/").get_data(as_text=True)
    assert 'id="writing-basic"' in pages["ko"] and 'id="writing-panel"' in pages["ko"]
    assert 'id="writing-panel"' in pages["ja"] and 'id="writing-basic"' not in pages["ja"]
    assert 'id="writing-panel"' not in pages["fr"]


def test_every_stroke_order_offered_draws_a_language():
    for source in offered.SOURCES:
        for language in source.languages if source.stroke_standard else ():
            assert source.stroke_standard in preferences.stroke_orders(language).all
