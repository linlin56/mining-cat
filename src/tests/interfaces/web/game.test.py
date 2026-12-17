import pytest

pytest.importorskip("flask")

from PIL import Image

from miningcat.application import anki
from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.domain.languages import Language
from miningcat.infrastructure import capture
from miningcat.infrastructure.capture import BackendInfo, CaptureBackend, CaptureError, WindowInfo
from miningcat.infrastructure.capture.airplay import backend as airplay
from miningcat.infrastructure.capture.webcam_audio import AudioInput
from miningcat.infrastructure.system import components
from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web import jobs as web_jobs
from miningcat.interfaces.web.blueprints import game
from miningcat.interfaces.web.jobs import AppState

HEADERS = {"X-MiningCat": "1"}
INFO = BackendInfo(id="fake", label="Fake OS", platforms=("fake",), module="", class_name="")


class FakeBackend(CaptureBackend):
    has_system_picker = False
    windows = [WindowInfo(1, "SampleApp", "Sample Quest"), WindowInfo(2, "Browser")]

    def __init__(self):
        self._window = None
        self.closed = False

    def list_windows(self):
        return self.windows

    def select_window(self, window=None):
        self._window = window or WindowInfo(9, "Portal pick")

    def restore(self, state):
        self._window = WindowInfo(state["id"], state["owner"])

    @property
    def state(self):
        return {"id": self._window.id, "owner": self._window.owner}

    @property
    def window_label(self):
        return self._window.label

    def grab_frame(self):
        return Image.new("RGB", (200, 100), "white")

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def android_released(monkeypatch):
    """The times the Android service was asked to end its session: never the real service's, which a MiningCat open
    while the tests run may have started."""
    released = []
    monkeypatch.setattr(game.android_backend, "release", lambda: released.append(True))
    return released


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(capture, "backend_info", lambda platform=None: INFO)
    monkeypatch.setattr(capture, "create_backend", lambda platform=None: FakeBackend())
    return FakeBackend


@pytest.fixture
def state():
    return AppState()


@pytest.fixture
def client(state):
    app = web_app.create_app(state)
    app.testing = True
    return app.test_client()


def post(client, url, json=None):
    return client.post(url, json=json if json is not None else {}, headers=HEADERS)


def ready_settings() -> GameOcrSettings:
    settings = GameOcrSettings(
        backend="fake",
        backend_state={"id": 1, "owner": "SampleApp"},
        window_label="SampleApp - Sample Quest",
        text_region=(0, 0.5, 1, 0.5),
    )
    settings.save()
    return settings


def test_game_is_a_source(client):
    assert "Video game / Screen share" in client.get("/api/options").get_json()["sources"]


def test_state_describes_the_saved_selection(client, backend):
    ready_settings()
    data = client.get("/api/game/state").get_json()
    assert data["supported"] is True
    assert data["backend_label"] == "Fake OS"
    assert data["hotkeys"][0] == "F1"
    assert data["running"] is False
    assert data["settings"]["window_label"] == "SampleApp - Sample Quest"
    assert data["settings"]["is_ready"] is True
    assert data["settings"]["hotkey"] == "F9"


def test_unsupported_os(client, monkeypatch):
    monkeypatch.setattr(capture, "backend_info", lambda platform=None: None)
    monkeypatch.setattr(capture, "sources", lambda platform=None: [])
    data = client.get("/api/game/state").get_json()
    assert data["supported"] is False
    response = post(client, "/api/game/start", {"language": "japanese"})
    assert response.status_code == 400


def test_os_without_window_capture_still_offers_webcams(client, monkeypatch):
    monkeypatch.setattr(capture, "backend_info", lambda platform=None: None)
    data = client.get("/api/game/state").get_json()
    assert data["supported"] is True
    assert [source["id"] for source in data["sources"]] == ["webcam", "airplay", "android", "folder"]


