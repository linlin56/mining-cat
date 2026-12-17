"""The lines of the live text, followed from one reading to the next: when each one appeared and when it went away, to
find its voice in the recording."""

import itertools
import uuid
from collections import deque
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

# A line missing this long from the readings (its box flickered...) is still the same one when it comes back.
_GRACE_S = 1.5
# Two readings of a line, or its beginning and more of it (text drawn letter by letter), are at least this alike...
_MIN_RATIO = 0.7
# ...and the second one isn't much shorter.
_MIN_LENGTH_RATIO = 0.6
_KEEP = 200
# A text read differently this many times in a row is shown all the same (the last one): it changed, the OCR can't agree.
_MAX_WAITS = 2
# A line goes in the history once its text stays the same this long, so that it is no longer being drawn.
# This is longer than the time between two readings of a quiet area (game_page/live.py), so its final punctuation gets read.
_SETTLED_S = 1.5
# ...or once it's gone for this long, if it was skipped before: sooner, for the lines to stay in order.
_GONE_S = 0.8
# One of the last lines told that comes back, after a scroll or a reopened page, is not told again.
# Only the very same text counts, because two real lines can differ by one character (他 / 她).
# A shown line whose numbers alone change, like a distance or a counter, is the same line (_same_line).
_RECENT = 30


@dataclass
class LiveLine:
    id: str
    text: str
    box: list[float]
    at: float  # This is when it appeared.
    seen: float  # This is when it was last read.
    end: float | None = None  # This is when it was gone.
    changed: float = 0.0  # This is when its text last changed.
    block: dict | None = None  # The block is kept as last read, with its screenshot, until it is told.
    screenshot: object = None
    told: bool = False  # The line is in the history with this text.


def _letters(text: str) -> str:
    return "".join(character for character in text if character.isalnum()) or text


def _words(text: str) -> str:
    """Its letters without its digits: a line in the history whose numbers change (a distance, a counter...) is still the same one."""
    return "".join(character for character in _letters(text) if not character.isdigit())


def _grown(old: str, new: str) -> bool:
    """Whether `new` is `old` and more of it."""
    old, new = _letters(old), _letters(new)
    return len(new) > len(old) and new.startswith(old)


def _overlap(first: list[float], second: list[float]) -> bool:
    ax, ay, aw, ah = first
    bx, by, bw, bh = second
    return min(ax + aw, bx + bw) > max(ax, bx) and min(ay + ah, by + bh) > max(ay, by)


def _same_line(line: LiveLine, text: str, box: list[float]) -> bool:
    if not _overlap(line.box, box):
        return False
    if _words(text) == _words(line.text):
        return True  # Only its numbers changed.
    # In the history already: other letters are another line in its place, not the line still being drawn.
    if line.told and not _grown(line.text, text):
        return False
    if len(text) < _MIN_LENGTH_RATIO * len(line.text):
        return False
    return SequenceMatcher(None, line.text, text[: len(line.text)], autojunk=False).ratio() >= _MIN_RATIO


