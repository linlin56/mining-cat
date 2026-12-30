import json
import shutil
import unicodedata

import fake_ankiconnect
import pytest

from miningcat.application import anki
from miningcat.application.anki import writing
from miningcat.application.mining import preferences, words
from miningcat.application.mining.dictionaries import catalog, recommended
from miningcat.domain.cards.errors import AnkiError
from miningcat.infrastructure.dictionaries import remote
from miningcat.infrastructure.persistence.settings_store import settings

MINING = "Chinese::Mining"


@pytest.fixture
def fake_anki():
    server, fake, url = fake_ankiconnect.serve()
    fake.decks[MINING] = 10
    anki.save_config({"url": url})
    setup = anki.update_note_type("zh")
    anki.save_config(
        {
            "notes": {"zh": {"deck": MINING, "model": setup["model"], "fields": setup["templates"]}},
            "sync": {"zh": [{"deck": MINING, "field": "Word", "reading_field": ""}]},
        }
    )
    preferences.set_reading_system("zh", "zhuyin")
    preferences.set_stroke_order("zh", "taiwan")
    yield fake
    server.shutdown()


@pytest.fixture
def strokes(tmp_path, monkeypatch):
    """Taiwan's stroke order for a few characters, and China's, which lacks one of them."""
    for standard, characters, drawn in (("taiwan", "電影公園", "M 1 1 Z"), ("china", "影公園", "M 9 9 Z")):
        path = tmp_path / f"{standard}.jsonl"
        lines = [{"character": character, "strokes": [drawn], "medians": [[[0, 0]]]} for character in characters]
        path.write_text("\n".join(json.dumps(line, ensure_ascii=False) for line in lines), encoding="utf-8")
        monkeypatch.setattr(
            remote, "fetch", lambda _download, target, _progress=None, path=path: shutil.copy(path, target)
        )
        recommended.install(f"strokes-{standard}", "zh", lambda *_: None)


def add_note(fake, word, pinyin, interval=30, **options):
    fields = {
        "Word": word,
        "Word with reading": f"{word}[{pinyin}]",
        "Sentence": f"我[wo3]<b>{word}[{pinyin}]</b>。",
        "Definition": f"{word} (ㄅ) meaning",
    }
    return fake.add_existing(MINING, "MiningCat", fields, interval, **options)


def writing_card(fake, note_id):
    return next(card for card in fake.cards.values() if card["note"] == note_id and card.get("template") == "Writing")


def disable_the_dictionaries():
    for dictionary in catalog.list_dictionaries():
        catalog.update_dictionary(dictionary["id"], enabled=False)


def test_the_note_type_gets_its_writing_cards_only_when_asked(fake_anki, strokes):
    assert list(fake_anki.templates["MiningCat"]["templates"]) == ["Recognition"]
    assert writing.plan("zh")["installed"] is False
    assert writing.install("zh", "", False) == {
        "deck": "Chinese::Sentence Writing",
        "follow": False,
        "basic_hanja": False,
    }
    assert list(fake_anki.templates["MiningCat"]["templates"]) == ["Recognition", "Writing"]
    assert fake_anki.models["MiningCat"][-3:] == ["Writing", "Writing hint", "Hanja"]
    # Updating the note type updates them too.
    fake_anki.templates["MiningCat"]["templates"]["Writing"]["Back"] = "old"
    anki.update_note_type("zh")
    assert "mc-strokes" in fake_anki.templates["MiningCat"]["templates"]["Writing"]["Back"]


def test_the_known_words_are_written_once_each(fake_anki, strokes):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    add_note(fake_anki, "電影", "dian4 ying3")
    add_note(fake_anki, "公園", "gong1 yuan2", interval=5)
    add_note(fake_anki, "餓", "e4", suspended=True)
    add_note(fake_anki, "OK", "")
    assert writing.plan("zh")["notes"] == [movie]


def test_the_most_frequent_words_come_first(fake_anki, strokes, monkeypatch):
    movie, park, unranked = (add_note(fake_anki, word, "a1 a1") for word in ("電影", "公園", "懷疑"))
    ranks = {"公園": 10, "電影": 200}
    monkeypatch.setattr(writing.Ranker, "rank", lambda _ranker, word: ranks.get(word))
    assert writing.plan("zh")["notes"] == [park, movie, unranked]