def test_state_lists_windows_then_webcams_then_phones_then_folders(client, backend):
    data = client.get("/api/game/state").get_json()
    kinds = {"webcam": False, "airplay": False, "android": False, "folder": False}
    assert data["sources"] == [
        {"id": "fake", "label": "Window - Fake OS", **kinds, "records_audio": False, "installed": True},
        {
            "id": "webcam",
            "label": "Webcam / capture card",
            **kinds,
            "webcam": True,
            "records_audio": True,
            "installed": True,
        },
        # The panel offers components when they're missing.
        {
            "id": "airplay",
            "label": "iPhone / iPad (AirPlay)",
            **kinds,
            "airplay": True,
            "records_audio": True,
            "installed": components.installed(components.AIRPLAY),
        },
        {
            "id": "android",
            "label": "Android (via USB or Wi-Fi)",
            **kinds,
            "android": True,
            "records_audio": True,
            "installed": components.installed(components.ANDROID),
        },
        {
            "id": "folder",
            "label": "Folder of screenshots",
            **kinds,
            "folder": True,
            "records_audio": False,
            "installed": True,
        },
    ]


def test_select_an_android_device_and_where_its_sound_plays(client, backend, monkeypatch):
    class FakeAndroid(FakeBackend):
        windows = [WindowInfo(7, "Xiaomi Pad 7 Pro", "USB")]
        sound = "device"

        def select_sound(self, sound):
            FakeAndroid.sound = sound

        @property
        def state(self):
            return {"serial": "a64776ce", "model": self._window.owner, "sound": FakeAndroid.sound}

    monkeypatch.setattr(capture, "create_source", lambda backend_id, platform=None: FakeAndroid())
    data = client.get("/api/game/windows?source=android").get_json()
    assert data == {
        "system_picker": False,
        "windows": [{"id": 7, "label": "Xiaomi Pad 7 Pro - USB"}],
        "sound": "device",
    }
    data = post(client, "/api/game/window", {"source": "android", "id": 7, "sound": "computer"}).get_json()
    assert FakeAndroid.sound == "computer"
    assert (data["settings"]["source"], data["settings"]["sound"]) == ("android", "computer")
    # Picked again, it keeps the sound chosen last.
    assert client.get("/api/game/windows?source=android").get_json()["sound"] == "computer"


def test_another_source_gives_the_android_device_its_screen_and_sound_back(
    client, backend, monkeypatch, android_released
):
    class FakeAndroid(FakeBackend):
        windows = [WindowInfo(7, "Xiaomi Pad 7 Pro", "USB")]

    monkeypatch.setattr(capture, "create_source", lambda backend_id, platform=None: FakeAndroid())
    post(client, "/api/game/window", {"source": "android", "id": 7})
    quest = post(client, "/api/game/profiles", {"name": "Quest"}).get_json()["settings"]["profile"]
    post(client, "/api/game/profiles/select", {"id": quest})
    assert android_released == []  # It is still Android, so its session goes on.
    monkeypatch.setattr(capture, "create_source", lambda backend_id, platform=None: FakeBackend())
    post(client, "/api/game/window", {"source": "webcam", "id": 1})
    assert android_released == [True]


def test_android_devices_adb_cant_list_still_open_the_dialog(client, backend, monkeypatch):
    class Waiting(FakeBackend):
        def list_windows(self):
            raise CaptureError("The device hasn't allowed this computer yet")

    monkeypatch.setattr(capture, "create_source", lambda backend_id, platform=None: Waiting())
    response = client.get("/api/game/windows?source=android")
    assert response.status_code == 200
    assert response.get_json() == {
        "system_picker": False,
        "windows": [],
        "sound": "device",
        "error": "The device hasn't allowed this computer yet",
    }


def test_an_android_device_is_paired_over_the_wifi(client, monkeypatch):
    calls = []

    class FakeAdb:
        def pair(self, address, code):
            calls.append(("pair", address, code))
            if code != "568947":
                raise CaptureError("The pairing failed (Wrong password)")

        def connect_paired(self):
            calls.append(("connect",))

    monkeypatch.setattr(game, "Adb", FakeAdb)
    monkeypatch.setattr(components, "installed", lambda _id: False)
    assert (
        post(client, "/api/game/android/pair", {"address": "192.168.1.175:35201", "code": "568947"}).status_code == 400
    )
    monkeypatch.setattr(components, "installed", lambda _id: True)
    assert post(client, "/api/game/android/pair", {"address": "192.168.1.175:35201", "code": "568947"}).get_json() == {
        "paired": True
    }
    assert calls == [("pair", "192.168.1.175:35201", "568947"), ("connect",)]
    response = post(client, "/api/game/android/pair", {"address": "192.168.1.175:35201", "code": "000000"})
    assert response.status_code == 400 and "Wrong password" in response.get_json()["error"]


