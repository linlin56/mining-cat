"""A mirroring session: scrcpy's server run on the device through adb, its screen (H.264) and sound (Opus) received
on two sockets and decoded with PyAV. The protocol is scrcpy's (doc/develop.md and server/…/Streamer.java of
tools.SCRCPY_VERSION, which it must match):

- the server is sent to the device, and started with `app_process`, its options as key=value arguments;
- the computer connects to it through an adb forward: the video socket first (the server sends a dummy byte on it, so
  that a connection reaching no server can be told), then the audio one, then the device's name (64 bytes);
- each socket starts with its codec's id (u32; for the sound, 0: disabled, 1: an error), then the packets: a 12-byte
  header (a session packet, flag 0x80…: the video's size, after a rotation; else the flags config and key frame and
  the PTS in a u64, then the payload's size in a u32) and the payload."""

import random
import socket
import struct
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import av
import numpy as np

from miningcat.infrastructure.capture.android import SOUND_DEVICE, tools
from miningcat.infrastructure.capture.android.adb import Adb
from miningcat.infrastructure.capture.base import CaptureError

REMOTE_PATH = "/data/local/tmp/scrcpy-server.jar"
AUDIO_RATE = 48000
_HEADER = 12
_DEVICE_NAME = 64
_CONNECT_TIMEOUT_S = 10
_SESSION_FLAG = 0x80
_CONFIG_FLAG, _KEY_FLAG = 1 << 62, 1 << 61
_PTS_MASK = (1 << 61) - 1
_H264, _OPUS = 0x68323634, 0x6F707573
_AUDIO_DISABLED, _AUDIO_ERROR = 0, 1
# The size of the longest side: enough for OCR, and what any device's encoder takes.
MAX_SIZE = 1920
VIDEO_BIT_RATE = 8_000_000
# These are the Android SDK versions for the sound.
# SDK 30 (Android 11) records the whole output, which then plays on the computer only.
# SDK 33 (Android 13) records the apps' playback, which can also go on playing on the device.
SDK_OUTPUT_AUDIO, SDK_PLAYBACK_AUDIO = 30, 33


@dataclass(frozen=True)
class Packet:
    kind: str  # It is "session" (the video's new size in `size`), "config" or "media".
    pts: int = 0
    key: bool = False
    payload: bytes = b""
    size: tuple[int, int] = (0, 0)


