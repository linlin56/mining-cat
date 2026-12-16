"""Writes a Yomitan dictionary zip, for the sources converted before they are imported (word_lists.py, unihan.py)."""

import json
import zipfile
from pathlib import Path

BANK_SIZE = 10_000


def write(target: Path, index: dict, bank: str, rows: list) -> None:
    """Writes index.json and the rows in banks of BANK_SIZE (`bank`: term_meta_bank, kanji_bank...)."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.json", json.dumps(index, ensure_ascii=False))
        for start in range(0, len(rows), BANK_SIZE):
            chunk = rows[start : start + BANK_SIZE]
            archive.writestr(f"{bank}_{start // BANK_SIZE + 1}.json", json.dumps(chunk, ensure_ascii=False))
