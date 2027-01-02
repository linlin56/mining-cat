import re

import pytest

pytest.importorskip("flask")

from miningcat.application import study_language
from miningcat.application.library import videos
from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web.jobs import AppState

HEADERS = {"X-MiningCat": "1"}


@pytest.fixture
def client():
    app = web_app.create_app(AppState())
    app.testing = True
    return app.test_client()


def test_preferences_api(client):
    assert client.get("/api/preferences").get_json() == {
        "theme": "system",
        "highlights": "default",
        "heatmap": "orange",
        "discord": "on",
        "updates": "ask",
        "achievements": "ask",
        "ui_language": "en",
        "ocr_engine": "auto",
    }
    res = client.post("/api/preferences", json={"theme": "dark", "highlights": "deutan"}, headers=HEADERS)
    assert res.get_json() == {
        "theme": "dark",
        "highlights": "deutan",
        "heatmap": "orange",
        "discord": "on",
        "updates": "ask",
        "achievements": "ask",
        "ui_language": "en",
        "ocr_engine": "auto",
    }
    assert client.get("/api/preferences").get_json() == {
        "theme": "dark",
        "highlights": "deutan",
        "heatmap": "orange",
        "discord": "on",
        "updates": "ask",
        "achievements": "ask",
        "ui_language": "en",
        "ocr_engine": "auto",
    }


def test_saving_needs_the_header(client):
    assert client.post("/api/preferences", json={"theme": "dark"}).status_code == 403
    assert client.get("/api/preferences").get_json()["theme"] == "system"


def test_pages_get_the_preferences_before_they_are_drawn(client):
    client.post("/api/preferences", json={"theme": "light", "highlights": "tritan"}, headers=HEADERS)
    page = client.get("/").get_data(as_text=True)
    assert (
        '<html lang="en" data-mc-theme="light" data-mc-highlights="tritan" data-mc-heatmap="orange" data-mc-achievements="ask">'
        in page
    )


def test_the_language_choice_shows_each_language_coverage(client):
    study_language.set_current("ja")
    page = client.get("/settings/").get_data(as_text=True)
    assert '<option value="en">English (100%)</option>' in page
    # The French percentage moves as its translation follows the English keys: any value is fine here.
    assert re.search(r'<option value="fr">Français \(\d+%\)</option>', page)


def test_the_first_run_offers_the_interface_language(client):
    page = client.get("/").get_data(as_text=True)
    assert 'id="picker-ui-language"' in page
    assert '<option value="en" selected>English (100%)</option>' in page
    assert re.search(r'<option value="fr">Français \(\d+%\)</option>', page)
    # Chosen on the first run, the whole page is drawn in that language at the next load.
    client.post("/api/preferences", json={"ui_language": "fr"}, headers=HEADERS)
    page = client.get("/").get_data(as_text=True)
    assert '<html lang="fr"' in page
    assert re.search(r'<option value="fr" selected>Français \(\d+ %\)</option>', page)


def test_the_settings_page_has_every_setting_of_the_player(client):
    study_language.set_current("ja")
    page = client.get("/settings/").get_data(as_text=True)
    script = client.get("/static/settings/player.js").get_data(as_text=True)
    assert 'id="tab-player"' in page
    # The subtitle list is shown or hidden from the player only.
    for key in videos.DEFAULT_SETTINGS.keys() - {"list"}:
        control = f"player-{key.replace('_', '-')}"
        assert f'"{key}"' in script
        assert f'id="{control}"' in page or f'name="{control}"' in page


def test_the_punctuation_setting_is_only_for_chinese_and_japanese(client):
    study_language.set_current("ko")
    assert 'id="player-fullwidth-punctuation"' not in client.get("/settings/").get_data(as_text=True)
