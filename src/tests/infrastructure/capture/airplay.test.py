"""The AirPlay receiver (infrastructure/capture/airplay/): what can be checked without a phone, with the real cryptography,
sockets and decoders."""

import asyncio
import hashlib
import plistlib
import struct
import threading
import time

import numpy as np
import pytest

av = pytest.importorskip("av")

from aiohttp.test_utils import TestClient, TestServer
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from miningcat.infrastructure.capture.airplay import advertise, backend, fairplay, receiver, service, streams
from miningcat.infrastructure.capture.airplay.pairing import Identity, PairingError, PairVerify
from miningcat.infrastructure.capture.audio import AudioRing
from miningcat.infrastructure.capture.mirroring import playback, server

KEY = bytes(range(16))
IV = bytes(range(16, 32))


@pytest.fixture
def identity(tmp_path):
    return Identity.load(tmp_path / "airplay.json")


def raw(key) -> bytes:
    return key.public_bytes(Encoding.Raw, PublicFormat.Raw)


# These tests cover identity and pairing.


def test_the_identity_is_kept_so_that_phones_find_the_same_receiver(tmp_path):
    path = tmp_path / "user" / "airplay.json"
    first = Identity.load(path)
    assert Identity.load(path) == first
    mac = bytes.fromhex(first.device_id.replace(":", ""))
    assert len(mac) == 6 and mac[0] & 0x03 == 0x02  # A locally administered unicast address can't be a real device's.
    assert len(first.public_key) == 32


def test_pair_verify_shares_a_secret_with_the_phone(identity):
    phone_x, phone_ed = X25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    verify = PairVerify(identity)

    answer = verify.answer(b"\x01\x00\x00\x00" + raw(phone_x.public_key()) + raw(phone_ed.public_key()))
    receiver_x, encrypted = answer[:32], answer[32:]
    secret = phone_x.exchange(X25519PublicKey.from_public_bytes(receiver_x))
    assert secret == verify.secret
    # The phone checks the receiver's signature, encrypted with the secret's keystream.
    aes_key = hashlib.sha512(b"Pair-Verify-AES-Key" + secret).digest()[:16]
    aes_iv = hashlib.sha512(b"Pair-Verify-AES-IV" + secret).digest()[:16]
    keystream = Cipher(algorithms.AES(aes_key), modes.CTR(aes_iv)).encryptor()
    signature = keystream.update(encrypted)
    Ed25519PrivateKey.from_private_bytes(identity.private_key).public_key().verify(
        signature, receiver_x + raw(phone_x.public_key())
    )
    # The phone answers with its own signature, on the keystream that follows.
    assert not verify.verified
    theirs = keystream.update(phone_ed.sign(raw(phone_x.public_key()) + receiver_x))
    assert verify.answer(b"\x00\x00\x00\x00" + theirs) == b""
    assert verify.verified


def test_pair_verify_refuses_a_wrong_signature(identity):
    phone_x, phone_ed = X25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    verify = PairVerify(identity)
    verify.answer(b"\x01\x00\x00\x00" + raw(phone_x.public_key()) + raw(phone_ed.public_key()))
    with pytest.raises(PairingError, match="signature"):
        verify.answer(b"\x00\x00\x00\x00" + bytes(64))
    assert not verify.verified
    with pytest.raises(PairingError):
        PairVerify(identity).answer(b"\x00\x00\x00\x00" + bytes(64))  # The second step comes first.


def test_fairplay_setup_answers_each_mode_of_version_3():
    request = bytearray(b"FPLY\x03\x01\x01" + bytes(9))
    replies = set()
    for mode in range(4):
        request[14] = mode
        reply = fairplay.setup_reply(bytes(request))
        assert reply.startswith(b"FPLY") and len(reply) == 142
        replies.add(reply)
    assert len(replies) == 4
    request[4] = 2
    with pytest.raises(fairplay.FairPlayError, match="v3"):
        fairplay.setup_reply(bytes(request))


def test_fairplay_handshake_echoes_the_key_messages_end():
    message = b"FPLY\x03\x01\x03" + bytes(137) + bytes(range(20))
    assert fairplay.handshake_reply(message) == bytes.fromhex("46504c590301040000000014") + bytes(range(20))
    with pytest.raises(fairplay.FairPlayError):
        fairplay.handshake_reply(message[:-1])


# These tests cover the screen.


def video_header(kind: int, size: int) -> bytes:
    return struct.pack("<IB", size, kind) + bytes(streams.HEADER_SIZE - 5)


def avcc(sps: bytes, pps: bytes) -> bytes:
    return (
        bytes([1, 0x64, 0, 0x28, 0xFF, 0xE1])
        + struct.pack(">H", len(sps))
        + sps
        + bytes([1])
        + struct.pack(">H", len(pps))
        + pps
    )


