"""The lines of the live text, followed from one reading to the next: when each one appeared and when it went away, to
find its voice in the recording."""
import itertools
import uuid
from dataclasses import dataclass
from difflib import SequenceMatcher

# A line missing this long from the readings (its box flickered...) is still the same one when it comes back.
_GRACE_S = 1.5
# Two readings of a line, or its beginning and more of it (text drawn letter by letter), are at least this alike...
_MIN_RATIO = 0.7
# ...and the second one isn't much shorter.
_MIN_LENGTH_RATIO = 0.6
_KEEP = 200


@dataclass
class LiveLine:
    id: str
    text: str
    box: list[float]
    at: float                  # when it appeared
    seen: float                # when it was last read
    end: float | None = None   # when it was gone


def _same_line(line: LiveLine, text: str, box: list[float]) -> bool:
    ax, ay, aw, ah = line.box
    bx, by, bw, bh = box
    if min(ax + aw, bx + bw) <= max(ax, bx) or min(ay + ah, by + bh) <= max(ay, by):
        return False
    if len(text) < _MIN_LENGTH_RATIO * len(line.text):
        return False
    return SequenceMatcher(None, line.text, text[:len(line.text)], autojunk=False).ratio() >= _MIN_RATIO


class LiveLines:
    def __init__(self):
        run = uuid.uuid4().hex[:8]
        self._ids = (f"live-{run}-{n}" for n in itertools.count(1))
        self._lines: dict[str, LiveLine] = {}

    def get(self, line_id: str) -> LiveLine | None:
        return self._lines.get(line_id)

    def update(self, blocks: list[dict], appeared_at: float, now: float) -> list[LiveLine]:
        """Gives each block of a new reading its line's "id". `appeared_at`: when a text new in it can have appeared at
        the earliest. Returns the lines gone since the last reading."""
        free = {line.id: line for line in self._lines.values() if now - line.seen <= _GRACE_S or line.end is None}
        shown = set()
        for block in blocks:
            line = next((l for l in free.values() if _same_line(l, block["text"], block["box"])), None)
            if line is None:
                line = LiveLine(next(self._ids), block["text"], block["box"], at=appeared_at, seen=now)
                self._lines[line.id] = line
            else:
                del free[line.id]
                line.text, line.box, line.seen, line.end = block["text"], block["box"], now, None
            block["id"] = line.id
            shown.add(line.id)
        gone = [line for line in self._lines.values() if line.end is None and line.id not in shown]
        for line in gone:
            line.end = max(appeared_at, line.at)
            line.seen = now
        while len(self._lines) > _KEEP:
            oldest = next((i for i, l in self._lines.items() if l.end is not None), None)
            if oldest is None:
                break
            del self._lines[oldest]
        return gone
