"""The AirPlay screen mirroring receiver: the RTSP server phones talk to (as UxPlay's lib/raop_handlers.h answers them),
and the streams of the current mirroring. One phone at a time: another one can only take over once the one mirroring
went quiet (see may_take_over()), so that nobody else on the Wi-Fi interrupts a capture.

The exchange: GET /info (what the receiver can do), pair-setup and pair-verify (a secret shared with the phone),
fp-setup twice (FairPlay), SETUP with the encrypted key `ekey` (the receiver asks the phone for its time from then on),
SETUP of the screen stream (type 110, over TCP) and later of the sound (type 96, over UDP), then TEARDOWN."""

import asyncio
import plistlib
import struct
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from miningcat.infrastructure.capture.airplay import fairplay
from miningcat.infrastructure.capture.airplay.advertise import MODEL, SOURCE_VERSION, features
from miningcat.infrastructure.capture.airplay.pairing import Identity, PairVerify
from miningcat.infrastructure.capture.airplay.streams import HEADER_SIZE, Audio, StreamError, Video, session_key

# The screen size offered to phones: they scale theirs to fit in it (a phone in landscape: about 1920x880).
DISPLAY = (1920, 1080)
_TIMING_INTERVAL_S = 3.0
_PLIST = "application/x-apple-binary-plist"
_BINARY = "application/octet-stream"
# AirPlay volumes: dB from -30 (quietest) to 0, and -144 for muted.
_MUTED_DB = -144.0
# A mirroring silent for this long is gone without saying so (out of the Wi-Fi), so another phone can take over.
# Silent means no request and no screen packet, since a live phone sends /feedback every few seconds and screen heartbeats.
IDLE_S = 10.0
_REASONS = {200: "OK", 400: "Bad Request", 403: "Forbidden"}


@dataclass(frozen=True)
class StreamPorts:
    """The ports of a mirroring's streams: fixed, so that a firewall can let them through (see the docs); 0 for any
    free port (or when the fixed one is taken)."""

    screen: int = 0  # This is a TCP port.
    timing: int = 0  # This is a UDP port.
    audio: int = 0  # This is a UDP port.
    control: int = 0  # This is a UDP port.

    @classmethod
    def after(cls, port: int) -> StreamPorts:
        """The four ports following the receiver's."""
        return cls(port + 1, port + 2, port + 3, port + 4)


def info(identity: Identity, name: str) -> dict:
    return {
        "deviceID": identity.device_id,
        "macAddress": identity.device_id,
        "pi": identity.pi,
        "pk": identity.public_key,
        "name": name,
        "model": MODEL,
        "sourceVersion": SOURCE_VERSION,
        "features": features(),
        "statusFlags": 4,
        "vv": 2,
        "keepAliveLowPower": True,
        "keepAliveSendStatsAsBody": True,
        "audioFormats": [
            {"type": latency_type, "audioInputFormats": 67108860, "audioOutputFormats": 67108860}
            for latency_type in (100, 101)
        ],
        "audioLatencies": [
            {"type": latency_type, "audioType": "default", "inputLatencyMicros": False} for latency_type in (100, 101)
        ],
        "displays": [
            {
                "uuid": "e0ff8a27-6738-3d56-8a16-cc53aacee925",
                "width": DISPLAY[0],
                "height": DISPLAY[1],
                "widthPixels": DISPLAY[0],
                "heightPixels": DISPLAY[1],
                "widthPhysical": 0,
                "heightPhysical": 0,
                "refreshRate": 60.0,
                "maxFPS": 60,
                "features": 14,
                "overscanned": False,
                "rotation": False,
            }
        ],
    }


def volume_gain(db: float) -> float:
    return 0.0 if db <= _MUTED_DB else float(10 ** (max(-30.0, min(0.0, db)) / 20))


