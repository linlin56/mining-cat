"""The "iPhone / iPad (AirPlay)" capture source: the screen and sound a phone mirrors to MiningCat, asked for to the
AirPlay service (service.py), which this starts if it isn't running yet."""

from miningcat.infrastructure.capture.airplay import HOST, NAME, PORT
from miningcat.infrastructure.capture.base import CaptureBackend, CaptureError, WindowInfo
from miningcat.infrastructure.capture.mirroring.client import LocalService, RemoteAudioRecorder, RemoteVideoStream

NOT_MIRRORING = (
    f"Nothing is mirrored to MiningCat: on the phone or tablet, open Control Center > Screen Mirroring, "
    f"and choose {NAME} (on the same Wi-Fi as this computer)."
)
QUIET = (
    "The phone stopped sending its screen (locked, out of the Wi-Fi...). Unlock it; if the image doesn't come back, "
    f"stop Screen Mirroring on it and choose {NAME} again."
)
STOPPED = "The AirPlay receiver stopped: select the source again."


def _check_installed() -> None:
    from miningcat.infrastructure.system import components

    if not components.installed(components.AIRPLAY):
        raise CaptureError(
            "The AirPlay receiver isn't installed: install it from Settings › Components "
            "(or with `make install-airplay`)."
        )


# The service, kept for this process's lifetime: it stops when this process ends.
SERVICE = LocalService("airplay", PORT, "The AirPlay receiver", _check_installed, HOST)


def status() -> dict | None:
    """The service's status, None when it isn't running."""
    return SERVICE.status()


def ensure_service() -> dict:
    """Starts the AirPlay service if it isn't running: phones list MiningCat from then on. Returns its status."""
    return SERVICE.ensure()


def _refusal(status_code: int) -> str:
    return QUIET if status_code == 410 else NOT_MIRRORING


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

    def grab_frame(self):
        return SERVICE.frame(_refusal, STOPPED)

    def video_stream(self, fps: int):
        return AirPlayVideoStream()

    def audio_recorder(self):
        return RemoteAudioRecorder(SERVICE)


class AirPlayVideoStream(RemoteVideoStream):
    def __init__(self, host: str = HOST, port: int = PORT):
        super().__init__(host, port, _refusal, STOPPED, name="airplay")