def stream_cipher(stream_id: int):
    key = hashlib.sha512(f"AirPlayStreamKey{stream_id}".encode() + KEY).digest()[:16]
    iv = hashlib.sha512(f"AirPlayStreamIV{stream_id}".encode() + KEY).digest()[:16]
    return Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor()


def test_screen_frames_become_annex_b_after_their_parameter_sets():
    video = streams.Video(KEY, 42)
    phone = stream_cipher(42)
    sps, pps = b"\x67SPS", b"\x68PPS"
    assert video.access_unit(video_header(streams.CODEC, 0), avcc(sps, pps)) is None
    nals = [b"\x65first slice", b"\x41second"]
    frame = b"".join(struct.pack(">I", len(part)) + part for part in nals)
    unit = video.access_unit(video_header(streams.VIDEO, len(frame)), phone.update(frame))
    assert unit == b"".join(streams.START_CODE + part for part in (sps, pps, *nals))
    # The parameter sets come only before the frame following them, with one keystream over all frames.
    next_frame = struct.pack(">I", 3) + b"\x41ab"
    assert video.access_unit(video_header(streams.VIDEO, 7), phone.update(next_frame)) == streams.START_CODE + b"\x41ab"
    assert video.access_unit(video_header(2, 0), b"") is None  # This is a heartbeat.


def test_a_screen_frame_with_the_wrong_key_is_refused():
    video = streams.Video(KEY, 42)
    garbage = stream_cipher(7).update(struct.pack(">I", 3) + b"abc")
    with pytest.raises(streams.StreamError):
        video.access_unit(video_header(streams.VIDEO, len(garbage)), garbage)


def test_h265_mirroring_isnt_supported():
    with pytest.raises(streams.StreamError, match=r"H\.265"):
        streams.Video(KEY, 1).access_unit(video_header(streams.CODEC, 0), b"\x01\x00\x00\x00hvc1" + bytes(20))


def test_the_stream_id_is_read_as_unsigned():
    # Since plistlib may read the phone's unsigned 64-bit id as negative, the key is the unsigned one's.
    signed = streams.Video(KEY, -1)
    phone = stream_cipher(2**64 - 1)
    frame = struct.pack(">I", 2) + b"\x65x"
    assert signed.access_unit(video_header(streams.VIDEO, 6), phone.update(frame)) == streams.START_CODE + b"\x65x"


# These tests cover the sound.


def sound_packet(sequence: int, payload: bytes) -> bytes:
    """An RTP packet as the phone sends it: its payload's whole 16-byte blocks encrypted with AES-CBC."""
    whole = len(payload) // 16 * 16
    encrypted = Cipher(algorithms.AES(KEY), modes.CBC(IV)).encryptor().update(payload[:whole]) + payload[whole:]
    return bytes([0x80, 0x60]) + struct.pack(">HII", sequence, sequence * 480, 0) + encrypted


def frame(sequence: int) -> bytes:
    return f"frame {sequence:05d} ".encode() * 2 + b"tail"  # This is 2 whole blocks plus 4 bytes in clear.


def test_sound_frames_are_decrypted():
    audio = streams.Audio(KEY, IV)
    assert audio.frames(sound_packet(10, frame(10))) == [frame(10)]
    assert audio.frames(b"\x80\x61" + bytes(20)) == []  # Another payload type is not sound.


def test_sound_frames_come_out_in_order_once_each():
    audio = streams.Audio(KEY, IV)
    received = [10, 12, 11, 11, 13, 12, 9]  # These are out of order, with copies (redundant audio) and a late one.
    out = [decoded for sequence in received for decoded in audio.frames(sound_packet(sequence, frame(sequence)))]
    assert out == [frame(number) for number in (10, 11, 12, 13)]


def test_a_lost_sound_packet_is_skipped_once_a_few_later_ones_wait():
    audio = streams.Audio(KEY, IV)
    audio.frames(sound_packet(1, frame(1)))
    later = range(3, 3 + streams.REORDER_PACKETS)
    assert [
        decoded for sequence in later for decoded in audio.frames(sound_packet(sequence, frame(sequence)))
    ] == []  # It is waiting for packet 2.
    last = 3 + streams.REORDER_PACKETS
    assert audio.frames(sound_packet(last, frame(last))) == [frame(sequence) for sequence in range(3, last + 1)]
    assert audio.frames(sound_packet(2, frame(2))) == []  # This packet comes too late.


def test_sound_sequence_numbers_wrap_around():
    audio = streams.Audio(KEY, IV)
    sequences = [65534, 0, 65535, 1]
    out = [decoded for sequence in sequences for decoded in audio.frames(sound_packet(sequence, frame(sequence)))]
    assert out == [frame(sequence) for sequence in (65534, 65535, 0, 1)]


# These tests cover the receiver.


