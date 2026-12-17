"""The "Android (via USB or Wi-Fi)" capture source: the screen and sound of a phone or tablet, asked for to the Android
service (service.py), which this starts if it isn't running yet. The devices are listed with adb, here; the service
mirrors the one selected, found again by its serial number over USB or the Wi-Fi."""

import time
import zlib

from miningcat.infrastructure.capture.android import HOST, LABEL, PORT, SOUND_DEVICE, SOUNDS
from miningcat.infrastructure.capture.android.adb import Adb, Device
from miningcat.infrastructure.capture.base import CaptureBackend, CaptureError, WindowInfo
from miningcat.infrastructure.capture.mirroring.client import LocalService, RemoteAudioRecorder, RemoteVideoStream

NOT_MIRRORING = (
    "MiningCat isn't connected to the device: plug it in with USB, or turn on Wireless debugging on it "
    "(Developer options), on the same Wi-Fi as this computer."
)
STOPPED = "The Android service stopped: select the source again."
# The first image of a new session (scrcpy's server starting on the device, its encoder's first frame).
FIRST_FRAME_S = 8
# Starting a session may wait for the service's own reconnection, then finds the device on the Wi-Fi and starts the server.
# Each of these steps has its own time limit (adb.py, scrcpy.py).
SESSION_TIMEOUT_S = 180


def _check_installed() -> None:
    from miningcat.infrastructure.system import components

    if not components.installed(components.ANDROID):
        raise CaptureError(
            "The Android component isn't installed: install it from Settings › Components "
            "(or with `make install-android`)."
        )


# The service, kept for this process's lifetime: it stops when this process ends.
SERVICE = LocalService("android", PORT, "The Android service", _check_installed, HOST)


def release() -> None:
    """Ends the service's session, if it runs: another capture source was selected. The device's screen and sound are
    its own again (its sound may play on the computer, or be silent on it while it's recorded)."""
    if SERVICE.status() is None:
        return
    try:
        SERVICE.post("session", {}, method="DELETE")
    except CaptureError:
        pass  # It stopped meanwhile.


def _refusal(_status: int) -> str:
    return NOT_MIRRORING


def window_id(serial: str) -> int:
    """A device's id in the list, the same from one listing to the next."""
    return zlib.crc32(serial.encode())


class AndroidCapture(CaptureBackend):
    """Each device adb reaches is a "window": its owner the model, its title how it's reached."""

    has_system_picker = False

    def __init__(self, adb: Adb | None = None):
        self._adb = adb
        self._listed: dict[int, Device] = {}
        self._serial: str | None = None
        self._model = ""
        self._sound = SOUND_DEVICE
        self._session = False  # The service was asked for this device's session.

    @property
    def adb(self) -> Adb:
        if self._adb is None:
            _check_installed()
            self._adb = Adb()
        return self._adb

    def list_windows(self) -> list[WindowInfo]:
        self._listed = {window_id(device.serial): device for device in self.adb.devices()}
        return [
            WindowInfo(device_id, device.model, "USB" if device.transport.usb else "Wi-Fi")
            for device_id, device in self._listed.items()
        ]

    def select_window(self, window: WindowInfo | None = None) -> None:
        device = self._listed.get(window.id) if window else None
        if device is None:
            raise CaptureError("This device is gone: refresh the list and pick it again.")
        self._serial, self._model = device.serial, device.model
        self._session = False

    def select_sound(self, sound: str) -> None:
        """Where the device's sound plays while it's mirrored (SOUNDS)."""
        if sound not in SOUNDS:
            raise CaptureError(f"Unknown sound output: {sound!r}")
        self._sound = sound
        self._session = False

    def restore(self, state: dict) -> None:
        self._serial, self._model = state.get("serial"), state.get("model") or ""
        self._sound = state.get("sound") if state.get("sound") in SOUNDS else SOUND_DEVICE
        self._start_session()

    def renew(self) -> None:
        """Asks the service for the session again when it doesn't mirror this device any more: it restarted (the
        process that started it ended), or another process asked for another device. Started if it isn't running."""
        target = SERVICE.status("session")
        if target == {"serial": self._serial, "sound": self._sound}:
            return  # The service is already connecting to it again by itself.
        self._session = False
        self._start_session()

    def _start_session(self) -> None:
        """Asks the service for the selected device's session (it keeps it if it's the same)."""
        if not self._serial:
            raise CaptureError("Select the device again.")
        if not self._session:
            SERVICE.ensure()
            SERVICE.post("session", {"serial": self._serial, "sound": self._sound}, timeout=SESSION_TIMEOUT_S)
            self._session = True

    @property
    def state(self) -> dict:
        return {"serial": self._serial, "model": self._model, "sound": self._sound}

    @property
    def window_label(self) -> str:
        return self._model or LABEL

    def grab_frame(self):
        self._start_session()
        deadline = time.monotonic() + FIRST_FRAME_S
        renewed = False
        while True:
            try:
                return SERVICE.frame(_refusal, STOPPED)
            except CaptureError:
                if time.monotonic() > deadline:
                    raise
                if not renewed:
                    renewed = True
                    self.renew()
                time.sleep(0.3)

    def video_stream(self, fps: int):
        self._start_session()
        return RemoteVideoStream(HOST, PORT, _refusal, STOPPED, name="android", renew=self.renew)

    def audio_recorder(self):
        self._start_session()
        return RemoteAudioRecorder(SERVICE)