def test_a_writing_card_is_made_with_its_strokes(fake_anki, strokes):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "Chinese::Hand", False)
    assert writing.add_cards("zh", [movie]) == {"added": 1, "refused": 0, "error": None}
    fields = fake_anki.notes[movie]["fields"]
    assert fields["Writing"] == '我<span class="mc-gap">ㄉㄧㄢˋ ㄧㄥˇ</span>。'
    assert fields["Writing hint"] == "meaning"
    assert writing_card(fake_anki, movie)["deck"] == "Chinese::Hand"
    drawn = fake_anki.media_text("_miningcat-zh-strokes-96fb.js")
    assert '["\\u96fb"] = {"strokes":["M 1 1 Z"]' in drawn
    assert {"_miningcat-zh-strokes-5f71.js", "_miningcat-hanzi-writer.js"} <= set(fake_anki.media)
    # Asked again, the note keeps its card, and its word is no longer waiting.
    assert writing.add_cards("zh", [movie])["added"] == 0
    add_note(fake_anki, "電影", "dian4 ying3")
    assert writing.plan("zh")["notes"] == []


def test_a_character_without_strokes_still_gets_its_card(fake_anki, strokes):
    hungry = add_note(fake_anki, "餓", "e4")
    writing.install("zh", "", False)
    assert writing.add_cards("zh", [hungry])["added"] == 1
    assert "_miningcat-zh-strokes-9913.js" not in fake_anki.media


def test_what_the_writing_cards_need(fake_anki):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    with pytest.raises(AnkiError, match="note type first"):
        writing.add_cards("zh", [movie])
    with pytest.raises(AnkiError, match="Choose another deck"):
        writing.save_settings("zh", f"{MINING}::Writing", False)
    # The note type stays as it is, since changing it would force a full sync for nothing.
    with pytest.raises(AnkiError, match="stroke order"):
        writing.install("zh", "", False)
    assert list(fake_anki.templates["MiningCat"]["templates"]) == ["Recognition"]
    assert "Writing" not in fake_anki.models["MiningCat"]
    assert "stroke order" in writing.plan("zh")["blocked"]
    with pytest.raises(AnkiError, match="Chinese characters"):
        writing.plan("fr")


def test_the_cards_need_the_stroke_order_after_the_installation_too(fake_anki, strokes):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    assert writing.plan("zh")["blocked"] is None
    writing.install("zh", "", False)
    disable_the_dictionaries()
    with pytest.raises(AnkiError, match="stroke order"):
        writing.add_cards("zh", [movie])
    assert not fake_anki.notes[movie]["fields"].get("Writing")


def test_a_sync_adds_the_words_newly_known(fake_anki, strokes):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", False)
    assert anki.sync()["writing"] == {}
    writing.install("zh", "", True)
    assert anki.sync()["writing"] == {"zh": 1}
    assert writing_card(fake_anki, movie)["deck"] == "Chinese::Sentence Writing"
    assert anki.sync()["writing"] == {"zh": 0}


def test_a_writing_card_never_tells_a_word_is_known(fake_anki, strokes):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", True)
    anki.sync()
    assert words.status_of("zh", "電影", "")["status"] == "known"
    # The word is forgotten on its first card, while its writing card is still far.
    recognition = fake_anki.cards[fake_anki.notes[movie]["cards"][0]]
    recognition["interval"] = 2
    writing_card(fake_anki, movie).update(interval=90, queue=2)
    anki.sync()
    assert words.status_of("zh", "電影", "")["status"] == "learning"


def test_the_writing_cards_of_another_computer_never_tell_a_word_is_known(fake_anki, strokes):
    movie = add_note(fake_anki, "電影", "dian4 ying3", interval=2)
    writing.install("zh", "", False)
    writing.add_cards("zh", [movie])
    # The user moved the card among the decks synced, and this computer has no settings of the writing cards.
    writing_card(fake_anki, movie).update(interval=90, queue=2, deck=MINING)
    config = settings.get("anki")
    settings.set("anki", {**config, "writing": {}})
    anki.sync()
    assert words.status_of("zh", "電影", "")["status"] == "learning"