def test_volume_gain():
    assert receiver.volume_gain(-144.0) == 0.0
    assert receiver.volume_gain(0.0) == 1.0
    assert receiver.volume_gain(-20.0) == pytest.approx(0.1)
    assert receiver.volume_gain(-50.0) == receiver.volume_gain(-30.0)  # This is the quietest.


def test_another_phone_takes_over_only_once_the_one_mirroring_went_quiet():
    now = [100.0]
    mirroring = receiver.Mirroring("Ana's iPhone", "192.168.1.20", KEY, IV, 0, "AA:BB", clock=lambda: now[0])
    assert receiver.may_take_over(None, "CC:DD")
    assert not receiver.may_take_over(mirroring, "CC:DD")  # This is someone else on the Wi-Fi.
    assert receiver.may_take_over(mirroring, "AA:BB")  # This is the same phone, reconnecting.
    now[0] += receiver.IDLE_S - 1
    mirroring.heard()
    now[0] += receiver.IDLE_S - 1
    assert not receiver.may_take_over(mirroring, "CC:DD")
    now[0] += 2
    assert receiver.may_take_over(mirroring, "CC:DD")  # It left without a word, out of the Wi-Fi.


def test_a_phone_without_an_id_is_known_by_its_address():
    mirroring = receiver.Mirroring("iPad", "192.168.1.21", KEY, IV, 0)
    assert receiver.may_take_over(mirroring, "192.168.1.21")


def test_the_streams_ports_follow_the_receivers():
    assert receiver.StreamPorts.after(7100) == receiver.StreamPorts(7101, 7102, 7103, 7104)


async def rtsp(port: int, *requests: bytes) -> list[tuple[str, dict, bytes]]:
    """Sends requests on one connection, as a phone does, and reads their responses."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    responses = []
    try:
        for request in requests:
            writer.write(request)
            await writer.drain()
            head = (await reader.readuntil(b"\r\n\r\n")).decode().split("\r\n")
            headers = {
                key.lower(): value.strip() for key, _, value in (line.partition(":") for line in head[1:] if line)
            }
            responses.append((head[0], headers, await reader.readexactly(int(headers["content-length"]))))
    finally:
        writer.close()
    return responses


def test_the_receiver_answers_phones_over_rtsp(identity):
    async def scenario():
        receiver_ = receiver.Receiver(identity, "MiningCat", log=lambda _message: None)
        port = await receiver_.start(0)
        try:
            return await rtsp(
                port, b"GET /info RTSP/1.0\r\nCSeq: 1\r\n\r\n", b"GET_PARAMETER rtsp://x/1 RTSP/1.0\r\nCSeq: 2\r\n\r\n"
            )
        finally:
            await receiver_.close()

    info, volume = asyncio.run(scenario())
    assert info[0] == "RTSP/1.0 200 OK" and info[1]["cseq"] == "1"
    assert info[1]["content-type"] == "application/x-apple-binary-plist"
    details = plistlib.loads(info[2])
    assert details["name"] == "MiningCat"
    assert details["deviceID"] == identity.device_id
    assert details["pk"] == identity.public_key
    assert details["features"] == advertise.features()
    assert volume[1]["cseq"] == "2"
    assert volume[0] == "RTSP/1.0 200 OK" and volume[2].startswith(b"volume:")


def test_setup_with_a_session_key_needs_the_pairing_first(identity):
    body = plistlib.dumps({"ekey": bytes(72), "eiv": IV, "name": "iPhone"}, fmt=plistlib.FMT_BINARY)

    async def scenario():
        receiver_ = receiver.Receiver(identity, log=lambda _message: None)
        port = await receiver_.start(0)
        try:
            request = (f"SETUP rtsp://x/1 RTSP/1.0\r\nCSeq: 4\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body
            return (await rtsp(port, request))[0], receiver_.device
        finally:
            await receiver_.close()

    (status, _headers, _body), device = asyncio.run(scenario())
    assert status == "RTSP/1.0 400 Bad Request"
    assert device is None


def test_bonjour_records_announce_a_mirroring_receiver(identity):
    (airplay_name, airplay_kind, airplay), (raop_name, raop_kind, raop) = advertise.records("MiningCat", identity)
    assert (airplay_name, airplay_kind, raop_kind) == ("MiningCat", "_airplay._tcp", "_raop._tcp")
    assert raop_name == identity.device_id.replace(":", "") + "@MiningCat"
    assert airplay["deviceid"] == identity.device_id
    assert airplay["pk"] == raop["pk"] == identity.public_key.hex()
    assert int(airplay["features"].split(",")[0], 16) == advertise.FEATURES[0]


# These tests cover the local service.


def test_the_service_gives_the_sound_by_the_shared_clock(identity):
    now = [50.0]
    ring = AudioRing(1000, seconds=10, clock=lambda: now[0])
    ring.write(np.linspace(0, 1, 1000, dtype=np.float32))  # The second one goes up to 50.0.

    async def scenario():
        app = service.api(receiver.Receiver(identity), ring)
        async with TestClient(TestServer(app)) as client:
            status = await (await client.get("/status")).json()
            frame = await client.get("/frame")
            sound = await client.get("/audio?start=49.5&end=50.0")
            bad = await client.get("/audio?start=x")
            return status, frame.status, await sound.read(), dict(sound.headers), bad.status

    status, frame_status, data, headers, bad = asyncio.run(scenario())
    assert status == {"device": None, "idle": False, "frames": 0, "width": 0, "height": 0}
    assert frame_status == 404  # Nothing is mirrored.
    samples = np.frombuffer(data, dtype="<f4")
    assert len(samples) == 500 and samples[-1] == pytest.approx(1.0)
    assert (float(headers["X-Start"]), int(headers["X-Rate"])) == (49.5, 1000)
    assert bad == 400


# These tests cover the live video.


class FakeScreen:
    """A mirroring's video, its images given by the test."""

    def __init__(self):
        self.frame, self.frames = None, 0

    def show(self, level: int) -> None:
        self.frame = av.VideoFrame.from_ndarray(np.full((8, 16, 3), level, np.uint8), format="rgb24")
        self.frames += 1


