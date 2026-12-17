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
    loaded = dict(tables.load())
    loaded["message_key"] = [loaded["message_key"][mode * 144 : (mode + 1) * 144] for mode in range(4)]
    loaded["message_iv"] = [loaded["message_iv"][mode * 16 : (mode + 1) * 16] for mode in range(4)]
    return loaded


_MASK = 0xFFFFFFFF


def _xor(first: bytes, second: bytes) -> bytes:
    return bytes(first_byte ^ second_byte for first_byte, second_byte in zip(first, second))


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
        tables = [((31 * (ti + byte_index)) % 0x28) << 8 for byte_index in range(4)]
        ti += 4
        buffer[0] ^= _t()["table_s1"][tables[0] + buffer[13]] ^ _t()["index_mangle"][round_]
        buffer[1] ^= _t()["table_s1"][tables[1] + buffer[14]]
        buffer[2] ^= _t()["table_s1"][tables[2] + buffer[15]]
        buffer[3] ^= _t()["table_s1"][tables[3] + buffer[12]]
        words = _words(buffer)
        k1, words[1] = words[1], words[1] ^ words[0]
        k2, words[2] = words[2], words[2] ^ words[1]
        k3, words[3] = words[3], words[3] ^ words[2]
        _set_words(buffer, words)
        schedule.append((k0, k1, k2, k3))
    return schedule


def _permute(block: bytearray, table: bytes, offset) -> None:
    """permute_block_1 / permute_block_2 / the table_s10 permutation: offset(n) is the table's offset for byte n."""
    block[0] = table[offset(0) + block[0]]
    block[4] = table[offset(4) + block[4]]
    block[8] = table[offset(8) + block[8]]
    block[12] = table[offset(12) + block[12]]
    tmp = block[13]
    block[13] = table[offset(13) + block[9]]
    block[9] = table[offset(9) + block[5]]
    block[5] = table[offset(5) + block[1]]
    block[1] = table[offset(1) + tmp]
    tmp = block[2]
    block[2] = table[offset(2) + block[10]]
    block[10] = table[offset(10) + tmp]
    tmp = block[6]
    block[6] = table[offset(6) + block[14]]
    block[14] = table[offset(14) + tmp]
    tmp = block[3]
    block[3] = table[offset(3) + block[7]]
    block[7] = table[offset(7) + block[11]]
    block[11] = table[offset(11) + block[15]]
    block[15] = table[offset(15) + tmp]


# The permute_block_1 function reads table_s3 at a fixed offset per byte.
# fmt: off
_P1 = {0: 0x000, 4: 0x400, 8: 0x800, 12: 0xc00, 13: 0x100, 9: 0xd00, 5: 0x900, 1: 0x500,
       2: 0xa00, 10: 0x200, 6: 0xe00, 14: 0x600, 3: 0xf00, 7: 0x300, 11: 0x700, 15: 0xb00}
# fmt: on


def cycle(block: bytearray, schedule) -> None:
    _set_words(block, [word ^ key for word, key in zip(_words(block), schedule[10])])
    _permute(block, _t()["table_s3"], _P1.__getitem__)
    for round_ in range(9):
        keys = [key.to_bytes(4, "little") for key in schedule[9 - round_]]
        words = _words(block)
        for word_index in range(4):
            part, key = block[4 * word_index : 4 * word_index + 4], keys[word_index]
            words[word_index] = (
                _t()["table_s5"][part[3] ^ key[3]]
                ^ _t()["table_s6"][part[2] ^ key[2]]
                ^ _t()["table_s7"][part[1] ^ key[1]]
                ^ _t()["table_s8"][part[0] ^ key[0]]
            )
            block[4 * word_index : 4 * word_index + 4] = words[word_index].to_bytes(4, "little")
        reverse_round = 8 - round_
        _permute(
            block,
            _t()["table_s4"],
            lambda byte_index, reverse_round=reverse_round: ((71 * (reverse_round * 16 + byte_index)) % 144) << 8,
        )
    _set_words(block, [word ^ key for word, key in zip(_words(block), schedule[0])])


def decrypt_message(message: bytes) -> bytes:
    mode = message[12]
    out = bytearray(128)
    for block_index in range(8):
        start = 0x80 - 0x10 * block_index if mode == 3 else 0x10 * (block_index + 1)
        buffer = bytearray(message[start : start + 16])
        for round_index in range(9):
            base = 0x80 - 0x10 * round_index
            key = _t()["message_key"][mode]

            def offset(byte_index, base=base):
                return ((97 * (base + byte_index)) % 144) << 8

            # The table_s2 permutation comes first, then each byte is xored with the message key.
            _permute(buffer, _t()["table_s2"], offset)
            for byte_index in range(16):
                buffer[byte_index] ^= key[base + byte_index]
            words = [
                _t()["table_s9"][buffer[4 * word_index]]
                ^ _t()["table_s9"][0x100 + buffer[4 * word_index + 1]]
                ^ _t()["table_s9"][0x200 + buffer[4 * word_index + 2]]
                ^ _t()["table_s9"][0x300 + buffer[4 * word_index + 3]]
                for word_index in range(4)
            ]
            _set_words(buffer, words)
        _permute(buffer, _t()["table_s10"], lambda byte_index: byte_index << 8)
        if mode in (0, 1, 2):
            previous = (
                message[0x10 * block_index : 0x10 * block_index + 16] if block_index > 0 else _t()["message_iv"][mode]
            )
            out[0x10 * block_index : 0x10 * block_index + 16] = _xor(buffer, previous)
        else:
            at = 0x70 - 0x10 * block_index
            previous = message[at : at + 16] if block_index < 7 else _t()["message_iv"][mode]
            out[at : at + 16] = _xor(buffer, previous)
    return bytes(out)


