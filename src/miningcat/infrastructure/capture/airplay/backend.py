"""The "iPhone / iPad (AirPlay)" capture source: the screen and sound a phone mirrors to MiningCat, asked for to the
AirPlay service (service.py), which this starts if it isn't running yet."""

import http.client
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request

import cv2
import numpy as np
from PIL import Image

from miningcat.config.paths import paths
from miningcat.config.runtime import SRC_DIR, module_command
from miningcat.infrastructure.capture.airplay import HOST, NAME, PORT
from miningcat.infrastructure.capture.audio import AudioRecorder
from miningcat.infrastructure.capture.base import CaptureBackend, CaptureError, WindowInfo
from miningcat.infrastructure.capture.video import VideoStream

_URL = f"http://{HOST}:{PORT}/"
_START_TIMEOUT_S = 10
NOT_MIRRORING = (
    f"Nothing is mirrored to MiningCat: on the phone or tablet, open Control Center > Screen Mirroring, "
    f"and choose {NAME} (on the same Wi-Fi as this computer)."
)
QUIET = (
    "The phone stopped sending its screen (locked, out of the Wi-Fi...). Unlock it; if the image doesn't come back, "
    f"stop Screen Mirroring on it and choose {NAME} again."
)
STOPPED = "The AirPlay receiver stopped: select the source again."
_RETRY_S = 0.5

# The service this process started: kept for its lifetime, as the service stops when its standard input closes.
_service: subprocess.Popen | None = None
_starting = threading.Lock()


def _get(path: str, timeout: float = 5) -> tuple[bytes, dict]:
    with urllib.request.urlopen(_URL + path, timeout=timeout) as response:
        return response.read(), dict(response.headers)


def status() -> dict | None:
    """The service's status, None when it isn't running."""
    try:
        return json.loads(_get("status", timeout=1)[0])
    except urllib.error.URLError, OSError, ValueError:
        return None


def ensure_service() -> dict:
    """Starts the AirPlay service if it isn't running: phones list MiningCat from then on. Returns its status."""
    # one at a time: a second service would replace the first one, whose end closes it
    with _starting:
        return _ensure_service()


def _ensure_service() -> dict:
    global _service
    current = status()
    if current is not None:
        return current
    from miningcat.infrastructure.system import components

    if not components.installed(components.AIRPLAY):
        raise CaptureError(
            "The AirPlay receiver isn't installed: install it from Settings › Components "
            "(or with `make install-airplay`)."
        )
    if _service is None or _service.poll() is not None:
        log = paths.output / "airplay.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as out:
            _service = subprocess.Popen(
                module_command("miningcat", "airplay"),
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=subprocess.STDOUT,
                cwd=str(SRC_DIR),
                env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"},
            )
    deadline = time.monotonic() + _START_TIMEOUT_S
    while time.monotonic() < deadline:
        if _service.poll() is not None:
            raise CaptureError(
                f"The AirPlay receiver couldn't start: see {paths.to_ref(paths.output / 'airplay.log')}."
            )
        current = status()
        if current is not None:
            return current
        time.sleep(0.2)
    raise CaptureError("The AirPlay receiver didn't start in time.")


class AirPlayCapture(CaptureBackend):
    """The phone mirroring now is the only "window": its id is 1 and its owner the phone's name."""

    has_system_picker = False

    def __init__(self):
        self._device: str | None = None

    def list_windows(self) -> list[WindowInfo]:
        device = ensure_service().get("device")
        return [WindowInfo(1, device)] if device else []

    def select_window(self, window: WindowInfo | None = None) -> None:
        self._device = window.owner if window else None

    def restore(self, state: dict) -> None:
        ensure_service()
        self._device = state.get("device")

    @property
    def state(self) -> dict:
        return {"device": self._device}

    @property
    def window_label(self) -> str:
        return self._device or "iPhone / iPad (AirPlay)"

    def grab_frame(self) -> Image.Image:
        try:
            data, headers = _get("frame")
        except urllib.error.HTTPError as exc:
            raise CaptureError(_refusal(exc.code)) from exc
        except (urllib.error.URLError, OSError) as exc:
            raise CaptureError(STOPPED) from exc
        size = (int(headers["X-Width"]), int(headers["X-Height"]))
        return Image.frombytes("RGB", size, data)

    def video_stream(self, fps: int):
        return AirPlayVideoStream()

    def audio_recorder(self):
        return AirPlayAudioRecorder()


def _refusal(status: int) -> str:
    return QUIET if status == 410 else NOT_MIRRORING


class AirPlayVideoStream(VideoStream):
    """The phone's images as they come: asked for one after the other on one connection, the service answering when
    there's a new one."""

    def __init__(self, host: str = HOST, port: int = PORT):
        super().__init__()
        self._address = host, port
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="airplay-video")

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stopping.set()
        if self._thread.is_alive():
            self._thread.join(timeout=6)

    def _run(self) -> None:
        connection, number = None, "0"
        while not self._stopping.is_set():
            try:
                if connection is None:
                    connection = http.client.HTTPConnection(*self._address, timeout=5)
                connection.request("GET", f"/frame?after={number}")
                response = connection.getresponse()
                data = response.read()
                if response.status == 204:
                    continue
                if response.status != 200:
                    self._fail(_refusal(response.status))
                    number = "0"  # the image is sent again when the phone is back, even unchanged
                    self._stopping.wait(_RETRY_S)
                    continue
                number = response.headers["X-Frame"]
                shape = int(response.headers["X-Height"]), int(response.headers["X-Width"]), 3
                self._put(cv2.cvtColor(np.frombuffer(data, np.uint8).reshape(shape), cv2.COLOR_RGB2BGR))
            except OSError, http.client.HTTPException:
                connection, number = None, "0"
                self._fail(STOPPED)
                self._stopping.wait(_RETRY_S)
            except Exception as exc:
                self._fail(f"{type(exc).__name__}: {exc}")
                self._stopping.wait(_RETRY_S)
        if connection is not None:
            connection.close()


class RemoteRing:
    """The service's sound, read like an AudioRing (see capture/audio.py), on the same clock."""

    def __init__(self, rate: int = 44100):
        self.rate = rate

    @staticmethod
    def now() -> float:
        return time.monotonic()

    def read(self, start: float, end: float) -> tuple[float, np.ndarray]:
        try:
            data, headers = _get(f"audio?start={start!r}&end={end!r}")
        except urllib.error.URLError, OSError:
            return start, np.zeros(0, dtype=np.float32)
        self.rate = int(headers["X-Rate"])
        return float(headers["X-Start"]), np.frombuffer(data, dtype="<f4").astype(np.float32)


class AirPlayAudioRecorder(AudioRecorder):
    """The service records the sound all along: there's nothing to start."""

    def __init__(self):
        self.ring = RemoteRing()

    def start(self) -> None:
        if status() is None:
            raise CaptureError("The AirPlay receiver isn't running.")
