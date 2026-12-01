"""The mirroring's two streams, decrypted and decoded: the screen (H.264 over TCP) and the sound (AAC-ELD over RTP/UDP),
as UxPlay's lib/raop_rtp_mirror.c, mirror_buffer.c and raop_buffer.c receive them. Decoded with PyAV (FFmpeg)."""
import hashlib
import struct
from collections import deque

import av
import numpy as np
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

START_CODE = b"\x00\x00\x00\x01"
HEADER_SIZE = 128
# The header's payload kinds.
VIDEO, CODEC = 0, 1

AUDIO_RATE = 44100
# AudioSpecificConfig of the AAC-ELD the phone sends ("ct": 8): 44.1 kHz, stereo, 480 samples per frame.
_AAC_ELD_CONFIG = bytes.fromhex("f8e85000")
_AUDIO_PAYLOAD_TYPE = 0x60
_RTP_HEADER = 12


class StreamError(ValueError):
    pass


def session_key(fairplay_key: bytes, pairing_secret: bytes) -> bytes:
    """The key of both streams: FairPlay's key, hashed with the connection's pairing secret."""
    return hashlib.sha512(fairplay_key + pairing_secret).digest()[:16]


class Video:
    """The screen: each packet is a 128-byte header (payload size, kind, timestamp...) then its payload. A CODEC packet
    holds the H.264 parameter sets (avcC, in clear), a VIDEO packet a frame's NAL units (length-prefixed), encrypted with
    one AES-CTR keystream over all of them."""

    def __init__(self, key: bytes, stream_id: int):
        stream_id %= 2 ** 64  # sent as an unsigned 64-bit integer, which plistlib may read as a negative one
        stream_key = hashlib.sha512(f"AirPlayStreamKey{stream_id}".encode() + key).digest()[:16]
        stream_iv = hashlib.sha512(f"AirPlayStreamIV{stream_id}".encode() + key).digest()[:16]
        self._cipher = Cipher(algorithms.AES(stream_key), modes.CTR(stream_iv)).decryptor()
        self._parameter_sets = b""
        self._decoder = av.CodecContext.create("h264", "r")
        self.frame: av.VideoFrame | None = None
        self.frames = 0

    @staticmethod
    def payload_size(header: bytes) -> int:
        return struct.unpack("<I", header[:4])[0]

    def access_unit(self, header: bytes, payload: bytes) -> bytes | None:
        """A VIDEO packet's frame as H.264 Annex B (after the parameter sets of the CODEC packet before it, if any).
        None for the other packets."""
        if header[4] == CODEC:
            self._parameter_sets = _annex_b_parameter_sets(payload) if payload else b""
            return None
        if header[4] != VIDEO:
            return None
        data = bytearray(self._cipher.update(payload))
        at = 0
        while at + 4 <= len(data):
            length = struct.unpack(">I", data[at:at + 4])[0]
            if length > len(data) - at - 4:
                raise StreamError("Invalid video frame: the stream's key is wrong, or the stream is corrupt.")
            data[at:at + 4] = START_CODE
            at += 4 + length
        unit, self._parameter_sets = self._parameter_sets + bytes(data), b""
        return unit

    def feed(self, header: bytes, payload: bytes) -> None:
        unit = self.access_unit(header, payload)
        if unit is None:
            return
        try:
            for frame in self._decoder.decode(av.Packet(unit)):
                self.frame = frame
                self.frames += 1
        except av.error.FFmpegError:
            pass  # a frame lost or damaged: the next keyframe repairs the picture


def _annex_b_parameter_sets(avcc: bytes) -> bytes:
    """The SPS and PPS of an avcC record, with start codes."""
    if avcc[4:8] == b"hvc1":
        raise StreamError("H.265 mirroring isn't supported.")
    out, at = b"", 5
    for _kind in ("sps", "pps"):
        count = avcc[at] & 0x1F
        at += 1
        for _ in range(count):
            length = struct.unpack(">H", avcc[at:at + 2])[0]
            out += START_CODE + avcc[at + 2:at + 2 + length]
            at += 2 + length
    return out


class Audio:
    """The sound: RTP packets whose payload's whole 16-byte blocks are encrypted with AES-CBC (the IV starting over at
    each packet). With "redundantAudio", each frame comes several times: only the first copy is kept."""

    def __init__(self, key: bytes, iv: bytes):
        self._key, self._iv = key, iv
        self._seen: deque[int] = deque(maxlen=64)
        self._decoder = av.CodecContext.create("aac", "r")
        self._decoder.extradata = _AAC_ELD_CONFIG
        self._decoder.sample_rate = AUDIO_RATE
        self._decoder.layout = "stereo"

    def frame(self, packet: bytes) -> bytes | None:
        """A packet's AAC-ELD frame, decrypted. None for a copy already seen, or a packet that isn't sound."""
        if len(packet) <= _RTP_HEADER or packet[1] & 0x7F != _AUDIO_PAYLOAD_TYPE:
            return None
        sequence = struct.unpack(">H", packet[2:4])[0]
        if sequence in self._seen:
            return None
        self._seen.append(sequence)
        payload = packet[_RTP_HEADER:]
        whole = len(payload) // 16 * 16
        decryptor = Cipher(algorithms.AES(self._key), modes.CBC(self._iv)).decryptor()
        return decryptor.update(payload[:whole]) + payload[whole:]

    def decode(self, packet: bytes) -> np.ndarray | None:
        """A packet's sound, as float32 samples, shape (2, n). None when there's none."""
        frame = self.frame(packet)
        if frame is None:
            return None
        try:
            decoded = self._decoder.decode(av.Packet(frame))
        except av.error.FFmpegError:
            return None
        if not decoded:
            return None
        return np.concatenate([f.to_ndarray() for f in decoded], axis=1)