def test_the_sync_does_not_read_again_the_notes_with_a_writing_card(fake_anki, strokes):
    add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", True)
    anki.sync()
    anki.sync()
    fake_anki.calls.clear()
    anki.sync()
    assert "notesInfo" not in [action for action, _ in fake_anki.calls]


def test_the_routes_of_the_settings(fake_anki, strokes):
    pytest.importorskip("flask")
    from miningcat.interfaces.web.app import create_app

    client = create_app().test_client()
    headers = {"X-MiningCat": "1", "Host": "localhost"}
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    plan = client.get("/api/anki/writing?language=zh", headers=headers).get_json()
    assert plan["notes"] == [movie] and plan["installed"] is False
    body = {"language": "zh", "deck": "", "follow": True}
    assert client.post("/api/anki/writing/install", json=body, headers=headers).get_json()["follow"] is True
    body = {"language": "zh", "notes": [movie]}
    assert client.post("/api/anki/writing/cards", json=body, headers=headers).get_json()["added"] == 1


def test_the_choices_are_shown_with_anki_closed():
    pytest.importorskip("flask")
    from miningcat.interfaces.web.app import create_app

    anki.save_config({"url": "http://127.0.0.1:9"})
    writing.save_settings("zh", "My writing", True)
    answer = create_app().test_client().get("/api/anki/writing/settings?language=zh")
    assert answer.get_json() == {"deck": "My writing", "follow": True, "basic_hanja": False}


def test_a_problem_with_the_writing_cards_keeps_the_report_of_the_sync(fake_anki, strokes):
    add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", True)
    disable_the_dictionaries()
    report = anki.sync()
    assert report["languages"]["zh"]["known"] == 1 and report["writing"] == {}
    assert "stroke order" in report["writing_error"]


def test_the_earlier_cards_follow_the_stroke_order_chosen(fake_anki, strokes):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", False)
    writing.add_cards("zh", [movie])
    fake_anki.media["_miningcat-hanzi-writer.js"]["data"] = ""
    preferences.set_stroke_order("zh", "china")
    assert anki.sync()["writing_error"] is None
    assert "M 9 9 Z" in fake_anki.media_text("_miningcat-zh-strokes-5f71.js")
    # China's order lacks this character, and the card says that Taiwan's stands in.
    replaced = fake_anki.media_text("_miningcat-zh-strokes-96fb.js")
    assert "M 1 1 Z" in replaced
    labels = fake_anki.media_text("_miningcat-zh-labels.js")
    assert '"orders": {"電": "Taiwan\'s stroke order"}' in labels
    assert "HanziWriter" in fake_anki.media_text("_miningcat-hanzi-writer.js")
    fake_anki.calls.clear()
    anki.sync()
    assert "storeMediaFile" not in [action for action, _ in fake_anki.calls]


def test_each_anki_profile_follows_the_stroke_order_chosen(fake_anki, strokes):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", False)
    writing.add_cards("zh", [movie])
    first_media, fake_anki.media, fake_anki.profile = fake_anki.media, {}, "User 2"
    preferences.set_stroke_order("zh", "china")
    anki.sync()
    fake_anki.media, fake_anki.profile = first_media, "User 1"
    anki.sync()
    assert "M 9 9 Z" in fake_anki.media_text("_miningcat-zh-strokes-5f71.js")


def test_the_variants_follow_the_script_learnt(fake_anki, strokes, monkeypatch):
    monkeypatch.setattr(
        writing,
        "standard_forms",
        lambda language, _characters: {"影": preferences.chinese_script_preference(language)},
    )
    preferences.set_chinese_script_preference("zh", "traditional")
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", False)
    writing.add_cards("zh", [movie])
    preferences.set_chinese_script_preference("zh", "simplified")
    anki.sync()
    assert "variant of simplified" in fake_anki.media_text("_miningcat-zh-labels.js")