def test_select_a_webcam(client, backend, monkeypatch):
    class FakeWebcam(FakeBackend):
        windows = [WindowInfo(0, "Capture box"), WindowInfo(1, "FaceTime")]
        inputs = [
            AudioInput("MacBook Pro Microphone", "MacBook Pro Microphone"),
            AudioInput("Capture box Audio", "Capture box Audio"),
        ]
        audio = None

        def audio_inputs(self):
            return self.inputs

        def select_audio(self, input_id):
            FakeWebcam.audio = input_id

    created = []
    monkeypatch.setattr(
        capture, "create_source", lambda backend_id, platform=None: created.append(backend_id) or FakeWebcam()
    )
    data = client.get("/api/game/windows?source=webcam").get_json()
    # Each camera comes with its probable own audio input, the capture card's or none for a webcam.
    assert data["windows"] == [
        {"id": 0, "label": "Capture box", "audio": "Capture box Audio"},
        {"id": 1, "label": "FaceTime", "audio": None},
    ]
    assert [audio_input["id"] for audio_input in data["audio_inputs"]] == [
        "MacBook Pro Microphone",
        "Capture box Audio",
    ]
    data = post(client, "/api/game/window", {"source": "webcam", "id": 0, "audio": "Capture box Audio"}).get_json()
    assert FakeWebcam.audio == "Capture box Audio"
    assert data["settings"]["source"] == "webcam"
    assert data["settings"]["window_label"] == "Capture box"
    assert created == ["webcam", "webcam"]
    saved = GameOcrSettings.load()
    assert (saved.backend, saved.backend_state) == ("webcam", {"id": 0, "owner": "Capture box"})
    # It is still there after a reload, since the webcam is a source of this OS.
    assert client.get("/api/game/state").get_json()["settings"]["has_window"] is True


def test_unknown_source_is_refused(client, backend):
    response = post(client, "/api/game/window", {"source": "nope", "id": 1})
    assert response.status_code == 400
    assert "Unknown capture source" in response.get_json()["error"]


def test_settings_of_another_os_are_ignored(client, backend):
    GameOcrSettings(backend="linux_wayland", backend_state={"token": "x"}, window_label="Other").save()
    assert client.get("/api/game/state").get_json()["settings"]["has_window"] is False


def test_list_then_select_a_window(client, backend):
    data = client.get("/api/game/windows").get_json()
    assert data == {
        "system_picker": False,
        "windows": [{"id": 1, "label": "SampleApp - Sample Quest"}, {"id": 2, "label": "Browser"}],
    }
    data = post(client, "/api/game/window", {"id": 2}).get_json()
    assert data["settings"]["window_label"] == "Browser"
    assert GameOcrSettings.load().backend_state == {"id": 2, "owner": "Browser"}


def test_selecting_a_gone_window_fails(client, backend):
    response = post(client, "/api/game/window", {"id": 42})
    assert response.status_code == 400
    assert "gone" in response.get_json()["error"]


def test_system_picker_selects_without_a_list(client, backend, monkeypatch):
    monkeypatch.setattr(FakeBackend, "has_system_picker", True)
    assert client.get("/api/game/windows").get_json() == {"system_picker": True, "windows": []}
    data = post(client, "/api/game/window").get_json()
    assert data["settings"]["window_label"] == "Portal pick"


def test_capture_errors_are_shown(client, monkeypatch):
    monkeypatch.setattr(capture, "backend_info", lambda platform=None: INFO)

    def denied(platform=None):
        raise CaptureError("MiningCat needs the Screen Recording permission")

    monkeypatch.setattr(capture, "create_backend", denied)
    response = client.get("/api/game/windows")
    assert response.status_code == 400
    assert "Screen Recording" in response.get_json()["error"]


