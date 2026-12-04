"""The sound of a capture card (or of a webcam's microphone): the audio input that comes with the video device, recorded
by FFmpeg into an AudioRing, like a window's sound (see audio.py).

A capture card is two devices for the OS, a camera and an audio input, which aren't linked anywhere but on Linux (the
same USB device): elsewhere the input is found by its name, and can be chosen in the camera picker."""

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from miningcat.infrastructure.capture.audio import AudioRecorder
from miningcat.infrastructure.capture.base import CaptureError

RATE = 48000
# Read from FFmpeg 50 ms at a time: each chunk is timed as it arrives (see AudioRing.write).
_CHUNK_BYTES = RATE // 20 * 4
_START_TIMEOUT_S = 5
_SYS_SOUND = Path("/sys/class/sound")
_SYS_V4L = Path("/sys/class/video4linux")

MACOS_MICROPHONE_HINT = (
    "MiningCat needs the Microphone permission to record the capture card's sound.\n"
    "Open System Settings > Privacy & Security > Microphone, "
    "enable the app you launched MiningCat from (Terminal, iTerm2, VS Code...), then restart that app."
)
# AVAuthorizationStatus values.
_AV_NOT_DETERMINED, _AV_AUTHORIZED = 0, 3

# Words of device names that don't tell which device it is: "USB Video" and "USB Digital Audio" aren't the same one.
# fmt: off
_GENERIC = {"usb", "video", "audio", "capture", "device", "digital", "interface", "input", "hd", "the", "camera",
            "microphone", "mic", "line", "in", "for", "and", "with", "stereo", "analog", "of"}
# fmt: on


@dataclass(frozen=True)
class AudioInput:
    id: str  # what FFmpeg opens: the device's name (macOS, Windows), plughw:CARD=...,DEV=... (Linux)
    label: str


def _words(name: str) -> set[str]:
    return set(re.findall(r"[a-z0-9][a-z0-9.+]*", name.lower())) - _GENERIC


def match_by_name(camera: str, inputs: list[AudioInput]) -> AudioInput | None:
    """The input named like the camera ("Game Capture HD60 S+" and "Game Capture HD60 S+ Audio"), the one sharing the
    most telling words; None when none shares any (a laptop's camera and its microphone: not recorded unless chosen)."""
    exact = next((i for i in inputs if i.label.casefold() == camera.casefold()), None)
    if exact is not None:
        return exact
    wanted = _words(camera)
    scored = [(len(wanted & _words(i.label)), i) for i in inputs]
    best = max(scored, key=lambda pair: pair[0], default=(0, None))
    return best[1] if best[0] > 0 else None


def suggested(
    camera_index: int,
    camera: str,
    inputs: list[AudioInput],
    platform: str | None = None,
    sys_sound: Path = _SYS_SOUND,
    sys_v4l: Path = _SYS_V4L,
) -> AudioInput | None:
    """The audio input of the camera: on Linux the one of the same USB device, else the one named like it."""
    if (platform or sys.platform) == "linux":
        same_device = _linux_same_device(camera_index, inputs, sys_sound, sys_v4l)
        if same_device is not None:
            return same_device
    return match_by_name(camera, inputs)


def list_inputs(dshow_output: str | None = None) -> list[AudioInput]:
    """The audio inputs of this computer. `dshow_output`: ffmpeg's DirectShow device list (Windows), when already
    listed for the cameras."""
    if sys.platform == "darwin":
        return _macos_inputs()
    if sys.platform == "linux":
        return linux_inputs()
    if sys.platform == "win32":
        return parse_directshow_audio(dshow_output if dshow_output is not None else directshow_list())
    return []


# ---------------------------------------------------------------- Linux


def linux_inputs(sys_sound: Path = _SYS_SOUND) -> list[AudioInput]:
    """The ALSA capture devices (pcmC<card>D<device>c), named after their card."""
    if not sys_sound.is_dir():
        return []
    inputs = []
    for pcm in sorted(sys_sound.glob("pcmC*D*c"), key=lambda p: tuple(map(int, re.findall(r"\d+", p.name)))):
        card, device = re.findall(r"\d+", pcm.name)
        try:
            card_id = (sys_sound / f"card{card}" / "id").read_text().strip()
        except OSError:
            continue
        product = _usb_product(sys_sound / f"card{card}" / "device")
        label = f"{product} ({card_id})" if product and product != card_id else card_id
        inputs.append(
            AudioInput(f"plughw:CARD={card_id},DEV={device}", label if device == "0" else f"{label} #{device}")
        )
    return inputs


def _usb_device(interface: Path) -> Path | None:
    """The USB device of a sysfs interface (…/1-2/1-2:1.0 -> …/1-2), None when it isn't one."""
    try:
        resolved = interface.resolve(strict=True)
    except OSError:
        return None
    return resolved.parent if ":" in resolved.name else None


def _usb_product(interface: Path) -> str:
    device = _usb_device(interface)
    try:
        return (device / "product").read_text().strip() if device else ""
    except OSError:
        return ""


def _linux_same_device(
    camera_index: int, inputs: list[AudioInput], sys_sound: Path, sys_v4l: Path
) -> AudioInput | None:
    camera_device = _usb_device(sys_v4l / f"video{camera_index}" / "device")
    if camera_device is None:
        return None
    for audio_input in inputs:
        card_id = re.match(r"plughw:CARD=([^,]+)", audio_input.id)
        if card_id is None:
            continue
        for card in sys_sound.glob("card*"):
            try:
                if (card / "id").read_text().strip() == card_id.group(1) and _usb_device(
                    card / "device"
                ) == camera_device:
                    return audio_input
            except OSError:
                continue
    return None


