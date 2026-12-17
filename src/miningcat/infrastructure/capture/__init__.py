import importlib
import sys
from dataclasses import dataclass

from miningcat.infrastructure.capture.base import CaptureBackend, CaptureError, WindowInfo


@dataclass(frozen=True)
class BackendInfo:
    id: str
    label: str
    platforms: tuple[str, ...]  # These are sys.platform values.
    module: str
    class_name: str
    records_audio: bool = False  # Its audio_recorder() records the window's sound for the cards.


BACKENDS: tuple[BackendInfo, ...] = (
    BackendInfo(
        id="linux_wayland",
        label="Linux (Tested on Ubuntu, Wayland)",
        platforms=("linux",),
        module="miningcat.infrastructure.capture.linux_wayland",
        class_name="WaylandPortalCapture",
    ),
    BackendInfo(
        id="macos",
        label="macOS",
        platforms=("darwin",),
        module="miningcat.infrastructure.capture.macos",
        class_name="MacOSCapture",
        records_audio=True,
    ),
    BackendInfo(
        id="windows",
        label="Windows",
        platforms=("win32",),
        module="miningcat.infrastructure.capture.windows",
        class_name="WindowsCapture",
    ),
)


# Webcams and capture cards (a console or another computer plugged through HDMI): the same OpenCV code on every OS.
WEBCAM = BackendInfo(
    id="webcam",
    label="Webcam / capture card",
    platforms=("linux", "darwin", "win32"),
    module="miningcat.infrastructure.capture.webcam",
    class_name="WebcamCapture",
    records_audio=True,  # The sound is the capture card's own, or an audio input chosen with the camera (see webcam_audio.py).
)


# A phone or tablet mirroring its screen and sound to MiningCat with AirPlay (MiningCat is the receiver, see airplay/).
AIRPLAY = BackendInfo(
    id="airplay",
    label="iPhone / iPad (AirPlay)",
    platforms=("linux", "darwin", "win32"),
    module="miningcat.infrastructure.capture.airplay.backend",
    class_name="AirPlayCapture",
    records_audio=True,
)


# An Android phone or tablet, through adb (USB or Wireless debugging): MiningCat runs scrcpy's server on it, see android/.
ANDROID = BackendInfo(
    id="android",
    label="Android (via USB or Wi-Fi)",
    platforms=("linux", "darwin", "win32"),
    module="miningcat.infrastructure.capture.android.backend",
    class_name="AndroidCapture",
    records_audio=True,
)

# A folder of screenshots (a console's, without a capture card): each image arriving in it is captured once, see folder.py.
FOLDER = BackendInfo(
    id="folder",
    label="Folder of screenshots",
    platforms=("linux", "darwin", "win32"),
    module="miningcat.infrastructure.capture.folder",
    class_name="FolderCapture",
)

# The sources that aren't a window, the same on every OS.
DEVICES = (WEBCAM, AIRPLAY, ANDROID, FOLDER)


# Window capture backend of the platform.
def backend_info(platform: str | None = None) -> BackendInfo | None:
    platform = platform or sys.platform
    return next((backend for backend in BACKENDS if platform in backend.platforms), None)


def create_backend(platform: str | None = None) -> CaptureBackend:
    platform = platform or sys.platform
    info = backend_info(platform)
    if info is None:
        supported = ", ".join(backend.label for backend in BACKENDS)
        raise CaptureError(
            f"Video game / screen share capture isn't supported on '{platform}' yet (supported: {supported})."
        )
    return _instantiate(info)


# What the video game source can capture on the platform: windows (its window backend), then webcams / capture cards, then a phone or tablet mirroring to MiningCat (AirPlay, Android), then a folder of screenshots.
def sources(platform: str | None = None) -> list[BackendInfo]:
    platform = platform or sys.platform
    window = backend_info(platform)
    return ([window] if window else []) + [source for source in DEVICES if platform in source.platforms]


def source_info(backend_id: str | None, platform: str | None = None) -> BackendInfo | None:
    return next((source for source in sources(platform) if source.id == backend_id), None)


# Backend of one of sources(), by id (the `backend` saved in the settings).
def create_source(backend_id: str, platform: str | None = None) -> CaptureBackend:
    info = source_info(backend_id, platform)
    if info is None:
        raise CaptureError(f"Capture source '{backend_id}' isn't available on '{platform or sys.platform}'.")
    return _instantiate(info) if info in DEVICES else create_backend(platform)


def _instantiate(info: BackendInfo) -> CaptureBackend:
    module = importlib.import_module(info.module)
    return getattr(module, info.class_name)()


__all__ = [
    "AIRPLAY",
    "ANDROID",
    "BACKENDS",
    "DEVICES",
    "FOLDER",
    "WEBCAM",
    "BackendInfo",
    "CaptureBackend",
    "CaptureError",
    "WindowInfo",
    "backend_info",
    "create_backend",
    "create_source",
    "source_info",
    "sources",
]