def test_frame_for_the_text_area_is_cropped_to_the_screenshot_area(client, backend):
    settings = ready_settings()
    settings.set_screenshot_region((0, 0, 0.5, 1))
    settings.save()
    data = post(client, "/api/game/frame", {"area": "text"}).get_json()
    assert (data["width"], data["height"]) == (100, 100)
    # The text area was reset with the screenshot area: the picker starts on the whole image.
    assert data["region"] == [0, 0, 1, 1]
    assert len(data["frames"]) == 1  # A window gives its latest image.
    image = client.get(data["frames"][0])
    assert image.mimetype == "image/jpeg"


def test_frame_needs_a_window(client, backend):
    response = post(client, "/api/game/frame", {"area": "screenshot"})
    assert response.status_code == 400


def test_frame_image_before_any_capture(client):
    assert client.get("/api/game/frame/0.jpg").status_code == 404


def test_new_screenshot_area_resets_the_text_area(client, backend):
    ready_settings()
    data = post(client, "/api/game/area", {"area": "screenshot", "region": [0.1, 0.1, 0.8, 0.8]}).get_json()
    assert data["settings"]["screenshot_region"] == [0.1, 0.1, 0.8, 0.8]
    assert data["settings"]["text_region"] is None
    data = post(client, "/api/game/area", {"area": "text", "region": [0, 0.6, 1, 0.4]}).get_json()
    assert data["settings"]["is_ready"] is True


@pytest.mark.parametrize(
    "body",
    [
        {"area": "nope", "region": [0, 0, 1, 1]},
        {"area": "text", "region": [0, 0, 2, 1]},
        {"area": "text", "region": "all"},
        {"area": "text", "region": [0, 0, 0, 1]},
    ],
)
def test_invalid_areas_are_refused(client, backend, body):
    ready_settings()
    assert post(client, "/api/game/area", body).status_code == 400


def test_area_needs_a_window(client, backend):
    assert post(client, "/api/game/area", {"area": "text", "region": [0, 0, 1, 1]}).status_code == 400


def test_trigger_is_remembered(client, backend):
    post(client, "/api/game/trigger", {"hotkey": "F2", "continuous": True})
    settings = GameOcrSettings.load()
    assert (settings.hotkey, settings.continuous) == ("F2", True)
    post(client, "/api/game/trigger", {"hotkey": "Escape"})
    assert GameOcrSettings.load().hotkey == "F2"
    post(client, "/api/game/trigger", {"freeze_hotkey": "F7"})
    post(client, "/api/game/trigger", {"freeze_hotkey": "Escape"})
    assert GameOcrSettings.load().freeze_hotkey == "F7"
    post(client, "/api/game/trigger", {"freeze_hotkey": ""})
    assert GameOcrSettings.load().freeze_hotkey == ""


def test_recording_the_sound_is_remembered(client, backend):
    assert GameOcrSettings.load().record_audio is True
    data = post(client, "/api/game/trigger", {"record_audio": False}).get_json()
    assert data["settings"]["record_audio"] is False
    assert GameOcrSettings.load().record_audio is False


def test_sources_tell_whether_they_record_the_sound(client, monkeypatch):
    monkeypatch.setattr(
        capture,
        "sources",
        lambda platform=None: [
            BackendInfo(id="mac", label="macOS", platforms=("fake",), module="", class_name="", records_audio=True),
            capture.WEBCAM,
        ],
    )
    sources = client.get("/api/game/state").get_json()["sources"]
    assert [source["records_audio"] for source in sources] == [True, True]  # A webcam records its capture card's sound.


def test_line_audio_is_asked_to_the_running_capture(client, state, monkeypatch):
    calls = []
    monkeypatch.setattr(
        game.line_audio, "info", lambda url, capture_id: calls.append((url, capture_id)) or {"id": capture_id}
    )
    monkeypatch.setattr(
        game.line_audio,
        "clip",
        lambda url, capture_id, start, end, encoding: calls.append((capture_id, start, end, encoding)) or b"MP3",
    )
    assert post(client, "/api/game/audio/1-2/info").status_code == 409  # The capture isn't running.
    state.game_capture = object()
    assert post(client, "/api/game/audio/1-2/info").get_json() == {"id": "1-2"}
    data = post(client, "/api/game/audio/1-2", {"start": 1, "end": 2.5}).get_json()
    assert data == {"data": "data:audio/mpeg;base64,TVAz", "name": "sentence.mp3"}
    assert (
        post(client, "/api/game/audio/1-2", {"start": 1, "end": 2.5, "format": "wav"}).get_json()["name"]
        == "sentence.wav"
    )
    assert calls == [
        ("http://127.0.0.1:6677/", "1-2"),
        ("1-2", 1, 2.5, ("mp3", 96, True)),
        ("1-2", 1, 2.5, ("wav", None, True)),
    ]
    anki.save_config({"audio_voice_filter": False})  # The waveform keeps it, since it draws a single channel.
    post(client, "/api/game/audio/1-2", {"start": 1, "end": 2.5, "format": "wav"})
    assert calls[-1] == ("1-2", 1, 2.5, ("wav", None, True))
    state.game_capture = None