_MD5_SHIFT = [7, 12, 17, 22] * 4 + [5, 9, 14, 20] * 4 + [4, 11, 16, 23] * 4 + [6, 10, 15, 21] * 4
_MD5_K = [int((1 << 32) * abs(math.sin(step + 1))) & _MASK for step in range(64)]


def _rol(value: int, count: int) -> int:
    value &= _MASK
    return ((value << count) & _MASK) | (value >> (32 - count))


def modified_md5(block: bytes, key: bytes) -> bytes:
    words = list(struct.unpack("<16I", block))
    key_words = struct.unpack("<4I", key)
    state_a, state_b, state_c, state_d = key_words

    def input_word(index):
        return int.from_bytes(struct.pack("<I", words[index]), "big")

    for step in range(64):
        if step < 16:
            index, mixed = step, (state_b & state_c) | (~state_b & state_d)
        elif step < 32:
            index, mixed = (5 * step + 1) % 16, (state_b & state_d) | (state_c & ~state_d)
        elif step < 48:
            index, mixed = (3 * step + 5) % 16, state_b ^ state_c ^ state_d
        else:
            index, mixed = 7 * step % 16, state_c ^ (state_b | (~state_d & _MASK))
        rotated = (
            _rol((state_a + input_word(index) + _MD5_K[step] + (mixed & _MASK)) & _MASK, _MD5_SHIFT[step]) + state_b
        ) & _MASK
        state_a, state_b, state_c, state_d = state_d, rotated, state_b, state_c
        if step == 31:
            for first, second in (
                (state_a & 15, state_b & 15),
                (state_c & 15, state_d & 15),
                ((state_a >> 4) & 15, (state_b >> 4) & 15),
                ((state_a >> 8) & 15, (state_b >> 8) & 15),
                ((state_a >> 12) & 15, (state_b >> 12) & 15),
            ):
                words[first], words[second] = words[second], words[first]
    state = (state_a, state_b, state_c, state_d)
    return struct.pack("<4I", *((key_word + value) & _MASK for key_word, value in zip(key_words, state)))


def _rol8(value: int, count: int) -> int:
    return (((value << count) & 0xFF) | (value >> (8 - count))) & 0xFF


_I0_INDEX = (18, 22, 23, 0, 5, 19, 32, 31, 10, 21, 30)


def sap_hash(block: bytes) -> bytes:
    buffer0 = Bytes(bytes.fromhex("965FC653F846CC18DFBEB2F838D7EC2203D1208F"))
    buffer2 = Bytes(bytes.fromhex("4354627A18C3D6B39A56F61C143F0C1D3B3683B139514AAA093EFE44AFDEC3209D423A"))
    buffer4 = Bytes(bytes.fromhex("ED25D1BBBC279F02A2A911000CB352C0BDE31B49C7"))
    buffer3 = Bytes(bytes(132))
    # The block's words are read big-endian, so each group of 4 bytes is reversed.
    b1 = bytearray(block[(index % 64) - (index % 4) + 3 - (index % 4)] for index in range(210))
    for index in range(840):
        far = b1[((index - 155) & _MASK) % 210]
        middle = b1[((index - 57) & _MASK) % 210]
        near = b1[((index - 13) & _MASK) % 210]
        current = b1[index % 210]
        b1[index % 210] = (_rol8(middle, 5) + (_rol8(near, 3) ^ current) - _rol8(far, 7)) & 0xFF
    buffer1 = Bytes(b1)
    from miningcat.infrastructure.capture.airplay.fairplay.garble import garble

    garble(buffer0, buffer1, buffer2, buffer3, buffer4)
    out = bytearray([0xE1] * 16)
    for index in range(11):
        out[index] = 0x3D if index == 3 else (out[index] + buffer3.data[_I0_INDEX[index] * 4]) & 0xFF
    for index, value in enumerate(buffer0.data):
        out[index % 16] ^= value
    for index, value in enumerate(buffer2.data):
        out[index % 16] ^= value
    for index, value in enumerate(buffer1.data):
        out[index % 16] ^= value
    for _ in range(16):
        for index in range(16):
            first, second = out[(index - 7) % 16], out[index]
            third, fourth = out[(index - 37) % 16], out[(index - 177) % 16]
            out[index] = _rol8(first, 1) ^ second ^ _rol8(third, 6) ^ _rol8(fourth, 5)
    return bytes(out)


def generate_session_key(old_sap: bytes, message: bytes) -> bytes:
    new_sap = _t()["static_source_1"] + decrypt_message(message) + old_sap[0x80:0x100] + _t()["static_source_2"]
    key = _t()["initial_session_key"]
    for round_ in range(5):
        base = new_sap[round_ * 64 : round_ * 64 + 64]
        md5 = modified_md5(base, key)
        key = sap_hash(base)
        key = struct.pack(
            "<4I",
            *(
                (key_word + md5_word) & _MASK
                for key_word, md5_word in zip(struct.unpack("<4I", key), struct.unpack("<4I", md5))
            ),
        )
    key = b"".join(key[start : start + 4][::-1] for start in range(0, 16, 4))
    return bytes(byte ^ 121 for byte in key)


def decrypt(key_message: bytes, ekey: bytes) -> bytes:
    """The 16-byte AES key from fp-setup's 164-byte key message and SETUP's 72-byte ekey."""
    schedule = generate_key_schedule(generate_session_key(_t()["default_sap"], key_message))
    block = bytearray(_xor(ekey[56:72], _t()["z_key"]))
    cycle(block, schedule)
    key = _xor(block, ekey[16:32])
    return _xor(_xor(key, _t()["x_key"]), _t()["z_key"])
