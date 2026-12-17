"""Reads the cells of an Excel workbook (.xlsx) with the standard library: word lists published as spreadsheets."""

import re
import zipfile
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_COLUMN = re.compile(r"[A-Z]+")


class XlsxError(ValueError):
    pass


def _text(element) -> str:
    return "".join(text_element.text or "" for text_element in element.iter(f"{_NS}t"))


def _column(reference: str) -> int:
    """0 for the cell A1, 1 for B1..."""
    letters = _COLUMN.match(reference)
    index = 0
    for letter in letters.group() if letters else "A":
        index = index * 26 + ord(letter) - ord("A") + 1
    return index - 1


def _sheet_path(archive: zipfile.ZipFile, sheet: int) -> str:
    """The file of the workbook's sheet number `sheet` (0: the first one, in the order of its tabs)."""
    workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
    sheets = list(workbook.iter(f"{_NS}sheet"))
    if sheet >= len(sheets):
        raise XlsxError("This workbook has no such sheet.")
    rel_id = sheets[sheet].get(f"{_REL_NS}id")
    rels = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    for rel in rels:
        if rel.get("Id") == rel_id:
            target = rel.get("Target", "").lstrip("/")
            return target if target.startswith("xl/") else f"xl/{target}"
    raise XlsxError("This workbook's sheet can't be found.")


def rows(path: Path, sheet: int = 0) -> Iterator[list[str]]:
    """The rows of a sheet, as text (numbers as written in the file), empty cells as ""."""
    try:
        with zipfile.ZipFile(path) as archive:
            shared = []
            if "xl/sharedStrings.xml" in archive.namelist():
                with archive.open("xl/sharedStrings.xml") as file:
                    # The file is read as it goes and each string is forgotten once taken, for lists of 160,000 words.
                    for _, element in ElementTree.iterparse(file):
                        if element.tag == f"{_NS}si":
                            shared.append(_text(element))
                            element.clear()
            with archive.open(_sheet_path(archive, sheet)) as file:
                parent = None  # This is sheetData, from which each row is dropped once read.
                for event, element in ElementTree.iterparse(file, events=("start", "end")):
                    if event == "start":
                        if element.tag == f"{_NS}sheetData":
                            parent = element
                        continue
                    if element.tag != f"{_NS}row":
                        continue
                    row: list[str] = []
                    for cell in element.iter(f"{_NS}c"):
                        kind, value = cell.get("t"), cell.find(f"{_NS}v")
                        if kind == "inlineStr":
                            text = _text(cell)
                        elif value is None or value.text is None:
                            text = ""
                        elif kind == "s":
                            text = shared[int(value.text)]
                        else:
                            text = value.text
                        reference = cell.get("r")
                        column = _column(reference) if reference else len(row)
                        if column < len(row):
                            row[column] = text
                        else:
                            row.extend([""] * (column - len(row)))
                            row.append(text)
                    if parent is not None:
                        parent.remove(element)
                    yield row
    except zipfile.BadZipFile, KeyError, IndexError, ValueError, ElementTree.ParseError:
        raise XlsxError("This file isn't a readable Excel workbook (.xlsx).")