# ---------------------------------------------------------------- Windows

_DSHOW_AUDIO = re.compile(r'"(?P<name>[^"]+)"\s+\(audio\)')


def directshow_list() -> str:
    """ffmpeg's list of the DirectShow devices (on its standard error), "" without ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return ""
    try:
        return subprocess.run(
            [ffmpeg, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        ).stderr
    except OSError, subprocess.TimeoutExpired:
        return ""


def parse_directshow_audio(output: str) -> list[AudioInput]:
    return [AudioInput(m["name"], m["name"]) for m in _DSHOW_AUDIO.finditer(output)]


# ---------------------------------------------------------------- macOS


def _macos_inputs() -> list[AudioInput]:
    try:
        import AVFoundation as AV
    except ImportError:
        return []
    types = [
        t
        for t in (
            getattr(AV, "AVCaptureDeviceTypeMicrophone", None),
            getattr(AV, "AVCaptureDeviceTypeBuiltInMicrophone", None),
            getattr(AV, "AVCaptureDeviceTypeExternal", None) or getattr(AV, "AVCaptureDeviceTypeExternalUnknown", None),
        )
        if t is not None
    ]
    session = AV.AVCaptureDeviceDiscoverySession.discoverySessionWithDeviceTypes_mediaType_position_(
        list(dict.fromkeys(types)), AV.AVMediaTypeAudio, AV.AVCaptureDevicePositionUnspecified
    )
    names = dict.fromkeys(str(device.localizedName()) for device in session.devices())
    return [AudioInput(name, name) for name in names]


def _check_macos_permission() -> None:
    """Recording an audio input needs the Microphone permission: asked for the first time, explained when denied."""
    try:
        import AVFoundation as AV
    except ImportError:
        return
    status = AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeAudio)
    if status == _AV_NOT_DETERMINED:
        AV.AVCaptureDevice.requestAccessForMediaType_completionHandler_(AV.AVMediaTypeAudio, lambda _granted: None)
        raise CaptureError(
            "Allow the microphone access asked by macOS (for the capture card's sound), then start again."
        )
    if status != _AV_AUTHORIZED:
        raise CaptureError(MACOS_MICROPHONE_HINT)


# ---------------------------------------------------------------- recording


def ffmpeg_input(input_id: str, platform: str | None = None) -> list[str]:
    """FFmpeg's options opening an audio input."""
    platform = platform or sys.platform
    if platform == "darwin":
        return ["-f", "avfoundation", "-i", f":{input_id}"]
    if platform == "linux":
        return ["-f", "alsa", "-i", input_id]
    if platform == "win32":
        # DirectShow buffers half a second by default: the chunks would be timed that late.
        return ["-f", "dshow", "-audio_buffer_size", "50", "-i", f"audio={input_id}"]
    raise CaptureError(f"Recording an audio input isn't supported on '{platform}'.")


def ffmpeg_command(input_args: list[str], ffmpeg: str = "ffmpeg") -> list[str]:
    """The FFmpeg command recording an input (see ffmpeg_input()): mono float32 at RATE on its standard output."""
    return [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        *input_args,
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-f",
        "f32le",
        "pipe:1",
    ]


class FfmpegAudioRecorder(AudioRecorder):
    """Records an audio input (see list_inputs()) with FFmpeg, from start() until close(). `input_args`: FFmpeg's
    options opening it, the system's for the input by default (see ffmpeg_input())."""

    def __init__(self, audio_input: AudioInput, input_args: list[str] | None = None):
        super().__init__(RATE)
        self._input = audio_input
        self._input_args = input_args
        self._process: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._first = threading.Event()

    def start(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise CaptureError("ffmpeg isn't installed: it records the capture card's sound.")
        if self._input_args is None and sys.platform == "darwin":
            _check_macos_permission()
        self._process = subprocess.Popen(
            ffmpeg_command(self._input_args or ffmpeg_input(self._input.id), ffmpeg=ffmpeg),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        self._thread = threading.Thread(target=self._read, name="capture-card-audio", daemon=True)
        self._thread.start()
        deadline = time.monotonic() + _START_TIMEOUT_S
        while not self._first.wait(0.1):
            if self._process.poll() is not None or time.monotonic() > deadline:
                error = self._error()
                self.close()
                raise CaptureError(f"'{self._input.label}' can't be recorded: {error or 'it sent no sound in time'}")

    def _read(self) -> None:
        pending = b""
        stream = self._process.stdout
        while True:
            data = stream.read1(_CHUNK_BYTES) if hasattr(stream, "read1") else stream.read(_CHUNK_BYTES)
            if not data:
                return
            pending += data
            whole = len(pending) // 4 * 4
            if whole:
                self.ring.write(np.frombuffer(pending[:whole], dtype="<f4"))
                pending = pending[whole:]
                self._first.set()

    def _error(self) -> str:
        if self._process is None or self._process.poll() is None:
            return ""
        try:
            return self._process.stderr.read().decode("utf-8", "replace").strip().splitlines()[-1]
        except OSError, ValueError, IndexError:
            return ""

    def close(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