class Mirroring:
    """The streams of one phone's mirroring, and the transports they use."""

    def __init__(
        self,
        device: str,
        peer: str,
        key: bytes,
        iv: bytes,
        timing_port: int,
        device_id: str = "",
        clock: Callable[[], float] = time.monotonic,
    ):
        self.device, self.peer = device, peer
        self.device_id = device_id or peer  # The phone's own id is used when it gives one, else its address.
        self._clock = clock
        self.seen_at = clock()
        self.key, self.iv = key, iv
        self.timing_port = timing_port
        self.video: Video | None = None
        self.audio: Audio | None = None
        self._closers: list[Callable[[], None]] = []
        self._tasks: list[asyncio.Task] = []

    def heard(self) -> None:
        """The phone sent something: it's still mirroring."""
        self.seen_at = self._clock()

    @property
    def idle(self) -> bool:
        return self._clock() - self.seen_at > IDLE_S

    def on_close(self, closer: Callable[[], None]) -> None:
        self._closers.append(closer)

    def task(self, coroutine) -> None:
        self._tasks.append(asyncio.create_task(coroutine))

    def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        for closer in self._closers:
            try:
                closer()
            except Exception:
                pass
        self._tasks, self._closers = [], []


class _Datagrams(asyncio.DatagramProtocol):
    def __init__(self, on_packet: Callable[[bytes], None] = lambda _packet: None):
        self.on_packet = on_packet

    def datagram_received(self, data, addr):
        self.on_packet(data)


def may_take_over(current: Mirroring | None, device_id: str) -> bool:
    """Whether a phone can start mirroring: when nothing mirrors, when it's the one mirroring (reconnecting), or when
    the one mirroring went quiet."""
    return current is None or current.device_id == device_id or current.idle


async def _bind(create, port: int):
    """`create(port)` on the fixed port, else on any free one (the fixed one is taken, or not closed yet)."""
    if port:
        try:
            return await create(port)
        except OSError:
            pass
    return await create(0)


def _ntp_now() -> bytes:
    now = time.time() + 2208988800  # NTP counts seconds from 1900.
    return struct.pack(">II", int(now), int((now % 1) * 2**32))


