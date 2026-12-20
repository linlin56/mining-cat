import io

import pytest

pytest.importorskip("flask")

from miningcat.application import anki
from miningcat.application import study_language as profile
from miningcat.application.library import books
from miningcat.application.mining import preferences, words
from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web.jobs import AppState

HEADERS = {"X-MiningCat": "1"}

JA_TEXT = "吾輩は猫である。名前はまだ無い。どこで生れたかとんと見当がつかぬ。" * 5
ZH_TEXT = "我們今天說話。這個國家的時候，他們都來了。" * 5


@pytest.fixture
def client(tmp_path, monkeypatch):
    app = web_app.create_app(AppState())
    app.testing = True
    return app.test_client()


def choose(client, language):
    return client.post("/api/profile", json={"language": language}, headers=HEADERS)


def test_pages_ask_for_a_language_first(client):
    assert client.get("/").status_code == 200
    for page in ("/subtitles/", "/words/", "/cards/", "/reader/", "/player/", "/settings/"):
        res = client.get(page)
        assert res.status_code == 302 and res.headers["Location"] == f"/?next={page}"
    assert client.get("/api/profile").get_json()["current"] is None

    assert choose(client, "zh").get_json()["current"]["name"] == "Mandarin"
    page = client.get("/subtitles/")
    assert page.status_code == 200 and b"Mandarin" in page.data


def test_the_side_menu_shows_once_a_language_is_chosen(client):
    assert b'id="sidebar"' not in client.get("/").data
    choose(client, "zh")
    for page in (
        "/",
        "/words/",
        "/words/next/",
        "/cards/",
        "/achievements/",
        "/reader/",
        "/player/",
        "/games/",
        "/clipboard/",
        "/inbox/",
        "/subtitles/",
        "/audiobooks/",
        "/word-lists/",
        "/csv-to-cards/",
        "/settings/",
    ):
        html = client.get(page).get_data(as_text=True)
        assert 'id="sidebar" tabindex="-1" aria-label="Menu" data-study="zh"' in html, page
        assert 'href="/subtitles/"' in html and "mc-nav-unavailable" not in html, page


def test_the_side_menu_tells_what_a_language_does_not_have(client, monkeypatch):
    monkeypatch.setattr(profile, "converter_languages", lambda language: [])
    choose(client, "zh")
    assert 'title="Not available for Mandarin yet"' in client.get("/").get_data(as_text=True)
    assert "Not available yet" in client.get("/audiobooks/").get_data(as_text=True)
    # Making cards from a CSV file only needs dictionaries.
    assert 'id="csv-drop"' in client.get("/csv-to-cards/").get_data(as_text=True)


def test_the_old_addresses_open_the_new_screens(client):
    choose(client, "zh")
    assert client.get("/converter/").headers["Location"] == "/subtitles/"
    assert client.get("/settings/next-words/").headers["Location"] == "/words/next/"


def test_only_the_chinese_languages_have_the_characters_tab(client):
    choose(client, "ja")
    assert 'data-tab="characters"' not in client.get("/settings/").get_data(as_text=True)
    choose(client, "zh")
    assert 'data-tab="characters"' in client.get("/settings/").get_data(as_text=True)


def test_unknown_language_is_refused(client):
    assert choose(client, "klingon").status_code == 400
    assert profile.current() is None


def test_home_lists_every_language_with_its_words(client):
    words.set_status("ja", "猫", "ねこ", "known")
    languages = {language["id"]: language for language in client.get("/api/profile").get_json()["languages"]}
    assert languages["ja"]["words"] == 1 and languages["ja"]["native"] == "日本語"
    assert languages["nan"]["converter"] is True
    assert languages["yue"]["converter"] is True


def test_the_language_names_follow_the_interface_language(client):
    languages = {language["id"]: language for language in client.get("/api/profile").get_json()["languages"]}
    assert languages["ja"]["name"] == "Japanese"
    client.post("/api/preferences", json={"ui_language": "fr"}, headers=HEADERS)
    languages = {language["id"]: language for language in client.get("/api/profile").get_json()["languages"]}
    assert languages["ja"]["name"] == "Japonais" and languages["nan"]["name"] == "Taïwanais (taigi)"
    assert choose(client, "ja").get_json()["current"]["name"] == "Japonais"


def test_converter_only_offers_the_variants_of_the_language(client):
    choose(client, "zh")
    options = client.get("/api/options").get_json()
    assert [language["id"] for language in options["languages"]] == ["mandarin_tw", "mandarin_cn"]
    assert options["default_language"] == "mandarin_tw"

    preferences.set_chinese_script_preference("zh", "simplified")
    options = client.get("/api/options").get_json()
    assert (options["default_language"], options["script"]) == ("mandarin_cn", "simplified")
    assert profile.default_tag("zh") == "zh-Hans"

    choose(client, "fr")
    assert [language["id"] for language in client.get("/api/options").get_json()["languages"]] == ["french"]
    choose(client, "nan")
    options = client.get("/api/options").get_json()
    assert [language["id"] for language in options["languages"]] == ["taigi"] and options["default_language"] == "taigi"
    taigi = options["languages"][0]
    assert taigi["precision"][0].startswith("Qwen3-ASR") and taigi["voices"] == ["MMS - Taigi (local, Meta MMS-TTS)"]
    assert taigi["convert"] == ["No conversion", "Hanji (漢字)", "Tâi-lô", "Pe̍h-ōe-jī (POJ)"]