def read_exact(sock: socket.socket, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("The device closed the stream.")
        data += chunk
    return bytes(data)


def packets(read: Callable[[int], bytes]) -> Iterator[Packet]:
    """The packets of a socket, after its codec id. `read(n)`: exactly n bytes."""
    while True:
        header = read(_HEADER)
        if header[0] & _SESSION_FLAG:
            width, height = struct.unpack(">II", header[4:])
            yield Packet("session", size=(width, height))
            continue
        flags_pts, size = struct.unpack(">QI", header)
        yield Packet(
            "config" if flags_pts & _CONFIG_FLAG else "media",
            flags_pts & _PTS_MASK,
            bool(flags_pts & _KEY_FLAG),
            read(size),
        )


def audio_options(sdk: int, sound: str) -> tuple[list[str], bool]:
    """The server's sound options for this Android version, and whether the sound must play on the computer (the
    device then doesn't play it)."""
    if sdk >= SDK_PLAYBACK_AUDIO:
        on_device = sound == SOUND_DEVICE
        return [
            "audio=true",
            "audio_codec=opus",
            "audio_source=playback",
            f"audio_dup={str(on_device).lower()}",
        ], not on_device
    if sdk >= SDK_OUTPUT_AUDIO:
        return ["audio=true", "audio_codec=opus", "audio_source=output"], True
    return ["audio=false"], False


class Screen:
    """The decoded screen: its latest image (a PyAV VideoFrame, as mirroring/server.py reads it) and how many came."""

    def __init__(self):
        self.frame: av.VideoFrame | None = None
        self.frames = 0
        self._decoder = av.CodecContext.create("h264", "r")
        self._decoder.flags |= av.codec.context.Flags.low_delay
        self._config = b""

    def feed(self, packet: Packet) -> bool:
        """Whether it made a new image. The config packet (the parameter sets) goes with the next frame."""
        if packet.kind == "config":
            self._config = packet.payload
            return False
        if packet.kind != "media":
            return False
        data, self._config = self._config + packet.payload, b""
        new = False
        for frame in self._decoder.decode(av.Packet(data)):
            self.frame, self.frames, new = frame, self.frames + 1, True
        return new


class Sound:
    """The decoded sound: Opus to float32 samples of shape (2, n), at AUDIO_RATE."""

    def __init__(self):
        self._decoder = av.CodecContext.create("opus", "r")

    def feed(self, packet: Packet) -> np.ndarray | None:
        if packet.kind == "config":
            self._decoder.extradata = packet.payload  # This packet is the OpusHead.
            return None
        if packet.kind != "media":
            return None
        chunks = [frame.to_ndarray().astype(np.float32) for frame in self._decoder.decode(av.Packet(packet.payload))]
        if not chunks:
            return None
        samples = np.concatenate(chunks, axis=1)
        return np.vstack([samples, samples]) if samples.shape[0] == 1 else samples[:2]


class Session:
    """The device's screen and sound, from start() until close(). `on_frame()`: a new image; `on_audio(samples)`:
    sound, float32 (2, n); `log(message)`: what happens, for the service's log. `play_here` tells, once started,
    whether the device's sound must be played on the computer."""

    def __init__(
        self,
        adb: Adb,
        serial: str,
        sound: str = SOUND_DEVICE,
        on_frame: Callable[[], None] = lambda: None,
        on_audio: Callable[[np.ndarray], None] = lambda _samples: None,
        log: Callable[[str], None] = print,
    ):
        self.adb, self.serial, self.sound = adb, serial, sound
        self.on_frame, self.on_audio, self.log = on_frame, on_audio, log
        self.screen = Screen()
        self.device_name = ""
        self.play_here = False
        self.error: str | None = None  # This says why the session ended, when it ended by itself.
        self._process = None
        self._sockets: list[socket.socket] = []
        self._port = 0
        self._closing = threading.Event()
        self._ended = threading.Event()

    @property
    def alive(self) -> bool:
        return not self._ended.is_set()

    def start(self) -> None:
        try:
            self._start()
        except BaseException:
            self.close()
            raise

    def _start(self) -> None:
        sdk = int(self.adb.getprop(self.serial, "ro.build.version.sdk") or 0)
        audio, self.play_here = audio_options(sdk, self.sound)
        if sdk < SDK_OUTPUT_AUDIO:
            self.log(f"Android SDK {sdk}: the sound can't be recorded before Android 11")
        self.adb.push(self.serial, tools.server_path(), REMOTE_PATH)
        scid = f"{random.randrange(1 << 31):08x}"
        self._port = self.adb.forward(self.serial, 0, f"localabstract:scrcpy_{scid}")
        self._process = self.adb.start(
            "shell",
            f"CLASSPATH={REMOTE_PATH}",
            "app_process",
            "/",
            "com.genymobile.scrcpy.Server",
            tools.SCRCPY_VERSION,
            f"scid={scid}",
            "log_level=info",
            "tunnel_forward=true",
            "control=false",
            "cleanup=true",
            "video_codec=h264",
            f"max_size={MAX_SIZE}",
            f"video_bit_rate={VIDEO_BIT_RATE}",
            *audio,
            serial=self.serial,
        )
        self._log_thread = threading.Thread(target=self._read_log, daemon=True, name="scrcpy-log")
        self._log_thread.start()
        video = self._connect_first()
        self._sockets = sockets = [video]  # From now on close() closes them, whatever fails next.
        if "audio=true" in audio:
            sockets.append(socket.create_connection(("127.0.0.1", self._port), timeout=_CONNECT_TIMEOUT_S))
        self.device_name = read_exact(video, _DEVICE_NAME).rstrip(b"\0").decode(errors="replace")
        for sock in sockets:
            sock.settimeout(None)
        threading.Thread(target=self._receive, args=(video, self._video), daemon=True, name="scrcpy-video").start()
        if len(sockets) > 1:
            threading.Thread(
                target=self._receive, args=(sockets[1], self._audio), daemon=True, name="scrcpy-audio"
            ).start()

    def _connect_first(self) -> socket.socket:
        """The video socket, once the server listens: the forward accepts before, and closes without the dummy byte."""
        deadline = time.monotonic() + _CONNECT_TIMEOUT_S
        while True:
            if self._process.poll() is not None:
                self._log_thread.join(timeout=2)  # Its last lines say why.
                raise CaptureError(self.error or "scrcpy's server stopped on the device: see the log.")
            sock = None
            try:
                sock = socket.create_connection(("127.0.0.1", self._port), timeout=_CONNECT_TIMEOUT_S)
                if sock.recv(1) == b"\0":
                    return sock
            except OSError:
                pass
            if sock is not None:
                sock.close()
            if time.monotonic() > deadline:
                raise CaptureError("scrcpy's server didn't start on the device in time.")
            time.sleep(0.2)

    def _read_log(self) -> None:
        for line in self._process.stdout:
            line = line.strip()
            if line:
                self.log(f"[device] {line}")
                if "ERROR" in line and self.error is None:
                    self.error = line.split("ERROR:", 1)[-1].strip()

    def _receive(self, sock: socket.socket, handle: Callable[[int, Iterator[Packet]], None]) -> None:
        """Reads a socket until it closes. The video's end is the session's (the sound may be disabled)."""
        try:
            codec = struct.unpack(">I", read_exact(sock, 4))[0]
            handle(codec, packets(lambda size: read_exact(sock, size)))
        except (OSError, ConnectionError, av.FFmpegError) as exc:
            if not self._closing.is_set():
                self.error = self.error or f"The connection to the device was lost ({exc})."
                self.log(self.error)
        finally:
            if handle == self._video:
                self._ended.set()

    def _video(self, codec: int, stream: Iterator[Packet]) -> None:
        if codec != _H264:
            raise ConnectionError(f"unexpected video codec {codec:#x}")
        for packet in stream:
            if packet.kind == "session":
                self.log(f"Screen: {packet.size[0]}x{packet.size[1]}")
            elif self.screen.feed(packet):
                self.on_frame()

    def _audio(self, codec: int, stream: Iterator[Packet]) -> None:
        if codec in (_AUDIO_DISABLED, _AUDIO_ERROR):
            self.log("The device doesn't send its sound (Android 11+ is needed, and some apps don't allow it)")
            return
        if codec != _OPUS:
            raise ConnectionError(f"unexpected audio codec {codec:#x}")
        sound = Sound()
        for packet in stream:
            samples = sound.feed(packet)
            if samples is not None:
                self.on_audio(samples)

    def close(self) -> None:
        self._closing.set()
        for sock in self._sockets:
            try:
                sock.close()
            except OSError:
                pass
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=3)
            except Exception:
                self._process.kill()
        if self._port:
            self.adb.remove_forward(self.serial, self._port)
        self._ended.set()
