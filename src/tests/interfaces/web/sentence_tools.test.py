import pytest

pytest.importorskip("flask")

from miningcat.application.mining import translation
from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web.jobs import AppState

HEADERS = {"X-MiningCat": "1"}


@pytest.fixture
def client(monkeypatch):
    def translate(language, text):
        raise translation.TranslateError("No translation model is installed.")

    monkeypatch.setattr(translation, "translate", translate)
    app = web_app.create_app(AppState())
    app.testing = True
    return app.test_client()


def test_a_translation_asked_by_the_user_fails_with_its_reason(client):
    res = client.post("/api/translate", json={"language": "ja", "text": "猫"}, headers=HEADERS)
    assert res.status_code == 400
    assert res.get_json()["error"] == "No translation model is installed."


def test_a_translation_asked_ahead_gives_its_reason_without_failing(client):
    res = client.post("/api/translate", json={"language": "ja", "text": "猫", "ahead": True}, headers=HEADERS)
    assert res.status_code == 200
    assert res.get_json() == {"translation": None, "error": "No translation model is installed."}
