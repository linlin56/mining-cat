"""The Android mirroring (infrastructure/capture/android/): what can be checked without a device, adb's answers being
those of real devices, and the screen and sound real H.264 and Opus, encoded here, sent by a fake scrcpy server."""

import asyncio
import hashlib
import io
import socket
import struct
import subprocess
import threading
import zipfile
from fractions import Fraction

import numpy as np
import pytest

av = pytest.importorskip("av")

from aiohttp.test_utils import TestClient, TestServer

from miningcat.infrastructure.capture.android import SOUND_COMPUTER, SOUND_DEVICE, backend, scrcpy, service, tools
from miningcat.infrastructure.capture.android import adb as adb_module
from miningcat.infrastructure.capture.android.adb import Adb, AdbError, Device, Transport
from miningcat.infrastructure.capture.audio import AudioRing
from miningcat.infrastructure.capture.base import CaptureError, WindowInfo

# This is what `adb devices -l` and `adb mdns services` said with a tablet over USB and a phone over the Wi-Fi.
# The tablet was also reached over the Wi-Fi, by adb itself and by MiningCat.
DEVICES = """List of devices attached
a64776ce               device usb:1048576X product:muyu_eea model:24091RPADG device:muyu transport_id:4
192.168.1.175:35547    device product:muyu_eea model:24091RPADG device:muyu transport_id:6
adb-a64776ce-3jlCGz._adb-tls-connect._tcp device product:muyu_eea model:24091RPADG device:muyu transport_id:5
192.168.1.193:39639    device product:bluejay model:Pixel_6a device:bluejay transport_id:3
"""
SERVICES = """List of discovered mdns services
adb-a64776ce-3jlCGz\t_adb-tls-connect._tcp\t192.168.1.175:35547
adb-29231JEGR07271-GnNW0i\t_adb-tls-connect._tcp\t192.168.1.36:39639
"""