class Receiver:
    """Runs on an asyncio loop. `on_audio(samples)`: the decoded sound, float32 of shape (2, n) at 44.1 kHz;
    `on_volume(gain)`: the phone's volume changed; `log(message)`: what happens, for the service's log."""

    def __init__(
        self,
        identity: Identity,
        name: str = "MiningCat",
        on_audio: Callable[[np.ndarray], None] = lambda _samples: None,
        on_volume: Callable[[float], None] = lambda _gain: None,
        log: Callable[[str], None] = print,
        ports: StreamPorts = StreamPorts(),
    ):
        self.identity, self.name = identity, name
        self.ports = ports
        self.on_audio, self.on_volume, self.log = on_audio, on_volume, log
        self.mirroring: Mirroring | None = None
        self._server: asyncio.Server | None = None
        self.port = 0
        self._new_frame = asyncio.Event()

    async def wait_frame(self, timeout: float) -> None:
        """Until the next screen image, `timeout` s at most."""
        try:
            await asyncio.wait_for(self._new_frame.wait(), timeout)
        except TimeoutError:
            pass

    @property
    def device(self) -> str | None:
        """The name of the phone mirroring now."""
        return self.mirroring.device if self.mirroring else None

    @property
    def video(self) -> Video | None:
        return self.mirroring.video if self.mirroring else None

    @property
    def idle(self) -> bool:
        """The phone mirroring went quiet (see IDLE_S)."""
        return self.mirroring is not None and self.mirroring.idle

    async def start(self, port: int = 0) -> int:
        self._server = await asyncio.start_server(self._connection, "0.0.0.0", port)
        self.port = self._server.sockets[0].getsockname()[1]
        return self.port

    async def close(self) -> None:
        self._stop_mirroring()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    def _stop_mirroring(self) -> None:
        if self.mirroring is not None:
            self.log(f"Mirroring of {self.mirroring.device} stopped")
            self.mirroring.close()
            self.mirroring = None

    async def _connection(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")[0]
        state = {"verify": PairVerify(self.identity), "key_message": None, "mirroring": None}
        try:
            while True:
                head = await reader.readuntil(b"\r\n\r\n")
                lines = head.decode("utf-8", "replace").split("\r\n")
                method, path, protocol = lines[0].split(" ", 2)
                headers = {
                    key.strip().lower(): value.strip()
                    for key, _, value in (line.partition(":") for line in lines[1:] if line)
                }
                body = await reader.readexactly(int(headers.get("content-length", 0)))
                if state["mirroring"] is not None:
                    state["mirroring"].heard()
                try:
                    status, payload, content_type = await self._answer(state, peer, method, path, body)
                except (
                    Exception
                ) as exc:  # The phone gives up on a request MiningCat can't answer, but the receiver goes on.
                    self.log(f"{method} {path}: {exc}")
                    status, payload, content_type = 500, b"", None
                out = {"CSeq": headers["cseq"]} if "cseq" in headers else {}
                if content_type:
                    out["Content-Type"] = content_type
                out["Content-Length"] = str(len(payload))
                out["Server"] = f"AirTunes/{SOURCE_VERSION}"
                reason = _REASONS.get(status, "Internal Server Error")
                writer.write(
                    f"{protocol} {status} {reason}\r\n".encode()
                    + "".join(f"{key}: {value}\r\n" for key, value in out.items()).encode()
                    + b"\r\n"
                    + payload
                )
                await writer.drain()
        except asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError, ValueError:
            pass
        finally:
            writer.close()
            if state["mirroring"] is not None and state["mirroring"] is self.mirroring:
                self._stop_mirroring()

    async def _answer(
        self, state: dict, peer: str, method: str, path: str, body: bytes
    ) -> tuple[int, bytes, str | None]:
        """(status, payload, content type) of a request."""
        if method == "GET" and path.startswith("/info"):
            return 200, plistlib.dumps(info(self.identity, self.name), fmt=plistlib.FMT_BINARY), _PLIST
        if path == "/pair-setup":
            return 200, self.identity.public_key, _BINARY
        if path == "/pair-verify":
            return 200, state["verify"].answer(body), _BINARY
        if path == "/fp-setup":
            if len(body) == 16:
                return 200, fairplay.setup_reply(body), _BINARY
            state["key_message"] = body
            return 200, fairplay.handshake_reply(body), _BINARY
        if method == "SETUP":
            return await self._setup(state, peer, plistlib.loads(body) if body else {})
        if method == "GET_PARAMETER":
            return 200, b"volume: 0.000000\r\n", "text/parameters"
        if method == "SET_PARAMETER" and body.startswith(b"volume:"):
            self.on_volume(volume_gain(float(body.split(b":", 1)[1])))
        if method == "TEARDOWN":
            streams = plistlib.loads(body).get("streams", []) if body.startswith(b"bplist") else []
            mirroring = state["mirroring"]
            if mirroring is not None and streams and all(stream.get("type") == 96 for stream in streams):
                mirroring.audio = None  # Only the sound stops, as phones do after a while with no sound played.
            elif mirroring is not None and mirroring is self.mirroring:
                self._stop_mirroring()
        return 200, b"", None

    async def _setup(self, state: dict, peer: str, request: dict) -> tuple[int, bytes, str | None]:
        loop = asyncio.get_running_loop()
        response: dict = {}
        if "ekey" in request:
            verify: PairVerify = state["verify"]
            if not verify.verified or state["key_message"] is None:
                return 400, b"", None
            device = request.get("name") or "Phone"
            device_id = str(request.get("deviceID") or peer)
            if not may_take_over(self.mirroring, device_id):
                self.log(f"{device} ({peer}) can't mirror: {self.mirroring.device} is mirroring")
                return 403, b"", None
            key = session_key(fairplay.decrypt(state["key_message"], request["ekey"]), verify.secret)
            self._stop_mirroring()
            mirroring = Mirroring(device, peer, key, request["eiv"], int(request.get("timingPort", 0)), device_id)
            self.mirroring = state["mirroring"] = mirroring
            transport, _ = await _bind(
                lambda port: loop.create_datagram_endpoint(_Datagrams, local_addr=("0.0.0.0", port)), self.ports.timing
            )
            mirroring.on_close(transport.close)
            if mirroring.timing_port:
                mirroring.task(self._ask_time(transport, (peer, mirroring.timing_port)))
            response.update(timingPort=transport.get_extra_info("sockname")[1], eventPort=0)
            self.log(
                f"Mirroring from {device} ({request.get('model')}, {request.get('osName')} {request.get('osVersion')})"
            )
        mirroring = state["mirroring"]
        streams = []
        for stream in request.get("streams", []):
            if mirroring is None:
                return 400, b"", None
            if stream.get("type") == 110:
                mirroring.video = Video(mirroring.key, int(stream["streamConnectionID"]))
                server = await _bind(
                    lambda port, mirroring_state=mirroring: asyncio.start_server(
                        lambda reader, writer: self._screen(mirroring_state, reader, writer), "0.0.0.0", port
                    ),
                    self.ports.screen,
                )
                mirroring.on_close(server.close)
                streams.append({"type": 110, "dataPort": server.sockets[0].getsockname()[1]})
            elif stream.get("type") == 96:
                if stream.get("ct") != 8:
                    self.log(f"Sound format {stream.get('ct')} isn't supported: no sound")
                    continue
                mirroring.audio = Audio(mirroring.key, mirroring.iv)
                data, _ = await _bind(
                    lambda port, mirroring_state=mirroring: loop.create_datagram_endpoint(
                        lambda: _Datagrams(lambda packet: self._sound(mirroring_state, packet)),
                        local_addr=("0.0.0.0", port),
                    ),
                    self.ports.audio,
                )
                control, _ = await _bind(
                    lambda port: loop.create_datagram_endpoint(_Datagrams, local_addr=("0.0.0.0", port)),
                    self.ports.control,
                )
                mirroring.on_close(data.close)
                mirroring.on_close(control.close)
                streams.append(
                    {
                        "type": 96,
                        "dataPort": data.get_extra_info("sockname")[1],
                        "controlPort": control.get_extra_info("sockname")[1],
                    }
                )
        if streams:
            response["streams"] = streams
        return 200, plistlib.dumps(response, fmt=plistlib.FMT_BINARY), _PLIST

    async def _ask_time(self, transport: asyncio.DatagramTransport, address: tuple[str, int]) -> None:
        """NTP timing requests, as the phone expects from a receiver (their answers aren't needed: frames and sound
        are timed when they arrive)."""
        while True:
            request = bytearray(32)
            request[0:4] = b"\x80\xd2\x00\x07"
            request[24:32] = _ntp_now()
            transport.sendto(bytes(request), address)
            await asyncio.sleep(_TIMING_INTERVAL_S)

    async def _screen(self, mirroring: Mirroring, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while mirroring is self.mirroring:
                header = await reader.readexactly(HEADER_SIZE)
                size = Video.payload_size(header)
                payload = await reader.readexactly(size) if size else b""
                mirroring.heard()
                if mirroring.video is not None:
                    mirroring.video.feed(header, payload)
                    # This wakes up the current waiters, while later ones wait for the next image.
                    self._new_frame.set()
                    self._new_frame = asyncio.Event()
        except StreamError as exc:
            self.log(f"Screen stream: {exc}")
        except asyncio.IncompleteReadError, ConnectionError:
            pass
        finally:
            writer.close()

    def _sound(self, mirroring: Mirroring, packet: bytes) -> None:
        audio = mirroring.audio
        if audio is None or mirroring is not self.mirroring:
            return
        mirroring.heard()
        samples = audio.decode(packet)
        if samples is not None:
            self.on_audio(samples)