class LiveLines:
    def __init__(self):
        run = uuid.uuid4().hex[:8]
        self._ids = (f"live-{run}-{number}" for number in itertools.count(1))
        self._lines: dict[str, LiveLine] = {}
        self._recent: deque[str] = deque(maxlen=_RECENT)

    def get(self, line_id: str) -> LiveLine | None:
        return self._lines.get(line_id)

    def update(self, blocks: list[dict], appeared_at: float, now: float, screenshot=None) -> list[LiveLine]:
        """Gives each block of a new reading its line's "id". `appeared_at`: when a text new in it can have appeared at
        the earliest. Returns the lines gone since the last reading."""
        free = {line.id: line for line in self._lines.values() if now - line.seen <= _GRACE_S or line.end is None}
        shown = set()
        for block in blocks:
            line = next(
                (live_line for live_line in free.values() if _same_line(live_line, block["text"], block["box"])), None
            )
            if line is None:
                line = LiveLine(next(self._ids), block["text"], block["box"], at=appeared_at, seen=now, changed=now)
                self._lines[line.id] = line
            else:
                del free[line.id]
                if line.text != block["text"]:
                    line.changed = now
                    if line.told and _words(line.text) != _words(block["text"]):
                        line.told = False  # The line went on after a pause, so its whole entry is told again.
                line.text, line.box, line.seen, line.end = block["text"], block["box"], now, None
            block["id"] = line.id
            if not line.told and (line.block is None or line.changed == now):
                line.block, line.screenshot = block, screenshot
            shown.add(line.id)
        gone = [line for line in self._lines.values() if line.end is None and line.id not in shown]
        for line in gone:
            line.end = max(appeared_at, line.at)
            line.seen = now
        while len(self._lines) > _KEEP:
            oldest = next((line_id for line_id, live_line in self._lines.items() if live_line.end is not None), None)
            if oldest is None:
                break
            del self._lines[oldest]
        return gone

    def settled(self, now: float) -> list[LiveLine]:
        """Copies of the lines to add to the history, or to replace in it (same id): whole, or gone, and not told yet.
        They're told from then on."""
        return self._tell(
            [
                line
                for line in self._lines.values()
                if ((now - line.changed >= _SETTLED_S) if line.end is None else (now - line.seen >= _GONE_S))
            ]
        )

    def close(self, now: float) -> tuple[list[LiveLine], list[LiveLine]]:
        """Nothing is read any more: (the lines gone, those of them to add to the history)."""
        gone = [line for line in self._lines.values() if line.end is None]
        for line in gone:
            line.end = line.seen = now
        told = self._tell(list(self._lines.values()))
        for line in gone:
            line.seen = float("-inf")  # The next reading starts over, whenever it is.
        return gone, told

    def _tell(self, lines: list[LiveLine]) -> list[LiveLine]:
        told = []
        for line in lines:
            if line.told or line.block is None:
                continue
            line.told = True
            if line.text not in self._recent:
                self._recent.append(line.text)
                told.append(replace(line))
            line.block = line.screenshot = None
        return told

    def clear_history(self) -> None:
        """The history was cleared: its lines can go in it again when they come back (not those still shown, which
        would come back at once)."""
        self._recent.clear()


@dataclass
class _Shown:
    block: dict
    pending: str | None = None  # Another text read once in its place is only shown if it is read again.
    missed: bool = False  # The line is missing from the last reading.
    waits: int = 0  # This counts the readings in a row whose text was not shown.


class SteadyText:
    """The blocks to show, steadier than the readings: a slip of the OCR (a character misread, a block missed) in one reading isn't shown, nor followed as a line.
    A text close to the one shown in its place replaces it only when the next reading agrees, unless it's that text and more of it (drawn letter by letter), or only its numbers changed (a distance, a counter).
    A text read differently each time (the game's image moves behind it) is shown at the third reading in a row that differs from the one shown.
    A block missing from one reading is shown until the next one, unless a new text took its place.
    Another text in its place (the next line) is shown at once."""

    def __init__(self):
        self._shown: list[_Shown] = []

    @property
    def unsure(self) -> bool:
        """Whether a text read once waits for the next reading: it's best read again at once."""
        return any(shown_line.pending is not None or shown_line.missed for shown_line in self._shown)

    def update(self, blocks: list[dict]) -> tuple[list[dict], list[dict]]:
        """(the blocks to show, those to follow as lines): a block missed is shown, but gone as a line, when it went."""
        free = list(self._shown)
        shown = []
        for block in blocks:
            match = next((shown_line for shown_line in free if _slip(shown_line.block, block)), None)
            if match is None:
                shown.append(_Shown(block))
                continue
            free.remove(match)
            text, old = block["text"], match.block["text"]
            confirmed = match.pending is not None and _words(match.pending) == _words(text)
            if _words(text) == _words(old) or _grown(old, text) or confirmed or match.waits >= _MAX_WAITS:
                shown.append(_Shown(block))
            else:
                shown.append(_Shown(match.block, pending=text, waits=match.waits + 1))
        followed = [shown_line.block for shown_line in shown]
        # The same blocks in the same order are the same text, which would be sent to the page again for nothing.
        for missing in free:
            if not missing.missed and not any(
                _overlap(missing.block["box"], shown_line.block["box"]) for shown_line in shown
            ):
                shown.insert(min(self._shown.index(missing), len(shown)), _Shown(missing.block, missed=True))
        self._shown = shown
        return [shown_line.block for shown_line in shown], followed


def _close(first: str, second: str) -> bool:
    """Whether two texts are alike: mostly the same characters, or only one character apart (a short name: 砂糖 / 砂粗)."""
    matcher = SequenceMatcher(None, first, second, autojunk=False)
    if matcher.ratio() >= _MIN_RATIO:
        return True
    same = sum(block.size for block in matcher.get_matching_blocks())
    return same > 0 and max(len(first), len(second)) - same <= 1


def _slip(shown: dict, block: dict) -> bool:
    """Whether `block` can be `shown` read again, misread or not: in its place, with a text close to it."""
    return _overlap(shown["box"], block["box"]) and _close(_words(shown["text"]), _words(block["text"]))