def test_reader_library_holds_the_books_of_the_language(client):
    choose(client, "yue")
    data = {"files": [(io.BytesIO(ZH_TEXT.encode()), "hk.txt"), (io.BytesIO(JA_TEXT.encode()), "neko.txt")]}
    res = client.post("/reader/api/books", data=data, headers=HEADERS, content_type="multipart/form-data").get_json()
    assert len(res["added"]) == 2
    assert res["elsewhere"] == ["neko (Japanese)"]

    # Detection calls Chinese text Mandarin, but a book imported while studying Cantonese is Cantonese.
    shown = client.get("/reader/api/books").get_json()["books"]
    assert [book["title"] for book in shown] == ["hk"]
    assert books.get_prefs(shown[0]["id"])["language"] == "yue-Hant"

    choose(client, "ja")
    assert [book["title"] for book in client.get("/reader/api/books").get_json()["books"]] == ["neko"]


def test_cards_are_listed_per_language(client):
    anki.create_card("zh", {"word": "我們"}, {}, "", send=False)
    anki.create_card("ja", {"word": "猫"}, {}, "", send=False)
    cards = client.get("/api/cards?language=ja").get_json()["cards"]
    assert [card["expression"] for card in cards] == ["猫"]
    assert len(client.get("/api/cards").get_json()["cards"]) == 2
    assert client.get("/api/cards/waiting?language=ja").get_json() == {"count": 1}


def add_dictionary(language, *, terms=0, meta=0):
    from miningcat.infrastructure.persistence.database import database
    from miningcat.infrastructure.persistence.dictionary_repository import DictionaryRepository

    with database.session() as conn:
        repository = DictionaryRepository(conn)
        dict_id = repository.add(title=f"{language} {terms} {meta}", revision="1", language=language, meta_count=meta)
        repository.set_counts(dict_id, terms, meta, 0)
        if meta:
            repository.add_term_meta([(dict_id, "猫", "freq", "1")])


def test_home_counts_dictionaries_and_frequency_lists_apart(client):
    add_dictionary("zh", terms=1000)
    add_dictionary("zh", meta=500)
    add_dictionary("zh", meta=200)
    languages = {language["id"]: language for language in client.get("/api/profile").get_json()["languages"]}
    assert languages["zh"]["dictionaries"] == 1 and languages["zh"]["frequency_lists"] == 2
    assert languages["ja"]["dictionaries"] == 0 and languages["ja"]["frequency_lists"] == 0


def onboarding(client, language):
    return client.get(f"/api/onboarding?language={language}").get_json()


def test_guided_setup_opens_until_the_language_has_a_dictionary_and_a_deck(client):
    choose(client, "ja")
    state = onboarding(client, "ja")
    assert state["show"] is True and state["dictionaries"] == 0 and state["deck"] == ""
    assert state["new_deck"] == "Japanese - MiningCat"

    add_dictionary("ja", meta=500)  # A frequency list isn't a dictionary.
    state = onboarding(client, "ja")
    assert state["frequency_lists"] == 1 and state["dictionaries"] == 0 and state["show"] is True

    add_dictionary("ja", terms=1000)
    add_dictionary("zh", terms=1000)  # This dictionary is another language's.
    assert onboarding(client, "ja")["dictionaries"] == 1 and onboarding(client, "ja")["show"] is True

    anki.save_config({"notes": {"ja": {"deck": "Japanese", "model": "MiningCat", "fields": {"Word": "{word}"}}}})
    state = onboarding(client, "ja")
    assert state["deck"] == "Japanese" and state["model"] == "MiningCat" and state["show"] is False
    assert state["complete"] is True  # There are a dictionary, a frequency list and a deck.
    assert onboarding(client, "zh")["complete"] is False  # There is no frequency list and no deck.
    assert onboarding(client, "ko")["show"] is True


def test_guided_setup_closed_doesnt_open_again_for_that_language(client):
    res = client.post("/api/onboarding/done", json={"language": "fr"}, headers=HEADERS).get_json()
    assert res["done"] is True and res["show"] is False
    client.post("/api/onboarding/done", json={"language": "fr"}, headers=HEADERS)
    assert onboarding(client, "fr")["show"] is False
    assert onboarding(client, "de")["show"] is True
    assert client.post("/api/onboarding/done", json={"language": "klingon"}, headers=HEADERS).status_code == 400


def test_what_the_popup_and_the_cards_show_of_a_dictionary(client):
    from miningcat.application.mining import dictionaries

    add_dictionary("yue", terms=10)
    [dictionary] = [
        dictionary
        for dictionary in client.get("/api/dict").get_json()["dictionaries"]
        if dictionary["language"] == "yue"
    ]
    assert dictionary["display"] == {
        "popup": ["translations", "monolingual", "examples", "forms", "notes", "source"],
        "card": None,
    }

    res = client.post(
        f"/api/dict/{dictionary['id']}/display",
        json={"popup": ["source", "translations"], "card": ["examples"]},
        headers=HEADERS,
    )
    assert res.get_json()["display"] == {"popup": ["translations", "source"], "card": ["examples"]}
    client.post(f"/api/dict/{dictionary['id']}/display", json={"card": []}, headers=HEADERS)
    assert dictionaries.display(dictionary["id"]) == {"popup": ["translations", "source"], "card": []}
    assert (
        client.post(f"/api/dict/{dictionary['id']}/display", json={"popup": ["pictures"]}, headers=HEADERS).status_code
        == 400
    )

    dictionaries.delete_dictionary(dictionary["id"])
    assert dictionaries.display(dictionary["id"])["card"] is None