def test_the_cards_of_an_interrupted_request_reach_their_deck(fake_anki, strokes, monkeypatch):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", False)
    handle = fake_anki.handle

    def interrupted(action, params):
        if action == "changeDeck":
            raise ValueError("interrupted")
        return handle(action, params)

    monkeypatch.setattr(fake_anki, "handle", interrupted)
    with pytest.raises(AnkiError, match="interrupted"):
        writing.add_cards("zh", [movie])
    assert writing_card(fake_anki, movie)["deck"] == MINING
    monkeypatch.setattr(fake_anki, "handle", handle)
    anki.sync()
    assert writing_card(fake_anki, movie)["deck"] == "Chinese::Sentence Writing"


def test_a_note_anki_refuses_does_not_stop_the_others(fake_anki, strokes, monkeypatch):
    movie, park = add_note(fake_anki, "電影", "dian4 ying3"), add_note(fake_anki, "公園", "gong1 yuan2")
    writing.install("zh", "", False)
    handle = fake_anki.handle

    def refusing(action, params):
        if action == "multi":
            replies = [refusing(call["action"], call["params"]) for call in params["actions"]]
            return [
                reply if isinstance(reply, dict) and "error" in reply else {"result": reply, "error": None}
                for reply in replies
            ]
        if action == "updateNoteFields" and params["note"]["id"] == park:
            return {"result": None, "error": "refused"}
        return handle(action, params)

    monkeypatch.setattr(fake_anki, "handle", refusing)
    assert writing.add_cards("zh", [movie, park]) == {"added": 1, "refused": 1, "error": "refused"}
    assert writing_card(fake_anki, movie)["deck"] == "Chinese::Sentence Writing"


def test_the_choices_are_saved_before_any_word_is_known(fake_anki):
    assert writing.save_settings("zh", "", True)["follow"] is True
    plan = writing.plan("zh")
    assert writing.settings_of("zh")["follow"] is True and plan["installed"] is False and plan["notes"] == []
    assert list(fake_anki.templates["MiningCat"]["templates"]) == ["Recognition"]
    # The deck saved stays allowed once the user links its parent.
    anki.save_config({"sync": {"zh": [{"deck": "Chinese", "field": "Word", "reading_field": ""}]}})
    assert writing.save_settings("zh", "Chinese::Sentence Writing", False)["follow"] is False


def test_the_export_has_the_card_types_of_the_note_type(fake_anki, strokes, monkeypatch):
    genanki = pytest.importorskip("genanki")
    models = []
    original = genanki.Model.__init__

    def spy(model, *args, **options):
        models.append(options)
        original(model, *args, **options)

    monkeypatch.setattr(genanki.Model, "__init__", spy)

    def export():
        card = anki.create_card("zh", {"word": "公園", "reading": "gōngyuán", "sentence": "公園"}, {}, send=False)
        anki.export_apkg([card["id"]])
        return [template["name"] for template in models[-1]["templates"]]

    assert export() == ["Recognition"]
    writing.install("zh", "", False)
    assert export() == ["Recognition", "Writing"]
    assert [field["name"] for field in models[-1]["fields"]] == fake_anki.models["MiningCat"]
    # A note type created again, in another Anki profile for instance, has no writing cards.
    del fake_anki.models["MiningCat"]
    anki.update_note_type("zh")
    assert export() == ["Recognition"]


def test_the_goals_leave_the_writing_cards_out(fake_anki, strokes):
    from datetime import date

    from miningcat.application.anki import goals
    from miningcat.application.anki.config import anki as client

    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", False)
    writing.add_cards("zh", [movie])
    anki.save_config({"sync": {"zh": [{"deck": "Chinese", "field": "Word", "reading_field": ""}]}})
    fake_anki.decks["Chinese"] = 11
    card = next(card_id for card_id, info in fake_anki.cards.items() if info.get("template") == "Writing")
    state = goals._anki_state(client(), "zh", 21, date(2026, 12, 27))
    assert state["backlog"] == 0
    fake_anki.cards[card]["queue"] = 2
    fake_anki.revlog.append((1_798_000_000_000, "Chinese::Sentence Writing", 1, card, 40))
    state = goals._anki_state(client(), "zh", 21, date(2026, 12, 27))
    assert state["first_seen"] == {} and state["note_known"] == {}


