"""FairPlay v3 key decryption of AirPlay screen mirroring (playfair_decrypt()), ported from UxPlay's lib/playfair
(https://github.com/FDH2/UxPlay, GPL-3, itself from the playfair reverse engineering): the AES key of the mirroring
session, from the 164-byte key message of fp-setup and the 72-byte `ekey` of SETUP. garble() is in garble.py and the
constant tables in tables.bin, both written by tools/airplay_fairplay.py."""

import math
import struct
from functools import cache

from miningcat.infrastructure.capture.airplay.fairplay import tables
from miningcat.infrastructure.capture.airplay.fairplay.cint import Bytes


@cache
def _t() -> dict:
    t = dict(tables.load())
    t["message_key"] = [t["message_key"][i * 144 : (i + 1) * 144] for i in range(4)]
    t["message_iv"] = [t["message_iv"][i * 16 : (i + 1) * 16] for i in range(4)]
    return t


_MASK = 0xFFFFFFFF


def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def _words(block) -> list[int]:
    return list(struct.unpack("<4I", bytes(block)))


def _set_words(block: bytearray, words) -> None:
    block[:] = struct.pack("<4I", *words)


def generate_key_schedule(key_material: bytes) -> list[tuple[int, int, int, int]]:
    buffer = bytearray(_xor(key_material, _t()["t_key"]))
    schedule = []
    ti = 0
    for round_ in range(11):
        k0 = _words(buffer)[0]
        tables = [((31 * (ti + n)) % 0x28) << 8 for n in range(4)]
        ti += 4
        buffer[0] ^= _t()["table_s1"][tables[0] + buffer[13]] ^ _t()["index_mangle"][round_]
        buffer[1] ^= _t()["table_s1"][tables[1] + buffer[14]]
        buffer[2] ^= _t()["table_s1"][tables[2] + buffer[15]]
        buffer[3] ^= _t()["table_s1"][tables[3] + buffer[12]]
        w = _words(buffer)
        k1, w[1] = w[1], w[1] ^ w[0]
        k2, w[2] = w[2], w[2] ^ w[1]
        k3, w[3] = w[3], w[3] ^ w[2]
        _set_words(buffer, w)
        schedule.append((k0, k1, k2, k3))
    return schedule


def _permute(block: bytearray, table: bytes, offset) -> None:
    """permute_block_1 / permute_block_2 / the table_s10 permutation: offset(n) is the table's offset for byte n."""
    b = block
    b[0] = table[offset(0) + b[0]]
    b[4] = table[offset(4) + b[4]]
    b[8] = table[offset(8) + b[8]]
    b[12] = table[offset(12) + b[12]]
    tmp = b[13]
    b[13] = table[offset(13) + b[9]]
    b[9] = table[offset(9) + b[5]]
    b[5] = table[offset(5) + b[1]]
    b[1] = table[offset(1) + tmp]
    tmp = b[2]
    b[2] = table[offset(2) + b[10]]
    b[10] = table[offset(10) + tmp]
    tmp = b[6]
    b[6] = table[offset(6) + b[14]]
    b[14] = table[offset(14) + tmp]
    tmp = b[3]
    b[3] = table[offset(3) + b[7]]
    b[7] = table[offset(7) + b[11]]
    b[11] = table[offset(11) + b[15]]
    b[15] = table[offset(15) + tmp]


# permute_block_1: table_s3 at a fixed offset per byte
# fmt: off
_P1 = {0: 0x000, 4: 0x400, 8: 0x800, 12: 0xc00, 13: 0x100, 9: 0xd00, 5: 0x900, 1: 0x500,
       2: 0xa00, 10: 0x200, 6: 0xe00, 14: 0x600, 3: 0xf00, 7: 0x300, 11: 0x700, 15: 0xb00}
# fmt: on