class FakeAdbProcess:
    """subprocess.run of adb: `answers(args)` gives (exit code, stdout, stderr), `args` without adb and `-s serial`."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, command, **_kwargs):
        args = command[1:]
        serial = None
        if args[:1] == ["-s"]:
            serial, args = args[1], args[2:]
        self.calls.append((serial, args))
        code, out, err = self.answers(serial, args)
        return subprocess.CompletedProcess(command, code, out, err)


@pytest.fixture
def adb_executable(tmp_path):
    path = tmp_path / "adb"
    path.write_text("")
    return path


def real_devices(serial, args):
    match args:
        case ["devices", "-l"]:
            return 0, DEVICES, ""
        case ["mdns", "services"]:
            return 0, SERVICES, ""
        case ["get-serialno"]:
            return 0, {"192.168.1.175:35547": "a64776ce", "192.168.1.193:39639": "29231JEGR07271"}[serial], ""
        case ["shell", "getprop", "ro.product.marketname"]:
            return 0, "Xiaomi Pad 7 Pro" if serial == "a64776ce" else "", ""
        case ["shell", "getprop", _]:
            return 0, "", ""
        case ["connect", address]:
            return 0, f"failed to connect to '{address}': Operation timed out", ""
    raise AssertionError(f"unexpected adb {args}")


# These tests cover adb.


def test_adbs_answers_are_read():
    transports = adb_module.parse_devices(DEVICES)
    assert transports[0] == Transport("a64776ce", "device", "24091RPADG", usb=True)
    assert transports[3] == Transport("192.168.1.193:39639", "device", "Pixel 6a", usb=False)
    assert adb_module.parse_services(SERVICES)[1].address == "192.168.1.36:39639"
    assert adb_module.mdns_serial("adb-a64776ce-3jlCGz._adb-tls-connect._tcp") == "a64776ce"
    assert adb_module.mdns_serial("192.168.1.175:35547") is None


def test_each_device_is_listed_once_over_usb_first_with_its_name(adb_executable, monkeypatch):
    fake = FakeAdbProcess(real_devices)
    monkeypatch.setattr(adb_module.subprocess, "run", fake)
    devices = Adb(adb_executable).devices()
    assert [(device.serial, device.model, device.transport.usb) for device in devices] == [
        ("a64776ce", "Xiaomi Pad 7 Pro", True),
        ("29231JEGR07271", "Pixel 6a", False),
    ]
    assert [device.label for device in devices] == ["Xiaomi Pad 7 Pro (USB)", "Pixel 6a (Wi-Fi)"]
    # The phone announced an old address that adb didn't reach, so MiningCat tries it, while the tablet is already connected.
    assert (None, ["connect", "192.168.1.36:39639"]) in fake.calls
    assert not any(args[:1] == ["connect"] and "175" in args[1] for _, args in fake.calls)


def test_a_device_waiting_for_the_user_says_what_to_do(adb_executable, monkeypatch):
    unauthorized = "List of devices attached\n29231JEGR07271 unauthorized usb:1048576X transport_id:1\n"
    monkeypatch.setattr(
        adb_module.subprocess,
        "run",
        FakeAdbProcess(lambda _serial, args: (0, unauthorized if args[0] == "devices" else "", "")),
    )
    with pytest.raises(AdbError, match="Allow USB debugging"):
        Adb(adb_executable).devices()


def test_pairing_checks_what_was_entered_and_says_when_it_fails(adb_executable, monkeypatch):
    answers = {
        "568947": "Successfully paired to 192.168.1.175:35201 [guid=adb-a64776ce-3jlCGz]",
        "000000": "Failed: Wrong password or connection was dropped.",
    }
    fake = FakeAdbProcess(lambda _serial, args: (0, answers[args[2]], ""))
    monkeypatch.setattr(adb_module.subprocess, "run", fake)
    adb = Adb(adb_executable)
    adb.pair(" 192.168.1.175:35201 ", "568 947")
    assert fake.calls[-1] == (None, ["pair", "192.168.1.175:35201", "568947"])
    with pytest.raises(AdbError, match="Wrong password"):
        adb.pair("192.168.1.175:35201", "000000")
    # On a port where nothing pairs, adb says why on stderr.
    monkeypatch.setattr(
        adb_module.subprocess,
        "run",
        FakeAdbProcess(
            lambda _serial, _args: (1, "", "Error: protocol fault (couldn't read status message): Undefined error: 0\n")
        ),
    )
    with pytest.raises(AdbError, match=r"The pairing failed \(protocol fault"):
        adb.pair("192.168.1.175:40000", "123456")
    for address, code in (("192.168.1.175", "568947"), ("192.168.1.175:35201", "1234")):
        with pytest.raises(AdbError, match="6-digit code"):
            adb.pair(address, code)


def test_adb_failing_says_why(adb_executable, tmp_path, monkeypatch):
    monkeypatch.setattr(
        adb_module.subprocess,
        "run",
        FakeAdbProcess(lambda _serial, _args: (1, "", "adb: error: device '1234' not found\n")),
    )
    with pytest.raises(AdbError, match=r"^device '1234' not found$"):
        Adb(adb_executable).getprop("1234", "ro.build.version.sdk")
    with pytest.raises(AdbError, match="isn't installed"):
        Adb(tmp_path / "none").transports()

    def slow(command, **_kwargs):
        raise subprocess.TimeoutExpired(command, 5)

    monkeypatch.setattr(adb_module.subprocess, "run", slow)
    with pytest.raises(AdbError, match="didn't answer"):
        Adb(adb_executable).transports()
    assert Adb(adb_executable).connect("192.168.1.36:39639") is False


def test_a_forward_gives_its_port(adb_executable, monkeypatch):
    fake = FakeAdbProcess(lambda _serial, args: (0, "27183\n" if args[1] == "tcp:0" else "", ""))
    monkeypatch.setattr(adb_module.subprocess, "run", fake)
    adb = Adb(adb_executable)
    assert adb.forward("a64776ce", 0, "localabstract:scrcpy_1") == 27183
    adb.remove_forward("a64776ce", 27183)
    assert fake.calls[-1] == ("a64776ce", ["forward", "--remove", "tcp:27183"])


# These tests cover scrcpy's protocol.


def header(pts: int, size: int, config=False, key=False) -> bytes:
    return struct.pack(">QI", pts | (scrcpy._CONFIG_FLAG if config else 0) | (scrcpy._KEY_FLAG if key else 0), size)


def video_packets(count=3, size=(64, 48)) -> list[bytes]:
    encoder = av.CodecContext.create("libx264", "w")
    encoder.width, encoder.height, encoder.pix_fmt = *size, "yuv420p"
    encoder.time_base = Fraction(1, 30)
    encoder.options = {"tune": "zerolatency"}
    data = []
    for index in range(count):
        frame = av.VideoFrame.from_ndarray(np.full((size[1], size[0], 3), 40 * index, np.uint8), format="rgb24")
        frame.pts = index
        data += [bytes(packet) for packet in encoder.encode(frame.reformat(format="yuv420p"))]
    data += [bytes(packet) for packet in encoder.encode(None)]
    return data


def audio_packets(seconds=0.2) -> tuple[bytes, list[bytes]]:
    """The OpusHead and the packets of a 440 Hz tone, stereo at 48 kHz."""
    encoder = av.CodecContext.create("libopus", "w")
    encoder.sample_rate, encoder.layout, encoder.format = scrcpy.AUDIO_RATE, "stereo", "s16"
    encoder.open()
    times = np.arange(round(seconds * scrcpy.AUDIO_RATE)) / scrcpy.AUDIO_RATE
    tone = (np.sin(2 * np.pi * 440 * times) * 16000).astype(np.int16)
    packets = []
    for at in range(0, len(tone) - 959, 960):
        chunk = np.repeat(tone[at : at + 960][None, :], 2, axis=0).T.reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(chunk, format="s16", layout="stereo")
        frame.sample_rate, frame.pts = scrcpy.AUDIO_RATE, at
        packets += [bytes(packet) for packet in encoder.encode(frame)]
    packets += [bytes(packet) for packet in encoder.encode(None)]
    return bytes(encoder.extradata), packets


def test_packets_are_read_with_their_flags():
    stream = (
        struct.pack(">III", 0x80000000, 1080, 2400)
        + header(0, 3, config=True)
        + b"cfg"
        + header(1234, 2, key=True)
        + b"k1"
    )
    at = [0]

    def read(size):
        at[0] += size
        return stream[at[0] - size : at[0]]

    session, config, media = (next(it := scrcpy.packets(read)), next(it), next(it))
    assert session == scrcpy.Packet("session", size=(1080, 2400))
    assert (config.kind, config.payload) == ("config", b"cfg")
    assert (media.kind, media.pts, media.key, media.payload) == ("media", 1234, True, b"k1")


def test_the_sound_follows_the_android_version_and_the_choice():
    assert scrcpy.audio_options(36, SOUND_DEVICE) == (
        ["audio=true", "audio_codec=opus", "audio_source=playback", "audio_dup=true"],
        False,
    )
    assert scrcpy.audio_options(33, SOUND_COMPUTER) == (
        ["audio=true", "audio_codec=opus", "audio_source=playback", "audio_dup=false"],
        True,
    )
    # Android 11 and 12 record the whole output, which then only plays on the computer.
    assert scrcpy.audio_options(31, SOUND_DEVICE) == (["audio=true", "audio_codec=opus", "audio_source=output"], True)
    assert scrcpy.audio_options(29, SOUND_DEVICE) == (["audio=false"], False)


def test_the_screen_and_the_sound_are_decoded():
    screen = scrcpy.Screen()
    first, *others = video_packets()
    assert not screen.feed(scrcpy.Packet("config", payload=first[:0]))
    # Every packet is fed, not only until the first frame.
    fed = [screen.feed(scrcpy.Packet("media", payload=packet)) for packet in [first, *others]]
    assert any(fed)
    assert (screen.frame.width, screen.frame.height) == (64, 48) and screen.frames >= 1

    head, packets = audio_packets()
    sound = scrcpy.Sound()
    assert sound.feed(scrcpy.Packet("config", payload=head)) is None
    samples = np.concatenate(
        [decoded for packet in packets if (decoded := sound.feed(scrcpy.Packet("media", payload=packet))) is not None],
        axis=1,
    )
    assert samples.shape[0] == 2 and samples.shape[1] > 0.1 * scrcpy.AUDIO_RATE
    assert 0.3 < np.abs(samples).max() < 0.7  # The tone's amplitude is 16000 / 32768.


class FakeServerProcess:
    """`adb shell … app_process …`: the scrcpy server's log."""

    def __init__(self, lines=("[server] INFO: Device: [Xiaomi] Xiaomi 24091RPADG (Android 16)\n",)):
        self.stdout = iter(lines)
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.returncode = -9


