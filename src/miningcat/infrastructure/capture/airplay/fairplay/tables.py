"""The constant tables of FairPlay's key decryption, from UxPlay's lib/playfair (GPL-3), kept in tables.bin: one after
the other in LAYOUT's order, 32-bit ones little-endian. tools/airplay_fairplay.py writes it from UxPlay's sources."""

import struct
from pathlib import Path

DATA = Path(__file__).with_name("tables.bin")

# Each entry is (name, bytes per item, item count).
# fmt: off
LAYOUT = (
    ("message_key", 1, 4 * 144), ("message_iv", 1, 4 * 16),
    ("z_key", 1, 16), ("x_key", 1, 16), ("t_key", 1, 16),
    ("table_s1", 1, 0x28 * 256), ("table_s2", 1, 144 * 256), ("table_s3", 1, 16 * 256), ("table_s4", 1, 144 * 256),
    ("table_s10", 1, 16 * 256),
    ("table_s5", 4, 256), ("table_s6", 4, 256), ("table_s7", 4, 256), ("table_s8", 4, 256), ("table_s9", 4, 4 * 256),
    ("index_mangle", 1, 11), ("initial_session_key", 1, 16), ("static_source_1", 1, 17), ("static_source_2", 1, 47),
    ("default_sap", 1, 276),
)
# fmt: on


def pack(tables: dict[str, list[int]]) -> bytes:
    out = b""
    for name, size, count in LAYOUT:
        values = tables[name]
        if len(values) != count:
            raise ValueError(f"{name}: {len(values)} values, {count} expected")
        out += bytes(values) if size == 1 else struct.pack(f"<{count}I", *values)
    return out


def load() -> dict:
    """Byte tables as bytes, 32-bit ones as tuples of ints."""
    data, at, tables = DATA.read_bytes(), 0, {}
    for name, size, count in LAYOUT:
        chunk = data[at : at + size * count]
        tables[name] = chunk if size == 1 else struct.unpack(f"<{count}I", chunk)
        at += size * count
    if at != len(data):
        raise ValueError(f"{DATA.name} doesn't match its layout")
    return tables