def test_source_name_is_remembered_even_while_capturing(client, backend, state):
    state.game_capture = object()
    data = post(client, "/api/game/source-name", {"source_name": "  Sample Quest - Console  "}).get_json()
    assert data["settings"]["source_name"] == "Sample Quest - Console"
    assert client.get("/api/game/state").get_json()["settings"]["source_name"] == "Sample Quest - Console"
    post(client, "/api/game/source-name", {"source_name": ""})
    assert GameOcrSettings.load().source_name == ""
    state.game_capture = None


def test_start_needs_a_ready_selection(client, backend):
    response = post(client, "/api/game/start", {"language": "japanese"})
    assert response.status_code == 400
    assert response.get_json()["title"] == "Missing selection"


class FakeCapture:
    """Stands for GameCaptureProcess: its process prints a line and exits right away."""

    created = []

    def __init__(
        self, language, convert_target, continuous, hotkey, open_browser=True, record_audio=True, freeze_hotkey=""
    ):
        self.args = dict(
            language=language,
            convert_target=convert_target,
            continuous=continuous,
            hotkey=hotkey,
            open_browser=open_browser,
        )
        self.stopped = False
        FakeCapture.created.append(self)

    def start(self, on_line, on_exit):
        on_line("Page: http://127.0.0.1:6677/\n")
        on_exit(0)

    def stop(self):
        self.stopped = True


class SyncThread:
    def __init__(self, target, args=(), daemon=None, name=None):
        self._target, self._args = target, args

    def start(self):
        self._target(*self._args)


def test_start_runs_the_capture_until_it_exits(client, state, backend, monkeypatch):
    ready_settings()
    post(client, "/api/game/trigger", {"continuous": True})
    FakeCapture.created = []
    monkeypatch.setattr(game, "GameCaptureProcess", FakeCapture)
    monkeypatch.setattr(web_jobs.threading, "Thread", SyncThread)
    assert (
        post(client, "/api/game/start", {"language": "mandarin_tw", "convert": "Simplified - China"}).status_code == 200
    )

    args = FakeCapture.created[0].args
    assert args["language"] is Language.MANDARIN_TW
    assert args["convert_target"] == "s"
    assert args["continuous"] is True
    assert args["open_browser"] is False
    assert not state.running
    assert state.game_language is None
    assert state.game_capture is None
    texts = [event.get("text", "") for _, event in state.bus.events_after(0)]
    assert "Page: http://127.0.0.1:6677/\n" in texts
    assert "\nCapture stopped (code 0).\n" in texts
    assert {"type": "finish", "kind": "game"} in [event for _, event in state.bus.events_after(0)]


def test_start_failure_ends_the_job(client, state, backend, monkeypatch):
    class Broken(FakeCapture):
        def start(self, on_line, on_exit):
            raise OSError("python not found")

    ready_settings()
    monkeypatch.setattr(game, "GameCaptureProcess", Broken)
    monkeypatch.setattr(web_jobs.threading, "Thread", SyncThread)
    post(client, "/api/game/start", {"language": "japanese"})
    events = [event for _, event in state.bus.events_after(0)]
    assert "python not found" in "".join(event.get("text", "") for event in events)
    assert events[-1] == {"type": "finish", "kind": "game"}
    assert state.game_capture is None and not state.running