class FakeDevice:
    """scrcpy's server on a device, listening where the adb forward leads: the screen on the first connection, the
    sound on the second."""

    def __init__(self, sdk=34, video_codec=scrcpy._H264, audio_codec=scrcpy._OPUS, refuse_audio=False):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.sdk, self.video_codec, self.audio_codec = sdk, video_codec, audio_codec
        self.refuse_audio = refuse_audio  # It stops listening once the screen's connection came.
        self.connections: list[socket.socket] = []
        self.started_with: list[str] = []
        self.done = threading.Event()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        try:
            self._stream()
        except OSError:  # The device was unplugged.
            pass

    def _stream(self):
        video, _ = self.listener.accept()
        self.connections.append(video)
        if self.refuse_audio:
            self.listener.close()
        video.sendall(b"\0")
        audio = None
        if "audio=true" in self.started_with:
            audio, _ = self.listener.accept()
            self.connections.append(audio)
        video.sendall(
            b"24091RPADG".ljust(64, b"\0")
            + struct.pack(">I", self.video_codec)
            + struct.pack(">III", 0x80000000, 64, 48)
        )
        for index, packet in enumerate(video_packets()):
            video.sendall(header(index, len(packet), key=index == 0) + packet)
        if audio is not None:
            audio.sendall(struct.pack(">I", self.audio_codec))
            if self.audio_codec == scrcpy._OPUS:
                head, packets = audio_packets()
                audio.sendall(header(0, len(head), config=True) + head)
                for index, packet in enumerate(packets):
                    audio.sendall(header(index, len(packet)) + packet)
        self.done.set()

    def unplug(self):
        for connection in self.connections:
            connection.close()
        self.listener.close()


