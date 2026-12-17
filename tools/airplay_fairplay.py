"""Writes the generated parts of MiningCat's FairPlay port (src/miningcat/infrastructure/capture/airplay/fairplay/) from
UxPlay's lib/playfair (https://github.com/FDH2/UxPlay, GPL-3): tables.bin, its constant tables, and garble.py, the
translation of hand_garble.c's garble().

    python tools/airplay_fairplay.py path/to/UxPlay/lib/playfair

garble() is translated statement by statement onto CInt values (see fairplay/cint.py), which compute as C does: C and
Python give the operators it uses (* / % + - << >> & ^ | ~ and unary -) the same precedence, so each expression is kept
as it is, its integer literals wrapped with lit().
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from miningcat.infrastructure.capture.airplay.fairplay import tables  # noqa: E402

OUT = ROOT / "src/miningcat/infrastructure/capture/airplay/fairplay"
_NUMBER = re.compile(r"0x[0-9a-fA-F]+|\d+")


def c_arrays(source: str, names) -> dict[str, list[int]]:
    found = {}
    for name in names:
        match = re.search(rf"\b{name}((?:\[\d*\])+)\s*=\s*(\{{.*?\}});", source, re.S)
        if match:
            found[name] = [int(number, 0) for number in _NUMBER.findall(match.group(2))]
    return found


def write_tables(playfair: Path) -> None:
    names = [name for name, _size, _count in tables.LAYOUT]
    values = c_arrays((playfair / "omg_hax.h").read_text(), names)
    values.update(c_arrays((playfair / "omg_hax.c").read_text(), names))
    missing = set(names) - set(values)
    if missing:
        sys.exit(f"Not found in omg_hax.h / omg_hax.c: {', '.join(sorted(missing))}")
    tables.DATA.write_bytes(tables.pack(values))
    print(f"{tables.DATA.relative_to(ROOT)}: {tables.DATA.stat().st_size} bytes")


def write_garble(playfair: Path) -> None:
    source = (playfair / "hand_garble.c").read_text()
    body = source[source.index("void garble(") :]
    body = body[body.index("{") + 1 : body.rindex("}")]
    body = re.sub(r"//[^\n]*", "", body)
    body = re.sub(r"printf\([^;]*\);", "", body)
    statement_re = re.compile(r"^(\w+(?:\[[^=]*\])?)\s*([-+^|&*]?)=\s*(.+)$", re.S)

    def python(text: str) -> str:
        return re.sub(r"\b(0x[0-9a-fA-F]+|\d+)\b", lambda match_found: f"lit({match_found.group(1)})", text)

    lines = []
    for statement in body.split(";"):
        statement = " ".join(statement.split())
        if not statement or statement.startswith("unsigned int"):
            continue
        match = statement_re.match(statement)
        if match is None:
            sys.exit(f"Can't translate: {statement}")
        target, op, expression = match.groups()
        if "[" in target:
            name, index = target[: target.index("[")], target[target.index("[") + 1 : -1]
            target = f"{name}[{python(index)}]"
        value = f"{target} {op} ({python(expression)})" if op else f"({python(expression)})"
        lines.append(f"    {target} = {value}" if "[" in target else f"    {target} = unsigned({value})")
    header = [
        '"""garble() of UxPlay\'s lib/playfair/hand_garble.c (GPL-3), translated by tools/airplay_fairplay.py: don\'t',
        'edit, run it again."""',
        "from miningcat.infrastructure.capture.airplay.fairplay.cint import (",
        "    lit, rol8, rol8x, unsigned, weird_rol8, weird_rol32, weird_ror8,",
        ")",
        "",
        "",
        "def garble(buffer0, buffer1, buffer2, buffer3, buffer4):  # noqa: C901",
    ]
    path = OUT / "garble.py"
    path.write_text("\n".join(header + lines) + "\n")
    print(f"{path.relative_to(ROOT)}: {len(lines)} statements")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    write_tables(Path(sys.argv[1]))
    write_garble(Path(sys.argv[1]))