def test_the_statistics_of_the_writing_cards(fake_anki, strokes):
    from datetime import datetime

    from miningcat.application.anki import writing_stats

    now = datetime(2026, 12, 27, 12)
    moment = int(now.timestamp() * 1000)
    assert writing_stats.summary("zh", now) == {"available": False}
    assert writing_stats.summary("ja", now) == {"available": False}
    movie, park = add_note(fake_anki, "電影", "dian4 ying3"), add_note(fake_anki, "公園", "gong1 yuan2")
    # The notes kept by this sync don't have their writing card yet.
    anki.sync()
    deck = writing.install("zh", "", False)["deck"]
    writing.add_cards("zh", [movie, park])
    fake_anki.decks[deck] = 12
    fake_anki.deck_stats[deck] = {"new_count": 1, "learn_count": 2, "review_count": 3}
    card = next(card_id for card_id in fake_anki.notes[movie]["cards"] if "template" in fake_anki.cards[card_id])
    fake_anki.revlog.append((moment, deck, 1, card, 30))
    fake_anki.cards[card].update(queue=2, interval=30)
    stats = writing_stats.summary("zh", now)
    assert stats["available"] and (stats["due"], stats["new"], stats["reviewed"]) == (5, 1, 1)
    assert stats["words"] == {"total": 2, "known": 1, "learning": 0, "new": 1}
    assert {entry["character"] for entry in stats["grid"] if entry["level"] >= 3} == {"電", "影"}
    # A phone synced a review older than the last one read.
    fake_anki.revlog.append((moment - 86_400_000, deck, 1, card, 10))
    assert writing_stats.summary("zh", now)["success"] == 1.0


def test_a_variant_says_its_standard_form(fake_anki, strokes, monkeypatch):
    monkeypatch.setattr(
        writing, "standard_forms", lambda _language, characters: {"裏": "裡"} if "裏" in characters else {}
    )
    movie, inside = add_note(fake_anki, "電影", "dian4 ying3"), add_note(fake_anki, "電裏", "dian4 li3")
    writing.install("zh", "", False)
    writing.add_cards("zh", [movie])
    # The texts follow the cards made after the first ones.
    writing.add_cards("zh", [inside])
    assert '"variants": {"裏": "variant of 裡"}' in fake_anki.media_text("_miningcat-zh-labels.js")
    assert "_miningcat-zh-strokes-88cf.js" not in fake_anki.media


def test_the_texts_follow_the_language_of_the_interface(fake_anki, strokes, monkeypatch):
    monkeypatch.setattr(
        writing, "standard_forms", lambda _language, characters: {"影": "電"} if "影" in characters else {}
    )
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", False)
    writing.add_cards("zh", [movie])
    assert "variant of 電" in fake_anki.media_text("_miningcat-zh-labels.js")
    monkeypatch.setattr(writing.i18n, "current_language", lambda: "fr")
    fake_anki.calls.clear()
    anki.sync()
    assert "variante de 電" in fake_anki.media_text("_miningcat-zh-labels.js")
    # The strokes didn't change, so only the texts are sent.
    assert [params["filename"] for action, params in fake_anki.calls if action == "storeMediaFile"] == [
        "_miningcat-zh-labels.js"
    ]


def test_the_variants_are_the_characters_the_stroke_order_lacks(strokes, monkeypatch):
    from miningcat.application.mining import character_variants
    from miningcat.infrastructure.persistence.dictionary_queries import DictionaryQueries

    preferences.set_stroke_order("zh", "taiwan")
    meanings = {"裏": ["variant of 電|电[dian4]"], "公": ["variant of 影[ying3]"], "牀": ["variant of 床[chuang2]"]}
    monkeypatch.setattr(
        DictionaryQueries,
        "characters",
        lambda _queries, _dictionaries, characters: {
            character: [{"meanings": meanings[character]}] for character in characters
        },
    )
    # 公 has its own strokes, and the stroke order lacks 床 too.
    assert character_variants.standard_forms("zh", ["裏", "公", "牀"]) == {"裏": "電"}
    # A word may have no other character that the stroke order draws.
    assert character_variants.standard_forms("zh", ["裏"]) == {"裏": "電"}