class FakeAdb(Adb):
    """adb in front of a FakeDevice."""

    def __init__(self, device: FakeDevice, devices: list[Device] = ()):
        super().__init__()
        self.device, self._devices = device, list(devices)
        self.pushed, self.removed = [], []

    def getprop(self, serial, name):
        return str(self.device.sdk)

    def push(self, serial, local, remote):
        self.pushed.append(remote)

    def forward(self, serial, local_port, remote):
        return self.device.port

    def remove_forward(self, serial, local_port):
        self.removed.append(local_port)

    def start(self, *args, serial=None):
        self.device.started_with = list(args)
        return FakeServerProcess()

    def find(self, serial):
        return next((device for device in self._devices if device.serial == serial), None)

    def devices(self, connect=True):
        return self._devices


def wait_until(condition, timeout=5.0):
    event = threading.Event()
    for _ in range(int(timeout / 0.02)):
        if condition():
            return True
        event.wait(0.02)
    return False


def test_a_session_receives_the_screen_and_the_sound_until_the_device_leaves():
    device = FakeDevice()
    sound = []
    session = scrcpy.Session(FakeAdb(device), "a64776ce", SOUND_DEVICE, on_audio=sound.append, log=lambda _m: None)
    session.start()
    try:
        assert session.device_name == "24091RPADG" and not session.play_here
        assert "audio_dup=true" in device.started_with and f"max_size={scrcpy.MAX_SIZE}" in device.started_with
        assert wait_until(lambda: session.screen.frames >= 1 and sound and device.done.is_set())
        assert session.alive
        device.unplug()
        assert wait_until(lambda: not session.alive)
        assert "lost" in session.error
    finally:
        session.close()
    assert session.adb.removed == [device.port]


def test_a_device_not_sending_its_sound_still_mirrors_its_screen():
    device = FakeDevice(audio_codec=scrcpy._AUDIO_DISABLED)
    log = []
    session = scrcpy.Session(FakeAdb(device), "a64776ce", SOUND_DEVICE, log=log.append)
    session.start()
    try:
        assert wait_until(lambda: session.screen.frames >= 1 and device.done.is_set())
        assert session.alive and any("doesn't send its sound" in message for message in log)
    finally:
        session.close()
        device.unplug()


def test_an_old_android_mirrors_without_sound():
    device = FakeDevice(sdk=29)
    session = scrcpy.Session(FakeAdb(device), "a64776ce", SOUND_DEVICE, log=lambda _m: None)
    session.start()
    try:
        assert "audio=false" in device.started_with and len(device.connections) == 1
        assert wait_until(lambda: session.screen.frames >= 1)
    finally:
        session.close()
        device.unplug()


def test_a_server_that_doesnt_start_is_reported(monkeypatch):
    device = FakeDevice()
    device.listener.close()  # Nothing listens, so the forward's connection closes without the dummy byte.
    adb = FakeAdb(device)
    process = FakeServerProcess(lines=("[server] ERROR: Could not open audio\n",))
    process.returncode = 1
    monkeypatch.setattr(adb, "start", lambda *args, serial=None: process)
    session = scrcpy.Session(adb, "a64776ce", log=lambda _m: None)
    with pytest.raises(CaptureError, match=r"^Could not open audio$"):  # This is the server's own message.
        session.start()
    assert adb.removed == [device.port]  # The forward is cleaned up.
    process.stdout = iter(())
    with pytest.raises(CaptureError, match="stopped on the device"):
        scrcpy.Session(adb, "a64776ce", log=lambda _m: None).start()


# These tests cover the service.


class FakeSession:
    """A Session whose device the test unplugs."""

    started: list = []

    def __init__(self, adb, serial, sound, on_frame, on_audio, log):
        self.serial, self.sound, self.on_frame, self.on_audio = serial, sound, on_frame, on_audio
        self.device_name, self.alive, self.play_here = "24091RPADG", True, sound == SOUND_COMPUTER
        self.screen = type("Screen", (), {"frame": None, "frames": 0})()
        FakeSession.started.append(self)

    def start(self):
        pass

    def close(self):
        self.alive = False