def cycle(block: bytearray, schedule) -> None:
    _set_words(block, [w ^ k for w, k in zip(_words(block), schedule[10])])
    _permute(block, _t()["table_s3"], _P1.__getitem__)
    for round_ in range(9):
        keys = [k.to_bytes(4, "little") for k in schedule[9 - round_]]
        w = _words(block)
        for n in range(4):
            b, k = block[4 * n : 4 * n + 4], keys[n]
            w[n] = (
                _t()["table_s5"][b[3] ^ k[3]]
                ^ _t()["table_s6"][b[2] ^ k[2]]
                ^ _t()["table_s7"][b[1] ^ k[1]]
                ^ _t()["table_s8"][b[0] ^ k[0]]
            )
            block[4 * n : 4 * n + 4] = w[n].to_bytes(4, "little")
        r = 8 - round_
        _permute(block, _t()["table_s4"], lambda n, r=r: ((71 * (r * 16 + n)) % 144) << 8)
    _set_words(block, [w ^ k for w, k in zip(_words(block), schedule[0])])


def decrypt_message(message: bytes) -> bytes:
    mode = message[12]
    out = bytearray(128)
    for i in range(8):
        start = 0x80 - 0x10 * i if mode == 3 else 0x10 * (i + 1)
        buffer = bytearray(message[start : start + 16])
        for j in range(9):
            base = 0x80 - 0x10 * j
            key = _t()["message_key"][mode]

            def offset(n, base=base):
                return ((97 * (base + n)) % 144) << 8

            # the table_s2 permutation, each byte then xored with the message key
            _permute(buffer, _t()["table_s2"], offset)
            for n in range(16):
                buffer[n] ^= key[base + n]
            words = [
                _t()["table_s9"][buffer[4 * n]]
                ^ _t()["table_s9"][0x100 + buffer[4 * n + 1]]
                ^ _t()["table_s9"][0x200 + buffer[4 * n + 2]]
                ^ _t()["table_s9"][0x300 + buffer[4 * n + 3]]
                for n in range(4)
            ]
            _set_words(buffer, words)
        _permute(buffer, _t()["table_s10"], lambda n: n << 8)
        if mode in (0, 1, 2):
            previous = message[0x10 * i : 0x10 * i + 16] if i > 0 else _t()["message_iv"][mode]
            out[0x10 * i : 0x10 * i + 16] = _xor(buffer, previous)
        else:
            at = 0x70 - 0x10 * i
            previous = message[at : at + 16] if i < 7 else _t()["message_iv"][mode]
            out[at : at + 16] = _xor(buffer, previous)
    return bytes(out)


_MD5_SHIFT = [7, 12, 17, 22] * 4 + [5, 9, 14, 20] * 4 + [4, 11, 16, 23] * 4 + [6, 10, 15, 21] * 4
_MD5_K = [int((1 << 32) * abs(math.sin(i + 1))) & _MASK for i in range(64)]


def _rol(x: int, n: int) -> int:
    x &= _MASK
    return ((x << n) & _MASK) | (x >> (32 - n))


def modified_md5(block: bytes, key: bytes) -> bytes:
    words = list(struct.unpack("<16I", block))
    key_words = struct.unpack("<4I", key)
    a, b, c, d = key_words

    def input_word(j):
        return int.from_bytes(struct.pack("<I", words[j]), "big")

    for i in range(64):
        if i < 16:
            j, f = i, (b & c) | (~b & d)
        elif i < 32:
            j, f = (5 * i + 1) % 16, (b & d) | (c & ~d)
        elif i < 48:
            j, f = (3 * i + 5) % 16, b ^ c ^ d
        else:
            j, f = 7 * i % 16, c ^ (b | (~d & _MASK))
        z = (_rol((a + input_word(j) + _MD5_K[i] + (f & _MASK)) & _MASK, _MD5_SHIFT[i]) + b) & _MASK
        a, b, c, d = d, z, b, c
        if i == 31:
            for x, y in (
                (a & 15, b & 15),
                (c & 15, d & 15),
                ((a >> 4) & 15, (b >> 4) & 15),
                ((a >> 8) & 15, (b >> 8) & 15),
                ((a >> 12) & 15, (b >> 12) & 15),
            ):
                words[x], words[y] = words[y], words[x]
    return struct.pack("<4I", *((k + v) & _MASK for k, v in zip(key_words, (a, b, c, d))))