def test_selection_is_locked_while_capturing(client, state, backend):
    ready_settings()
    state.game_capture = FakeCapture(Language.JAPANESE, None, False, "F9")
    assert post(client, "/api/game/area", {"area": "text", "region": [0, 0, 1, 1]}).status_code == 409
    assert post(client, "/api/game/window", {"id": 1}).status_code == 409
    assert client.get("/api/game/state").get_json()["running"] is True


def test_stop_terminates_the_subprocess(client, state, monkeypatch):
    monkeypatch.setattr(game.threading, "Thread", SyncThread)
    assert post(client, "/api/game/stop").get_json() == {"stopping": False}
    capture_process = FakeCapture(Language.JAPANESE, None, False, "F9")
    state.game_capture = capture_process
    assert post(client, "/api/game/stop").get_json() == {"stopping": True}
    assert capture_process.stopped


def test_language_tag_of_the_running_game(client, state, backend):
    state.game_capture, state.game_language = FakeCapture(Language.MANDARIN_TW, None, False, "F9"), "zh-Hant"
    assert client.get("/api/game/state").get_json()["language_tag"] == "zh-Hant"
    assert Language.CANTONESE_HK.profile.tag == "yue-Hant"
    assert Language.JAPANESE.profile.tag == "ja-JP"


def test_game_page(client):
    page = client.get("/game/")
    assert page.status_code == 200 and b"game.js" in page.data


def test_profiles(client, backend, state):
    ready_settings()
    data = post(
        client, "/api/game/profiles", {"name": "Quest", "language": "mandarin_tw", "convert": "Simplified - China"}
    ).get_json()
    quest = data["profiles"][0]["id"]
    assert data["settings"]["profile"] == quest
    assert (data["settings"]["language"], data["settings"]["convert"]) == ("mandarin_tw", "Simplified - China")
    post(client, "/api/game/profiles/select", {"id": ""})
    post(client, "/api/game/window", {"id": 2})
    assert client.get("/api/game/state").get_json()["settings"]["text_region"] is None
    settings = post(client, "/api/game/profiles/select", {"id": quest}).get_json()["settings"]
    assert (settings["window_label"], settings["text_region"]) == ("SampleApp - Sample Quest", [0, 0.5, 1, 0.5])
    assert (
        post(client, "/api/game/profiles/rename", {"id": quest, "name": "Quest 2"}).get_json()["profiles"][0]["name"]
        == "Quest 2"
    )
    assert post(client, "/api/game/profiles", {"name": "quest 2"}).status_code == 400
    assert post(client, "/api/game/profiles/select", {"id": "unknown"}).status_code == 404
    state.game_capture = object()
    for path in ("profiles", "profiles/select", "profiles/delete"):
        assert post(client, f"/api/game/{path}", {"id": quest, "name": "x"}).status_code == 409
    state.game_capture = None
    assert post(client, "/api/game/profiles/delete", {"id": quest}).get_json()["profiles"] == []


def test_a_profile_of_another_system_is_not_selected(client, backend):
    ready_settings()
    quest = post(client, "/api/game/profiles", {"name": "Quest"}).get_json()["settings"]["profile"]
    post(client, "/api/game/profiles/select", {"id": ""})
    settings = GameOcrSettings.load()
    from miningcat.application.game_ocr import profiles

    other = profiles.settings_of(quest, settings)
    other.backend = "elsewhere"
    other.save()
    settings.save()
    assert post(client, "/api/game/profiles/select", {"id": quest}).status_code == 400
    assert GameOcrSettings.load().backend == "fake"


def test_start_remembers_the_language(client, backend, monkeypatch):
    ready_settings()
    monkeypatch.setattr(game, "GameCaptureProcess", FakeCapture)
    monkeypatch.setattr(web_jobs.threading, "Thread", SyncThread)
    post(client, "/api/game/start", {"language": "mandarin_tw", "convert": "Simplified - China"})
    settings = GameOcrSettings.load()
    assert (settings.language, settings.convert) == ("mandarin_tw", "Simplified - China")


@pytest.mark.parametrize(
    "status, ready",
    [
        ({"device": None, "frames": 0, "idle": False}, False),
        ({"device": "iPhone", "frames": 0, "idle": False}, False),  # There is no image yet.
        ({"device": "iPhone", "frames": 9, "idle": True}, False),
        ({"device": "iPhone", "frames": 9, "idle": False}, True),
    ],
)
def test_the_phone_is_ready_once_it_sends_its_screen(client, monkeypatch, status, ready):
    monkeypatch.setattr(airplay, "ensure_service", lambda: status)
    assert post(client, "/api/game/phone").get_json() == {
        "ready": ready,
        "device": status["device"],
        "receiver": "MiningCat",
    }