class Recorded:
    def __init__(self):
        self.played = []

    def play(self, samples):
        self.played.append(samples)


def tablet(serial="a64776ce", usb=True) -> Device:
    return Device(serial, "Xiaomi Pad 7 Pro", Transport(serial if usb else "192.168.1.175:35547", "device", "", usb))


def test_the_service_mirrors_the_device_asked_for_and_connects_again():
    FakeSession.started = []
    ring, player = AudioRing(scrcpy.AUDIO_RATE), Recorded()
    mirror = service.Mirror(FakeAdb(FakeDevice(), [tablet()]), ring, player, session_class=FakeSession)

    async def scenario():
        mirror.bind(asyncio.get_running_loop())
        async with TestClient(TestServer(service.api(mirror, ring))) as client:
            first = await (await client.post("/session", json={"serial": "a64776ce", "sound": "device"})).json()
            again = await client.post("/session", json={"serial": "a64776ce", "sound": "device"})
            unknown = await client.post("/session", json={"serial": "nope", "sound": "device"})
            bad = await client.post("/session", json={"serial": "a64776ce", "sound": "speakers"})
            status = await (await client.get("/status")).json()
            return first, again.status, (unknown.status, (await unknown.json())["error"]), bad.status, status

    first, again, unknown, bad, status = asyncio.run(scenario())
    assert first == {"device": "Xiaomi Pad 7 Pro"} and again == 200
    assert unknown[0] == 400 and "isn't connected" in unknown[1] and bad == 400
    # The unknown device's request closed the tablet's session, as asking for another device does.
    assert status == {"device": None, "frames": 0, "idle": False, "width": 0, "height": 0}
    assert [started.serial for started in FakeSession.started] == ["a64776ce"]

    mirror.start("a64776ce", SOUND_COMPUTER)
    session = mirror.session
    session.on_audio(np.ones((2, 480), np.float32))
    assert len(player.played) == 1 and ring.read(ring.now() - 1, ring.now())[1].max() == pytest.approx(1.0)
    session.alive = False  # The device was unplugged.
    assert mirror.device is None and mirror.video is None
    mirror.keep()
    assert mirror.session is not session and mirror.session.alive
    mirror.close()
    assert mirror.session is None
    mirror.keep()  # Nothing is asked for any more.
    assert mirror.session is None


# These tests cover the capture source.


class FakeService:
    def __init__(self, frames_after=0):
        self.posted, self.asked = [], 0
        self.frames_after = frames_after

    def ensure(self):
        return {}

    def post(self, path, body, timeout=30):
        self.posted.append((path, body))
        return {"device": "Xiaomi Pad 7 Pro"}

    def status(self, path="status"):
        """The service follows the device asked for last."""
        return self.posted[-1][1] if path == "session" and self.posted else {}

    def frame(self, refusal, stopped):
        self.asked += 1
        if self.asked <= self.frames_after:
            raise CaptureError(refusal(404))
        return "image"


def test_devices_are_windows_and_the_selected_one_is_mirrored(monkeypatch):
    fake_service = FakeService(frames_after=2)
    monkeypatch.setattr(backend, "SERVICE", fake_service)
    capture = backend.AndroidCapture(FakeAdb(FakeDevice(), [tablet(), tablet("29231JEGR07271", usb=False)]))
    windows = capture.list_windows()
    assert [window.label for window in windows] == ["Xiaomi Pad 7 Pro - USB", "Xiaomi Pad 7 Pro - Wi-Fi"]
    assert windows[0].id == backend.window_id("a64776ce") == capture.list_windows()[0].id
    capture.select_window(windows[1])
    capture.select_sound(SOUND_COMPUTER)
    assert capture.state == {"serial": "29231JEGR07271", "model": "Xiaomi Pad 7 Pro", "sound": "computer"}
    assert capture.window_label == "Xiaomi Pad 7 Pro"
    assert capture.grab_frame() == "image"  # This works once the session's first image came.
    assert fake_service.posted == [("session", {"serial": "29231JEGR07271", "sound": "computer"})]
    capture.video_stream(60)
    capture.audio_recorder()
    assert len(fake_service.posted) == 1  # It is the same session.
    with pytest.raises(CaptureError, match="refresh the list"):
        capture.select_window(WindowInfo(1, "gone"))
    with pytest.raises(CaptureError, match="Unknown sound"):
        capture.select_sound("speakers")

    restored = backend.AndroidCapture(FakeAdb(FakeDevice()))
    restored.restore({"serial": "a64776ce", "model": "Xiaomi Pad 7 Pro", "sound": "nowhere"})
    assert fake_service.posted[-1] == ("session", {"serial": "a64776ce", "sound": "device"})
    with pytest.raises(CaptureError, match="Select the device again"):
        backend.AndroidCapture(FakeAdb(FakeDevice())).restore({})


