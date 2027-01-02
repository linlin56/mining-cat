import pytest

pytest.importorskip("flask")

from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web.jobs import AppState

HEADERS = {"X-MiningCat": "1"}


@pytest.fixture
def client():
    app = web_app.create_app(AppState())
    app.testing = True
    return app.test_client()


def test_export_and_import_the_words(client):
    word = {"language": "zh", "expression": "烏拉", "reading": ""}
    client.post("/api/words/status", json={**word, "status": "ignored"}, headers=HEADERS)
    export = client.get("/api/words/export?language=zh")
    assert export.mimetype == "text/csv" and "miningcat_words_zh_" in export.headers["Content-Disposition"]
    text = export.get_data(as_text=True)
    assert text.startswith("\ufefflanguage,expression")

    client.post("/api/words/status", json={**word, "status": "new"}, headers=HEADERS)
    report = client.post("/api/words/import", json={"text": text}, headers=HEADERS).get_json()
    assert report == {"added": 1, "updated": 0, "kept": 0, "skipped": 0}
    assert client.get("/api/words?language=zh").get_json()["words"][0]["status"] == "ignored"


def test_import_refuses_another_file(client):
    res = client.post("/api/words/import", json={"text": "hello"}, headers=HEADERS)
    assert res.status_code == 400 and res.get_json()["title"] == "Words"
    assert client.get("/api/words/export").status_code == 400
    assert client.post("/api/words/import", json={}, headers=HEADERS).status_code == 400


def test_the_page_has_both_buttons(client):
    client.post("/api/profile", json={"language": "zh"}, headers=HEADERS)
    page = client.get("/words/").get_data(as_text=True)
    assert 'href="/api/words/export?language=zh"' in page and 'id="words-import"' in page