@pytest.fixture
def studied(fake_anki, strokes):
    """A writing card known for 30 days, in the default deck: (its id, its deck)."""
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    deck = writing.install("zh", "", False)["deck"]
    writing.add_cards("zh", [movie])
    card = next(card_id for card_id in fake_anki.notes[movie]["cards"] if "template" in fake_anki.cards[card_id])
    fake_anki.cards[card].update(queue=2, interval=30)
    fake_anki.revlog += [(1_797_000_000_000, deck, 1, card, 10), (1_798_000_000_000, deck, 1, card, 30)]
    return card, deck


@pytest.fixture
def studied_note(fake_anki, studied):
    """The note of that writing card."""
    return fake_anki.notes[fake_anki.cards[studied[0]]["note"]]


def test_the_statistics_ask_anki_once_for_the_notes(fake_anki, studied):
    from miningcat.application.anki import writing_stats

    anki.sync()
    writing_stats.summary("zh")
    fake_anki.calls.clear()
    assert writing_stats.summary("zh")["words"]["known"] == 1
    assert "notesInfo" not in [action for action, _ in fake_anki.calls]


def test_the_statistics_follow_the_cards_left_in_another_deck(fake_anki, studied):
    from miningcat.application.anki import writing_stats

    writing.save_settings("zh", "Elsewhere", False)
    stats = writing_stats.summary("zh")
    assert stats["available"] and stats["words"]["known"] == 1 and stats["due"] == 0


def test_a_card_learned_again_keeps_the_interval_anki_gives_it(fake_anki, studied):
    from miningcat.application.anki import writing_stats

    fake_anki.cards[studied[0]].update(logged=-600, interval=25)
    assert writing_stats.summary("zh")["grid"][0]["interval"] == 25


def test_the_reviews_of_another_profile_are_read_from_the_start(fake_anki, studied):
    from miningcat.application.anki import writing_stats

    fake_anki.profile = "First"
    writing_stats.summary("zh")
    fake_anki.profile = "Second"
    fake_anki.review_reads.clear()
    writing_stats.summary("zh")
    assert fake_anki.review_reads == [(studied[1], 0)]


def test_the_sync_goes_on_without_the_stroke_order(fake_anki, studied, monkeypatch):
    monkeypatch.setattr(writing, "_has_stroke_order", lambda _language: False)
    monkeypatch.setattr(writing, "_media_version", lambda _language: "changed")
    fake_anki.calls.clear()
    assert anki.sync()["writing_error"] is None
    assert "storeMediaFile" not in [action for action, _ in fake_anki.calls]


def test_the_writing_deck_cannot_contain_the_decks_of_the_words(fake_anki):
    with pytest.raises(AnkiError, match="contains the decks"):
        writing.save_settings("zh", "Chinese", False)


def test_the_front_follows_the_note_edited_in_anki(fake_anki, studied, studied_note):
    card, _deck = studied
    studied_note["fields"].update(Sentence="看[kan4]<b>電影[dian4 ying3]</b>！", Definition="film")
    anki.sync()
    assert studied_note["fields"]["Writing"] == '看<span class="mc-gap">ㄉㄧㄢˋ ㄧㄥˇ</span>！'
    assert studied_note["fields"]["Writing hint"] == "film"
    assert fake_anki.cards[card]["interval"] == 30 and len(studied_note["cards"]) == 2
    # Nothing is sent again once the cards are up to date.
    anki.sync()
    fake_anki.calls.clear()
    anki.sync()
    assert not {"updateNoteFields", "notesInfo"} & {action for action, _ in fake_anki.calls}


def test_the_sync_of_the_home_page_updates_the_fronts_too(fake_anki, studied_note):
    studied_note["fields"]["Sentence"] = "<b>電影[dian4 ying3]</b>！"
    anki.auto_sync()
    assert studied_note["fields"]["Writing"] == '<span class="mc-gap">ㄉㄧㄢˋ ㄧㄥˇ</span>！'