def test_the_first_image_is_waited_for_a_while(monkeypatch):
    monkeypatch.setattr(backend, "SERVICE", FakeService(frames_after=10**6))
    monkeypatch.setattr(backend, "FIRST_FRAME_S", 0.5)
    capture = backend.AndroidCapture(FakeAdb(FakeDevice()))
    capture.restore({"serial": "a64776ce"})
    with pytest.raises(CaptureError, match="isn't connected"):
        capture.grab_frame()


def test_without_the_component_the_source_says_to_install_it(monkeypatch):
    from miningcat.infrastructure.system import components

    monkeypatch.setattr(components, "installed", lambda _id: False)
    with pytest.raises(CaptureError, match="Settings › Components"):
        backend.AndroidCapture().list_windows()


# These tests cover the downloaded tools.


def platform_tools_zip() -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as zipped:
        zipped.writestr("platform-tools/adb", "#!/bin/sh\n")
        zipped.writestr("platform-tools/fastboot", "not kept")
        zipped.writestr("platform-tools/lib64/libc++.so", "lib")
    return data.getvalue()


def test_the_tools_are_downloaded_checked_and_removed(monkeypatch):
    archive, server = platform_tools_zip(), b"scrcpy-server"
    files = {"https://adb.zip": archive, "https://server": server}
    monkeypatch.setattr(tools.http, "download", lambda url, **_kwargs: files[url])
    monkeypatch.setattr(tools, "SERVER", tools.Download("https://server", hashlib.sha256(server).hexdigest()))
    monkeypatch.setattr(
        tools, "PLATFORM_TOOLS", {"linux": tools.Download("https://adb.zip", hashlib.sha256(archive).hexdigest())}
    )
    monkeypatch.setattr(tools.sys, "platform", "linux")
    monkeypatch.setattr(tools.machine, "machine", lambda: "x86_64")
    assert not tools.installed()
    tools.install(log=lambda _m: None)
    assert tools.installed()
    folder = tools.folder() / "platform-tools"
    assert sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()) == [
        "MININGCAT_VERSION",
        "adb",
        "lib64/libc++.so",
    ]
    assert tools.server_path().read_bytes() == server
    tools.remove()
    assert not tools.folder().exists()

    files["https://server"] = b"something else"
    with pytest.raises(tools.ToolsError, match="isn't the expected file"):
        tools.install(log=lambda _m: None)
    assert not tools.server_path().exists()
    with pytest.raises(tools.ToolsError, match="isn't available"):
        tools.remove() or tools.install(log=lambda _m: None, platform="sunos")


# These tests cover what goes wrong.


class BrokenSession(FakeSession):
    """A session whose start fails as a lost connection does (not a CaptureError)."""

    failures = 0

    def start(self):
        BrokenSession.failures += 1
        raise ConnectionError("The device closed the stream.")


def test_the_service_survives_any_failure_and_retries_less_and_less(monkeypatch):
    logged = []
    monkeypatch.setattr(service, "log", logged.append)
    BrokenSession.failures = 0
    ring = AudioRing(scrcpy.AUDIO_RATE)
    mirror = service.Mirror(FakeAdb(FakeDevice(), [tablet()]), ring, Recorded(), session_class=BrokenSession)

    async def scenario():
        mirror.bind(asyncio.get_running_loop())
        async with TestClient(TestServer(service.api(mirror, ring))) as client:
            response = await client.post("/session", json={"serial": "a64776ce", "sound": "device"})
            target = await (await client.get("/session")).json()
            return response.status, (await response.json())["error"], target

    status, error, target = asyncio.run(scenario())
    assert status == 400 and "ConnectionError: The device closed the stream." in error
    assert target == {"serial": "a64776ce", "sound": "device"}  # It goes on trying.
    for now in (100.0, 100.5, 102.0, 103.0, 106.0):  # It tries at 100, 102 (+2 s) and 106 (+4 s).
        mirror.keep(now)
    assert BrokenSession.failures == 1 + 3
    assert sum("Not connected again yet" in message for message in logged) == 1  # The same reason is logged once.
    mirror.close()


def test_the_video_socket_is_closed_when_the_sound_cant_connect():
    device = FakeDevice(refuse_audio=True)
    session = scrcpy.Session(FakeAdb(device), "a64776ce", log=lambda _m: None)
    with pytest.raises(OSError):
        session.start()
    video = device.connections[0]
    video.settimeout(2)
    try:
        while video.recv(65536):  # This reads what the server sent until the end, when the session closed its side.
            pass
    except ConnectionResetError:
        pass


