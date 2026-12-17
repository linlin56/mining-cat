"""The side of MiningCat's processes of a mirroring service (server.py's API): starting the service if it isn't running
yet, and the screen and sound it receives, as a CaptureBackend gives them."""

import http.client
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable

import cv2
import numpy as np
from PIL import Image

from miningcat.config.paths import paths
from miningcat.config.runtime import SRC_DIR, module_command
from miningcat.infrastructure.capture.audio import AudioRecorder
from miningcat.infrastructure.capture.base import CaptureError
from miningcat.infrastructure.capture.video import VideoStream

_START_TIMEOUT_S = 10
_RETRY_S = 0.5


class LocalService:
    """The service `python -m miningcat <command>`, answering on 127.0.0.1:`port`. Started by the first process asking
    for it, it stops with that process: it ends when its standard input closes. `label` names it in the messages
    ("The AirPlay receiver"); `check_installed()` raises CaptureError when its component isn't installed."""

    def __init__(
        self,
        command: str,
        port: int,
        label: str,
        check_installed: Callable[[], None] = lambda: None,
        host: str = "127.0.0.1",
    ):
        self.command, self.host, self.port, self.label = command, host, port, label
        self.url = f"http://{host}:{port}/"
        self._check_installed = check_installed
        self._process: subprocess.Popen | None = None
        self._starting = threading.Lock()

    @property
    def log_path(self):
        return paths.output / f"{self.command}.log"

    def get(self, path: str, timeout: float = 5) -> tuple[bytes, dict]:
        with urllib.request.urlopen(self.url + path, timeout=timeout) as response:
            return response.read(), dict(response.headers)

    def post(self, path: str, body: dict, timeout: float = 30, method: str = "POST") -> dict:
        """A JSON request; an error answer raises CaptureError with its message."""
        request = urllib.request.Request(
            self.url + path, data=json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            try:
                message = json.loads(exc.read()).get("error")
            except ValueError, OSError:
                message = None
            raise CaptureError(message or f"{self.label} refused the request ({exc.code}).") from exc
        except (urllib.error.URLError, OSError) as exc:
            if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
                raise CaptureError(f"{self.label} didn't answer in time: try again.") from exc
            raise CaptureError(f"{self.label} stopped: select the source again.") from exc

    def status(self, path: str = "status") -> dict | None:
        """The service's status (or another JSON it gives), None when it isn't running."""
        try:
            return json.loads(self.get(path, timeout=1)[0])
        except urllib.error.URLError, OSError, ValueError:
            return None

    def ensure(self) -> dict:
        """Starts the service if it isn't running. Returns its status."""
        # Services start one at a time, because a second one would replace the first, whose end closes it.
        with self._starting:
            current = self.status()
            if current is not None:
                return current
            self._check_installed()
            if self._process is None or self._process.poll() is not None:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("ab") as out:
                    self._process = subprocess.Popen(
                        module_command("miningcat", self.command),
                        stdin=subprocess.PIPE,
                        stdout=out,
                        stderr=subprocess.STDOUT,
                        cwd=str(SRC_DIR),
                        env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"},
                    )
            deadline = time.monotonic() + _START_TIMEOUT_S
            while time.monotonic() < deadline:
                if self._process.poll() is not None:
                    raise CaptureError(f"{self.label} couldn't start: see {self.log_path}.")
                current = self.status()
                if current is not None:
                    return current
                time.sleep(0.2)
            raise CaptureError(f"{self.label} didn't start in time.")

    def frame(self, refusal: Callable[[int], str], stopped: str) -> Image.Image:
        """The latest image (see server.py's /frame), `refusal(status)` the message of an error answer."""
        try:
            data, headers = self.get("frame")
        except urllib.error.HTTPError as exc:
            raise CaptureError(refusal(exc.code)) from exc
        except (urllib.error.URLError, OSError) as exc:
            raise CaptureError(stopped) from exc
        size = (int(headers["X-Width"]), int(headers["X-Height"]))
        return Image.frombytes("RGB", size, data)


# While the images don't come, how often `renew` is called.
_RENEW_S = 5.0


class RemoteVideoStream(VideoStream):
    """The device's images as they come: asked for one after the other on one connection, the service answering when
    there's a new one. `refusal(status)`: the message of an error answer; `stopped`: the service isn't there.
    `renew()`: called every _RENEW_S while the images don't come, to ask the service for them again (it restarted...)."""

    def __init__(
        self,
        host: str,
        port: int,
        refusal: Callable[[int], str],
        stopped: str,
        name: str = "mirroring",
        renew: Callable[[], None] | None = None,
    ):
        super().__init__()
        self._address = host, port
        self._refusal, self._stopped = refusal, stopped
        self._renew, self._renewed_at = renew, 0.0
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name=f"{name}-video")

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
                    self._fail(self._refusal(response.status))
                    number = "0"  # The image is sent again when the device is back, even unchanged.
                    self._renew_now()
                    self._stopping.wait(_RETRY_S)
                    continue
                number = response.headers["X-Frame"]
                shape = int(response.headers["X-Height"]), int(response.headers["X-Width"]), 3
                self._put(cv2.cvtColor(np.frombuffer(data, np.uint8).reshape(shape), cv2.COLOR_RGB2BGR))
            except OSError, http.client.HTTPException:
                connection, number = None, "0"
                self._fail(self._stopped)
                self._renew_now()
                self._stopping.wait(_RETRY_S)
            except Exception as exc:
                self._fail(f"{type(exc).__name__}: {exc}")
                self._stopping.wait(_RETRY_S)
        if connection is not None:
            connection.close()

    def _renew_now(self) -> None:
        if self._renew is None or time.monotonic() - self._renewed_at < _RENEW_S:
            return
        self._renewed_at = time.monotonic()
        try:
            self._renew()
        except (
            Exception
        ) as exc:  # The failure is reported, and the next images or the next renewal tell whether it lasts.
            self._fail(str(exc) if isinstance(exc, CaptureError) else f"{type(exc).__name__}: {exc}")


class RemoteRing:
    """The service's sound, read like an AudioRing (see capture/audio.py), on the same clock."""

    def __init__(self, service: LocalService, rate: int = 44100):
        self._service = service
        self.rate = rate

    @staticmethod
    def now() -> float:
        return time.monotonic()

    def read(self, start: float, end: float) -> tuple[float, np.ndarray]:
        try:
            data, headers = self._service.get(f"audio?start={start!r}&end={end!r}")
        except urllib.error.URLError, OSError:
            return start, np.zeros(0, dtype=np.float32)
        self.rate = int(headers["X-Rate"])
        return float(headers["X-Start"]), np.frombuffer(data, dtype="<f4").astype(np.float32)


class RemoteAudioRecorder(AudioRecorder):
    """The service records the sound all along: there's nothing to start."""

    def __init__(self, service: LocalService):
        self._service = service
        self.ring = RemoteRing(service)

    def start(self) -> None:
        if self._service.status() is None:
            raise CaptureError(f"{self._service.label} isn't running.")