@pytest.mark.parametrize("sync", [anki.sync, anki.auto_sync])
def test_the_cards_of_an_earlier_card_type_follow_their_note_too(fake_anki, studied_note, sync):
    fake_anki.templates["MiningCat"]["templates"]["Writing"]["Front"] = "{{Writing}}"
    studied_note["fields"]["Sentence"] = "<b>電影[dian4 ying3]</b>！"
    fake_anki.calls.clear()
    sync()
    assert studied_note["fields"]["Writing"].endswith("！")
    # This card type still needs its own files.
    assert not {"storeMediaFile", "deleteMediaFile"} & {action for action, _ in fake_anki.calls}


def test_the_front_follows_another_word_and_reading_system(fake_anki, studied_note):
    studied_note["fields"].update(
        {"Word": "公園", "Word with reading": "公園[gong1 yuan2]", "Sentence": "<b>公園</b>。"}
    )
    preferences.set_reading_system("zh", "pinyin")
    anki.sync()
    assert studied_note["fields"]["Writing"] == '<span class="mc-gap">gōng yuán</span>。'
    assert "M 1 1 Z" in fake_anki.media_text("_miningcat-zh-strokes-516c.js")


def test_the_notes_edited_last_are_updated_first(fake_anki, strokes, monkeypatch):
    notes = [add_note(fake_anki, word, "a1 a1") for word in ("電影", "公園", "電")]
    writing.install("zh", "", False)
    writing.add_cards("zh", notes)
    edited = {notes[0]: 100, notes[1]: 300, notes[2]: 200}
    monkeypatch.setattr(fake_anki, "_mod", lambda note_id: edited[note_id])
    monkeypatch.setattr(writing, "CARDS_PER_SYNC", 1)
    preferences.set_reading_system("zh", "pinyin")
    anki.sync()
    updated = ["ā" in fake_anki.notes[note]["fields"]["Writing"] for note in notes]
    assert updated == [False, True, False]


def test_an_older_note_without_a_language_is_left_as_it_is(fake_anki, studied_note):
    studied_note["fields"]["Language"] = ""
    fake_anki.calls.clear()
    anki.sync()
    assert "updateNoteFields" not in [action for action, _ in fake_anki.calls]


def test_a_word_left_without_characters_updates_the_front_too(fake_anki, studied_note):
    studied_note["fields"].update({"Word": "OK", "Word with reading": "", "Reading": "", "Sentence": "很<b>OK</b>。"})
    anki.sync()
    assert "ㄉㄧㄢˋ" not in studied_note["fields"]["Writing"] and studied_note["fields"]["Writing"].startswith("很")


def test_a_text_anki_saves_in_another_form_is_not_sent_again(fake_anki, studied_note):
    studied_note["fields"]["Sentence"] = "cafe\u0301 <b>電影</b>"
    anki.sync()
    studied_note["fields"]["Writing"] = unicodedata.normalize("NFC", studied_note["fields"]["Writing"])
    fake_anki.calls.clear()
    anki.sync()
    assert "updateNoteFields" not in [action for action, _ in fake_anki.calls]


def test_a_word_deleted_in_anki_leaves_the_writing_cards(fake_anki, studied):
    from miningcat.application.anki import writing_stats

    park = add_note(fake_anki, "公園", "gong1 yuan2")
    writing.add_cards("zh", [park])
    anki.sync()
    assert {entry["character"] for entry in writing_stats.summary("zh")["grid"]} == set("電影公園")
    # Anki deletes every card of a deleted note.
    for card in fake_anki.notes.pop(fake_anki.cards[studied[0]]["note"])["cards"]:
        del fake_anki.cards[card]
    anki.sync()
    assert words.status_of("zh", "電影", "")["status"] not in ("learning", "known")
    stats = writing_stats.summary("zh")
    assert {entry["character"] for entry in stats["grid"]} == set("公園") and stats["words"]["total"] == 1


def test_the_texts_are_sent_before_the_strokes(fake_anki, strokes, monkeypatch):
    monkeypatch.setattr(
        writing, "standard_forms", lambda _language, characters: {"影": "電"} if "影" in characters else {}
    )
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", False)
    writing.add_cards("zh", [movie])
    sent = [params["filename"] for action, params in fake_anki.calls if action == "storeMediaFile"]
    assert sent[0] == "_miningcat-zh-labels.js" and len(sent) == 4