def test_adb_that_cant_run_says_so(adb_executable, monkeypatch):
    def cannot(*_args, **_kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(adb_module.subprocess, "run", cannot)
    monkeypatch.setattr(adb_module.subprocess, "Popen", cannot)
    with pytest.raises(AdbError, match="can't run here"):
        Adb(adb_executable).transports()
    with pytest.raises(AdbError, match="can't run here"):
        Adb(adb_executable).start("shell")


class TargetService(FakeService):
    """A service that restarted (no target), or follows the device already."""

    def __init__(self, target):
        super().__init__()
        self.target = target

    def status(self, path="status"):
        return self.target if path == "session" else {}


def test_the_session_is_asked_for_again_when_the_service_lost_it(monkeypatch):
    restarted = TargetService({})
    monkeypatch.setattr(backend, "SERVICE", restarted)
    capture = backend.AndroidCapture(FakeAdb(FakeDevice()))
    capture.restore({"serial": "a64776ce", "sound": "device"})
    capture.renew()
    assert restarted.posted == [("session", {"serial": "a64776ce", "sound": "device"})] * 2
    following = TargetService({"serial": "a64776ce", "sound": "device"})
    monkeypatch.setattr(backend, "SERVICE", following)
    capture.renew()
    assert following.posted == []  # It connects again by itself.


def test_a_download_cut_off_is_a_tools_error(monkeypatch):
    import http.client

    def cut(_url, **_kwargs):
        raise http.client.IncompleteRead(b"partial")

    monkeypatch.setattr(tools.http, "download", cut)
    monkeypatch.setattr(tools.machine, "machine", lambda: "x86_64")
    with pytest.raises(tools.ToolsError, match="couldn't be downloaded"):
        tools.install(log=lambda _m: None, platform="linux")


def test_tools_of_an_older_version_are_outdated(monkeypatch):
    assert not tools.outdated()
    tools.adb_path().parent.mkdir(parents=True)
    tools.adb_path().write_text("")
    version = tools.folder() / "platform-tools" / "MININGCAT_VERSION"
    version.write_text(tools.PLATFORM_TOOLS_VERSION)
    (tools.folder() / "scrcpy-server-v4.0").write_text("")
    assert tools.outdated() and not tools.installed()  # The server is older.
    tools.server_path().write_text("")
    assert not tools.outdated() and tools.installed()
    version.write_text("36.0.0")
    assert tools.outdated() and not tools.installed()  # The adb is older.


def test_googles_adb_isnt_installed_where_it_cant_run(monkeypatch):
    monkeypatch.setattr(tools.machine, "machine", lambda: "aarch64")
    with pytest.raises(tools.ToolsError, match="doesn't run on aarch64"):
        tools.install(log=lambda _m: None, platform="linux")


def test_windows_usb_devices_are_told_by_their_name():
    windows = adb_module.parse_devices(
        "List of devices attached\n"
        "a64776ce               device product:muyu_eea model:24091RPADG transport_id:2\n"
        "192.168.1.193:39639    device product:bluejay model:Pixel_6a transport_id:3\n"
    )
    assert [window.usb for window in windows] == [True, False]


def test_linux_without_the_udev_rules_says_what_to_do(adb_executable, monkeypatch):
    output = (
        "List of devices attached\n29231JEGR07271 no permissions (user in plugdev group; are your udev rules "
        "wrong?); see [http://developer.android.com/tools/device.html] usb:1-1 transport_id:1\n"
    )
    monkeypatch.setattr(
        adb_module.subprocess,
        "run",
        FakeAdbProcess(lambda _serial, args: (0, output if args[0] == "devices" else "", "")),
    )
    with pytest.raises(AdbError, match="plugdev"):
        Adb(adb_executable).devices()


# These tests cover what a review found.


def test_a_device_on_the_wifi_is_found_while_another_waits_for_the_user(adb_executable, monkeypatch):
    """A phone plugged in that hasn't allowed this computer yet doesn't hide a tablet that only needs connecting to."""
    connected = []
    unauthorized = "29231JEGR07271 unauthorized usb:1048576X transport_id:1\n"
    tablet_line = "192.168.1.175:35547 device product:muyu_eea model:24091RPADG device:muyu transport_id:6\n"

    def answers(serial, args):
        match args:
            case ["devices", "-l"]:
                return 0, "List of devices attached\n" + unauthorized + (tablet_line if connected else ""), ""
            case ["mdns", "services"]:
                return 0, SERVICES, ""
            case ["connect", address]:
                connected.append(address)
                return 0, f"connected to {address}", ""
        return real_devices(serial, args)

    monkeypatch.setattr(adb_module.subprocess, "run", FakeAdbProcess(answers))
    assert Adb(adb_executable).find("a64776ce").transport.name == "192.168.1.175:35547"
    # With nothing else to connect to, what the phone waits for is still said.
    connected.clear()
    monkeypatch.setattr(Adb, "services", lambda _self: [])
    with pytest.raises(AdbError, match="Allow USB debugging"):
        Adb(adb_executable).find("29231JEGR07271")


def test_another_device_doesnt_wait_for_the_previous_ones_retries(monkeypatch):
    monkeypatch.setattr(service, "log", lambda _m: None)
    ring = AudioRing(scrcpy.AUDIO_RATE)
    adb = FakeAdb(FakeDevice(), [tablet(), tablet("29231JEGR07271")])
    mirror = service.Mirror(adb, ring, Recorded(), session_class=BrokenSession)
    with pytest.raises(CaptureError):
        mirror.start("a64776ce", SOUND_DEVICE)
    for now in range(100, 200, 2):  # Unplugged for long, it is finally tried every MAX_RETRY_S.
        mirror.keep(float(now))
    assert mirror._retry_s == service.MAX_RETRY_S
    with pytest.raises(CaptureError):
        mirror.start("29231JEGR07271", SOUND_DEVICE)
    BrokenSession.failures = 0
    mirror.keep(200.0)
    assert BrokenSession.failures == 1  # It is tried at once, then after RETRY_S.
    mirror.keep(200.0 + service.RETRY_S)
    assert BrokenSession.failures == 2
    mirror.close()


def test_the_session_ends_when_asked_and_a_bad_request_is_refused():
    FakeSession.started = []
    ring = AudioRing(scrcpy.AUDIO_RATE)
    mirror = service.Mirror(FakeAdb(FakeDevice(), [tablet()]), ring, Recorded(), session_class=FakeSession)

    async def scenario():
        mirror.bind(asyncio.get_running_loop())
        async with TestClient(TestServer(service.api(mirror, ring))) as client:
            not_an_object = (await client.post("/session", json=["a64776ce"])).status
            await client.post("/session", json={"serial": "a64776ce", "sound": "computer"})
            ended = await (await client.delete("/session")).json()
            target = await (await client.get("/session")).json()
            return not_an_object, ended, target

    assert asyncio.run(scenario()) == (400, {}, {})
    assert not FakeSession.started[0].alive
    mirror.keep()  # It is not connected to again.
    assert mirror.session is None


def test_release_ends_the_session_only_when_the_service_runs(monkeypatch):
    class Running(FakeService):
        def __init__(self, running):
            super().__init__()
            self.running, self.methods = running, []

        def status(self, path="status"):
            return {} if self.running else None

        def post(self, path, body, timeout=30, method="POST"):
            self.methods.append((method, path))
            return {}

    stopped, running = Running(False), Running(True)
    monkeypatch.setattr(backend, "SERVICE", stopped)
    backend.release()
    monkeypatch.setattr(backend, "SERVICE", running)
    backend.release()
    assert stopped.methods == [] and running.methods == [("DELETE", "session")]


def test_an_update_downloaded_offline_keeps_the_adb_installed(monkeypatch):
    tools.adb_path().parent.mkdir(parents=True)
    tools.adb_path().write_text("the old adb")
    (tools.folder() / "platform-tools" / "MININGCAT_VERSION").write_text("36.0.0")
    tools.server_path().write_text("server")

    def offline(_url, **_kwargs):
        raise OSError("Network is unreachable")

    monkeypatch.setattr(tools.http, "download", offline)
    monkeypatch.setattr(tools.machine, "machine", lambda: "x86_64")
    monkeypatch.setattr(tools, "_stop_server", lambda: pytest.fail("adb stopped before the download"))
    with pytest.raises(tools.ToolsError, match="couldn't be downloaded"):
        tools.install(log=lambda _m: None, platform="linux")
    assert tools.adb_path().read_text() == "the old adb"


def test_the_android_component_isnt_offered_where_adb_cant_run(monkeypatch):
    from miningcat.infrastructure.system import components

    android = components.COMPONENTS[components.ANDROID]
    monkeypatch.setattr(components.platform, "system", lambda: "Linux")
    monkeypatch.setattr(tools.sys, "platform", "linux")
    monkeypatch.setattr(tools.machine, "machine", lambda: "aarch64")
    assert not android.supported and components.COMPONENTS[components.AIRPLAY].supported
    monkeypatch.setattr(tools.machine, "machine", lambda: "x86_64")
    assert android.supported