def _rol8(x: int, n: int) -> int:
    return (((x << n) & 0xFF) | (x >> (8 - n))) & 0xFF


_I0_INDEX = (18, 22, 23, 0, 5, 19, 32, 31, 10, 21, 30)


def sap_hash(block: bytes) -> bytes:
    buffer0 = Bytes(bytes.fromhex("965FC653F846CC18DFBEB2F838D7EC2203D1208F"))
    buffer2 = Bytes(bytes.fromhex("4354627A18C3D6B39A56F61C143F0C1D3B3683B139514AAA093EFE44AFDEC3209D423A"))
    buffer4 = Bytes(bytes.fromhex("ED25D1BBBC279F02A2A911000CB352C0BDE31B49C7"))
    buffer3 = Bytes(bytes(132))
    # the block's bytes, each 4 reversed (its words read big-endian)
    b1 = bytearray(block[(i % 64) - (i % 4) + 3 - (i % 4)] for i in range(210))
    for i in range(840):
        x = b1[((i - 155) & _MASK) % 210]
        y = b1[((i - 57) & _MASK) % 210]
        z = b1[((i - 13) & _MASK) % 210]
        w = b1[i % 210]
        b1[i % 210] = (_rol8(y, 5) + (_rol8(z, 3) ^ w) - _rol8(x, 7)) & 0xFF
    buffer1 = Bytes(b1)
    from miningcat.infrastructure.capture.airplay.fairplay.garble import garble

    garble(buffer0, buffer1, buffer2, buffer3, buffer4)
    out = bytearray([0xE1] * 16)
    for i in range(11):
        out[i] = 0x3D if i == 3 else (out[i] + buffer3.data[_I0_INDEX[i] * 4]) & 0xFF
    for i, v in enumerate(buffer0.data):
        out[i % 16] ^= v
    for i, v in enumerate(buffer2.data):
        out[i % 16] ^= v
    for i, v in enumerate(buffer1.data):
        out[i % 16] ^= v
    for _ in range(16):
        for i in range(16):
            x, y, z, w = out[(i - 7) % 16], out[i], out[(i - 37) % 16], out[(i - 177) % 16]
            out[i] = _rol8(x, 1) ^ y ^ _rol8(z, 6) ^ _rol8(w, 5)
    return bytes(out)


def generate_session_key(old_sap: bytes, message: bytes) -> bytes:
    new_sap = _t()["static_source_1"] + decrypt_message(message) + old_sap[0x80:0x100] + _t()["static_source_2"]
    key = _t()["initial_session_key"]
    for round_ in range(5):
        base = new_sap[round_ * 64 : round_ * 64 + 64]
        md5 = modified_md5(base, key)
        key = sap_hash(base)
        key = struct.pack(
            "<4I", *((k + m) & _MASK for k, m in zip(struct.unpack("<4I", key), struct.unpack("<4I", md5)))
        )
    key = b"".join(key[i : i + 4][::-1] for i in range(0, 16, 4))
    return bytes(v ^ 121 for v in key)


def decrypt(key_message: bytes, ekey: bytes) -> bytes:
    """The 16-byte AES key from fp-setup's 164-byte key message and SETUP's 72-byte ekey."""
    schedule = generate_key_schedule(generate_session_key(_t()["default_sap"], key_message))
    block = bytearray(_xor(ekey[56:72], _t()["z_key"]))
    cycle(block, schedule)
    key = _xor(block, ekey[16:32])
    return _xor(_xor(key, _t()["x_key"]), _t()["z_key"])
