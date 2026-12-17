"""Settings › Components: the list, installs and uninstalls as jobs, the Google Cloud Vision key."""

import io
import json

import pytest

pytest.importorskip("flask")

from miningcat.infrastructure.ocr import engine as ocr_engine
from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web.blueprints import components as components_bp
from miningcat.interfaces.web.jobs import AppState

HEADERS = {"X-MiningCat": "1"}


@pytest.fixture
def client():
    app = web_app.create_app(AppState())
    app.testing = True
    return app.test_client()


@pytest.fixture
def jobs(monkeypatch):
    """The jobs started: InstallJob's arguments."""
    started = []
    monkeypatch.setattr(
        components_bp,
        "_start",
        lambda job: started.append((job.engines, job.page, job.pytorch, job.uninstall)) or {"started": True},
    )
    return started


@pytest.fixture
def key_file(tmp_path, monkeypatch):
    path = tmp_path / ".config" / "google_vision.json"
    monkeypatch.setattr(ocr_engine, "GOOGLE_VISION_CREDENTIALS", path)
    return path


def test_the_components_of_this_system(client, key_file):
    body = client.get("/api/components").get_json()
    ids = {component["id"] for component in body["components"]}
    assert {"speech", "easyocr", "rapidocr", "taigi"} <= ids
    assert body["pytorch"]["builds"] and body["ocr"]["preferred"] == "auto"
    assert body["ocr"]["google_vision_key"] is False


def test_install_and_uninstall_start_jobs(client, jobs, monkeypatch):
    monkeypatch.setattr(components_bp.pip, "pytorch_builds", lambda: ["cuda", "cpu"])
    assert client.post("/api/components/speech/install", json={"pytorch": "cuda"}, headers=HEADERS).status_code == 200
    assert client.post("/api/components/rapidocr/install", json={}, headers=HEADERS).status_code == 200
    assert client.post("/api/components/rapidocr/uninstall", json={}, headers=HEADERS).status_code == 200
    assert jobs == [
        ("speech", "settings", "cuda", False),
        ("rapidocr", "settings", None, False),
        ("rapidocr", "settings", None, True),
    ]


def test_unknown_components_and_builds_are_refused(client, jobs, monkeypatch):
    monkeypatch.setattr(components_bp.pip, "pytorch_builds", lambda: ["cpu"])
    assert client.post("/api/components/everything/install", json={}, headers=HEADERS).status_code == 404
    assert client.post("/api/components/speech/install", json={"pytorch": "cuda"}, headers=HEADERS).status_code == 400
    assert client.post("/api/components/taigi/uninstall", json={}, headers=HEADERS).status_code == 400
    assert jobs == []


def test_google_vision_key(client, key_file):
    def send(content: bytes):
        return client.post(
            "/api/ocr/google-vision-key",
            data={"key": (io.BytesIO(content), "key.json")},
            headers=HEADERS,
            content_type="multipart/form-data",
        )

    assert send(b'{"type": "authorized_user"}').status_code == 400 and not key_file.exists()
    key = json.dumps({"type": "service_account", "private_key": "k"}).encode()
    assert send(key).status_code == 200 and key_file.read_bytes() == key
    assert client.get("/api/components").get_json()["ocr"]["google_vision_key"] is True
    client.post("/api/preferences", json={"ocr_engine": "gvision"}, headers=HEADERS)
    assert client.delete("/api/ocr/google-vision-key", headers=HEADERS).status_code == 200
    assert not key_file.exists()
    assert client.get("/api/preferences").get_json()["ocr_engine"] == "auto"  # There is nothing to read with any more.