def mirroring_of(phone: receiver.Receiver, clock=lambda: 0.0) -> FakeScreen:
    phone.mirroring = receiver.Mirroring("iPhone", "10.0.0.1", KEY, IV, 0, clock=clock)
    phone.mirroring.video = FakeScreen()
    return phone.mirroring.video


def test_only_new_images_are_given_to_the_live_video(identity, monkeypatch):
    monkeypatch.setattr(server, "FRAME_WAIT_S", 0.1)
    now = [0.0]

    async def scenario():
        phone = receiver.Receiver(identity)
        screen = mirroring_of(phone, lambda: now[0])
        screen.show(10)
        async with TestClient(TestServer(service.api(phone, AudioRing(1000)))) as client:
            first = (await client.get("/frame")).headers["X-Frame"]
            unchanged = (await client.get(f"/frame?after={first}")).status
            screen.show(20)
            second = (await client.get(f"/frame?after={first}")).headers["X-Frame"]
            # Another mirroring starts over, so its first image is a new one.
            mirroring_of(phone, lambda: now[0]).show(30)
            third = (await client.get(f"/frame?after={second}")).headers["X-Frame"]
            now[0] = receiver.IDLE_S + 1
            return first, unchanged, second, third, (await client.get("/frame")).status

    first, unchanged, second, third, quiet = asyncio.run(scenario())
    assert (unchanged, quiet) == (204, 410)
    assert int(first) < int(second) < int(third)


def test_the_live_video_says_the_phone_went_quiet_and_comes_back_with_it(identity):
    now = [0.0]

    async def scenario():
        phone = receiver.Receiver(identity)
        screen = mirroring_of(phone, lambda: now[0])
        screen.show(200)
        async with TestServer(service.api(phone, AudioRing(1000))) as server:
            video = backend.AirPlayVideoStream("127.0.0.1", server.port)
            video.start()
            try:
                frame = await asyncio.to_thread(video.wait_next, 0, 3)
                assert frame.pixels.shape == (8, 16, 3)
                assert await asyncio.to_thread(video.wait_next, frame.number, 0.3) is None  # The same image isn't new.
                now[0] = receiver.IDLE_S + 1
                for _ in range(40):
                    if video.error:
                        break
                    await asyncio.sleep(0.1)
                assert video.error == backend.QUIET
                phone.mirroring.heard()
                assert await asyncio.to_thread(video.wait_next, frame.number, 3) is not None
                assert video.error is None
            finally:
                await asyncio.to_thread(video.close)

    asyncio.run(scenario())


# These tests cover playback.


def test_the_sound_played_never_stays_behind(monkeypatch):
    written, opened = [], threading.Event()

    class SlowToOpen:
        def __init__(self, _rate):
            opened.wait(5)

        def write(self, data):
            written.append(np.frombuffer(data, "<f4")[0])
            return False

        def close(self):
            pass

    monkeypatch.setattr(playback, "_output_class", lambda: SlowToOpen)
    player = playback.Player(44100, log=lambda _message: None)
    for index in range(200):  # More than 2 s of sound come while the output opens.
        player.play(np.full((2, 480), index, np.float32))
        assert player.waiting_s <= playback.MAX_WAITING_S
    opened.set()
    deadline = time.monotonic() + 3
    while player.waiting_s and time.monotonic() < deadline:
        time.sleep(0.01)
    player.close()
    assert written[-1] == 199  # The latest sound is the one kept.
    assert len(written) < 20
