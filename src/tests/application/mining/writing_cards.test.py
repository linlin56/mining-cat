import base64
import json
import shutil

import fake_ankiconnect
import pytest

from miningcat.application import anki
from miningcat.application.anki import writing
from miningcat.application.mining import preferences, words
from miningcat.application.mining.dictionaries import recommended
from miningcat.domain.cards.errors import AnkiError
from miningcat.infrastructure.dictionaries import remote

MINING = "Chinese::Mining"


@pytest.fixture
def fake_anki():
    server, fake, url = fake_ankiconnect.serve()
    fake.decks[MINING] = 10
    anki.save_config({"url": url})
    setup = anki.install_note_type("zh")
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


def strokes_sent(fake, name):
    return base64.b64decode(fake.media[name]["data"]).decode()


def test_the_note_type_gets_its_writing_cards_only_when_asked(fake_anki):
    assert list(fake_anki.templates["MiningCat"]["templates"]) == ["Recognition"]
    assert writing.plan("zh")["installed"] is False
    assert writing.install("zh", "", False) == {"deck": "Chinese::Sentence Writing", "follow": False}
    assert list(fake_anki.templates["MiningCat"]["templates"]) == ["Recognition", "Writing"]
    assert fake_anki.models["MiningCat"][-2:] == ["Writing", "Writing hint"]
    # Updating the note type updates them too.
    fake_anki.templates["MiningCat"]["templates"]["Writing"]["Back"] = "old"
    anki.install_note_type("zh")
    assert "mc-strokes" in fake_anki.templates["MiningCat"]["templates"]["Writing"]["Back"]


def test_the_known_words_are_written_once_each(fake_anki):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    add_note(fake_anki, "電影", "dian4 ying3")
    add_note(fake_anki, "公園", "gong1 yuan2", interval=5)
    add_note(fake_anki, "餓", "e4", suspended=True)
    add_note(fake_anki, "OK", "")
    assert writing.plan("zh")["notes"] == [movie]


def test_the_most_frequent_words_come_first(fake_anki, monkeypatch):
    movie, park, unranked = (add_note(fake_anki, word, "a1 a1") for word in ("電影", "公園", "懷疑"))
    ranks = {"公園": 10, "電影": 200}
    monkeypatch.setattr(writing.Ranker, "rank", lambda _ranker, word: ranks.get(word))
    assert writing.plan("zh")["notes"] == [park, movie, unranked]


def test_a_writing_card_is_made_with_its_strokes(fake_anki, strokes):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "Chinese::Hand", False)
    assert writing.add_cards("zh", [movie]) == {"added": 1}
    fields = fake_anki.notes[movie]["fields"]
    assert fields["Writing"] == '我<span class="mc-gap">ㄉㄧㄢˋ ㄧㄥˇ</span>。'
    assert fields["Writing hint"] == "meaning"
    assert writing_card(fake_anki, movie)["deck"] == "Chinese::Hand"
    drawn = strokes_sent(fake_anki, "_miningcat-strokes-96fb.js")
    assert '["\\u96fb"] = {"strokes":["M 1 1 Z"]' in drawn
    assert {"_miningcat-strokes-5f71.js", "_miningcat-hanzi-writer.js"} <= set(fake_anki.media)
    # Asked again, the note keeps its card, and its word is no longer waiting.
    assert writing.add_cards("zh", [movie]) == {"added": 0}
    add_note(fake_anki, "電影", "dian4 ying3")
    assert writing.plan("zh")["notes"] == []


def test_a_character_without_strokes_still_gets_its_card(fake_anki, strokes):
    hungry = add_note(fake_anki, "餓", "e4")
    writing.install("zh", "", False)
    assert writing.add_cards("zh", [hungry]) == {"added": 1}
    assert "_miningcat-strokes-9913.js" not in fake_anki.media


def test_what_the_writing_cards_need(fake_anki):
    movie = add_note(fake_anki, "電影", "dian4 ying3")
    with pytest.raises(AnkiError, match="note type first"):
        writing.add_cards("zh", [movie])
    with pytest.raises(AnkiError, match="Choose another deck"):
        writing.install("zh", f"{MINING}::Writing", False)
    writing.install("zh", "", False)
    with pytest.raises(AnkiError, match="stroke order"):
        writing.add_cards("zh", [movie])
    assert not fake_anki.notes[movie]["fields"].get("Writing")
    with pytest.raises(AnkiError, match="Mandarin"):
        writing.plan("ja")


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
    assert client.post("/api/anki/writing/cards", json=body, headers=headers).get_json() == {"added": 1}


def test_a_problem_with_the_writing_cards_keeps_the_report_of_the_sync(fake_anki):
    add_note(fake_anki, "電影", "dian4 ying3")
    writing.install("zh", "", True)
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
    assert "M 9 9 Z" in strokes_sent(fake_anki, "_miningcat-strokes-5f71.js")
    # China's order lacks this character, and Taiwan's doesn't stand in.
    assert "_miningcat-strokes-96fb.js" not in fake_anki.media
    assert "HanziWriter" in strokes_sent(fake_anki, "_miningcat-hanzi-writer.js")
    fake_anki.calls.clear()
    anki.sync()
    assert "storeMediaFile" not in [action for action, _ in fake_anki.calls]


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


def test_the_cards_made_are_moved_when_anki_refuses_a_note(fake_anki, strokes, monkeypatch):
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
    with pytest.raises(AnkiError, match="refused"):
        writing.add_cards("zh", [movie, park])
    assert writing_card(fake_anki, movie)["deck"] == "Chinese::Sentence Writing"


def test_the_choices_are_saved_before_any_word_is_known(fake_anki):
    assert writing.save_settings("zh", "", True)["follow"] is True
    plan = writing.plan("zh")
    assert plan["follow"] is True and plan["installed"] is False and plan["notes"] == []
    assert list(fake_anki.templates["MiningCat"]["templates"]) == ["Recognition"]
    # The deck saved stays allowed once the user links its parent.
    anki.save_config({"sync": {"zh": [{"deck": "Chinese", "field": "Word", "reading_field": ""}]}})
    assert writing.save_settings("zh", "Chinese::Sentence Writing", False)["follow"] is False


def test_the_export_has_the_card_types_of_the_note_type(fake_anki, monkeypatch):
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
    anki.install_note_type("zh")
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