def test_the_profile_is_left_with_the_window_picked_for_another_game(client, backend):
    settings = ready_settings()
    settings.profile, settings.source_name = "abc", "Quest"
    settings.save()
    data = post(client, "/api/game/window", {"source": "fake", "id": 2, "leave_profile": True}).get_json()["settings"]
    assert (data["profile"], data["source_name"], data["window_label"]) == ("", "", "Browser")


def test_a_folder_is_picked_with_the_system_folder_picker(client, backend, tmp_path, monkeypatch):
    picked = []
    monkeypatch.setattr(game.desktop, "pick_folder", lambda title: picked.pop(0))
    picked.append(None)
    assert post(client, "/api/game/folder").get_json()["cancelled"] is True
    picked.append(tmp_path)
    settings = post(client, "/api/game/folder").get_json()["settings"]
    assert (settings["source"], settings["window_label"]) == ("folder", str(tmp_path))
    assert GameOcrSettings.load().backend_state["path"] == str(tmp_path.resolve())
    picked.append(tmp_path / "missing")
    response = post(client, "/api/game/folder")
    assert response.status_code >= 400
    assert "no folder" in response.get_json()["error"]


def test_a_missing_folder_picker_is_explained(client, backend, monkeypatch):
    def fail(title):
        raise game.desktop.FolderPickerError("No folder picker found: install zenity.")

    monkeypatch.setattr(game.desktop, "pick_folder", fail)
    response = post(client, "/api/game/folder")
    assert response.status_code == 400
    assert "zenity" in response.get_json()["error"]


def test_replaced_names_are_kept_with_the_profile(client, backend, state):
    ready_settings()
    post(client, "/api/game/profiles", {"name": "Quest", "language": "mandarin_tw", "convert": ""})
    pairs = [
        {"name": "小美", "replacement": "她"},
        {"name": "", "replacement": "他"},
        {"name": "Alex", "replacement": "妳"},
    ]
    settings = post(client, "/api/game/replacements", {"replacements": pairs}).get_json()["settings"]
    expected = [{"name": "小美", "replacement": "她"}, {"name": "Alex", "replacement": "妳"}]
    assert settings["replacements"] == expected
    assert GameOcrSettings.load().replacements == {"小美": "她", "Alex": "妳"}
    profile = client.get("/api/game/state").get_json()["profiles"][0]["id"]
    post(client, "/api/game/profiles/select", {"id": ""})
    post(client, "/api/game/replacements", {"replacements": []})
    assert post(client, "/api/game/profiles/select", {"id": profile}).get_json()["settings"]["replacements"] == expected
    # For another game in another folder, its names aren't that game's.
    settings = post(client, "/api/game/window", {"id": 2, "leave_profile": True}).get_json()["settings"]
    assert (settings["profile"], settings["replacements"]) == ("", [])
    state.game_capture = object()
    assert post(client, "/api/game/replacements", {"replacements": []}).status_code == 409


def test_the_pronouns_of_each_language_are_offered(client, backend):
    pronouns = client.get("/api/game/state").get_json()["pronouns"]
    assert pronouns["mandarin_tw"] == ["我", "你", "妳", "他", "她", "它"]
    assert set(pronouns) == set(Language.ids())


def test_the_areas_of_a_folder_are_selected_on_its_newest_screenshots(client, backend, tmp_path, monkeypatch):
    for index in range(game.PREVIEW_SHOTS + 2):
        Image.new("RGB", (40, 20), (index, 0, 0)).save(tmp_path / f"{index:02}.png")
    monkeypatch.setattr(game.desktop, "pick_folder", lambda title: tmp_path)
    post(client, "/api/game/folder")
    data = post(client, "/api/game/frame", {"area": "screenshot"}).get_json()
    assert len(data["frames"]) == game.PREVIEW_SHOTS
    assert client.get(data["frames"][-1]).mimetype == "image/jpeg"
