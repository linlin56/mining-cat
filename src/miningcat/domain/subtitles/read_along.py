"""Reading a book along with its audio: where each sentence of a chapter is in the subtitles of the book's audio.

The audio reads the book from start to end, so the sentences are looked for in order, each one just after the last
one found.
A sentence is found as it is (the subtitles of a book read by a voice, or aligned on its audiobook), else roughly
(subtitles transcribed by Whisper).
Its times are those of the characters it covers, a subtitle's time shared out between its characters: a subtitle may
hold several sentences of the book, and a sentence may stretch over several subtitles.
A sentence before the first one found (a chapter's short title, too common to be looked for anywhere) is looked for
just before the sentence that follows it.
The sentences still not found get the time between their neighbours."""

from bisect import bisect_right
from dataclasses import dataclass
from difflib import SequenceMatcher
from statistics import median

from miningcat.domain.subtitles.sentence_search import SubtitleTrack

# Characters after the last sentence found where the next one is looked for (plus the sentences skipped since).
LOOKAHEAD = 300
# Share of a sentence's characters that must be in the subtitles where it's roughly found.
FUZZY_MIN_RATIO = 0.6
# Matching pieces shorter than this don't mark where a rough match begins or ends (a lone character is chance).
FUZZY_MIN_PIECE = 2
# A sentence found anywhere (not just after the last one) must occur only once in the whole audio...
# ...and be at least this long: a short one ("Yes.") is found everywhere.
ANCHOR_MIN_CHARS = 4
# The sentences not found get the time between their neighbours only when it's about what they take to read: at most
# this many times as long, plus GAP_SLACK_S (else what's between their neighbours isn't them: a table of contents
# whose lines are the titles of chapters far apart).
GAP_MAX_RATIO = 3
GAP_SLACK_S = 3.0


@dataclass(frozen=True)
class Span:
    track: int
    start: float
    end: float


@dataclass(frozen=True)
class _Found:
    track: int
    first: int  # position of the sentence's first character in the track's text
    last: int  # position after its last character


def _cue_at(track: SubtitleTrack, pos: int) -> int:
    """The cue holding the character at `pos` (cues without any character are skipped)."""
    return max(0, bisect_right(track.starts, pos) - 1)


def _cue_length(track: SubtitleTrack, cue: int) -> int:
    end = track.starts[cue + 1] if cue + 1 < len(track.starts) else len(track.text)
    return end - track.starts[cue]


def _time(track: SubtitleTrack, pos: int, end: bool) -> float:
    """When the character at `pos` begins to be read, or (end) when the one before `pos` has been read."""
    cue = _cue_at(track, pos - 1 if end else pos)
    length = _cue_length(track, cue)
    c = track.cues[cue]
    if length <= 0:
        return c.end if end else c.start
    share = (pos - track.starts[cue]) / length
    return c.start + max(0.0, min(1.0, share)) * (c.end - c.start)


def _exact_after(tracks: list[SubtitleTrack], cursor: tuple[int, int], needle: str, reach: int) -> _Found | None:
    """The sentence just after the cursor, in its track or at the start of the next one."""
    track, pos = cursor
    text = tracks[track].text
    at = text.find(needle, pos, pos + reach + len(needle))
    if at >= 0:
        return _Found(track, at, at + len(needle))
    left = len(text) - pos
    if left < reach and track + 1 < len(tracks):
        nxt = tracks[track + 1].text
        at = nxt.find(needle, 0, reach - left + len(needle))
        if at >= 0:
            return _Found(track + 1, at, at + len(needle))
    return None


def _fuzzy_after(tracks: list[SubtitleTrack], cursor: tuple[int, int], needle: str) -> _Found | None:
    """The sentence roughly just after the cursor: most of its characters, in order."""
    track, pos = cursor
    return _fuzzy_in(track, pos, tracks[track].text[pos : pos + 2 * len(needle) + 8], needle)


def _fuzzy_in(track: int, pos: int, window: str, needle: str) -> _Found | None:
    """Most of the sentence's characters, in order, in the window of a track's text beginning at `pos`."""
    if not window:
        return None
    matcher = SequenceMatcher(None, needle, window, autojunk=False)
    if matcher.real_quick_ratio() * (len(needle) + len(window)) / 2 < FUZZY_MIN_RATIO * len(needle):
        return None
    blocks = [b for b in matcher.get_matching_blocks() if b.size >= min(FUZZY_MIN_PIECE, len(needle))]
    if sum(b.size for b in blocks) < FUZZY_MIN_RATIO * len(needle):
        return None
    return _Found(track, pos + blocks[0].b, pos + blocks[-1].b + blocks[-1].size)


def _exact_before(tracks: list[SubtitleTrack], found: _Found, needle: str, reach: int, floor: int) -> _Found | None:
    """The sentence just before one found, in the same track, after `floor` (the end of the sentence found before)."""
    text = tracks[found.track].text
    at = text.rfind(needle, max(floor, found.first - reach - len(needle)), found.first)
    return _Found(found.track, at, at + len(needle)) if at >= 0 else None


def _fuzzy_before(tracks: list[SubtitleTrack], found: _Found, needle: str, floor: int) -> _Found | None:
    """The sentence roughly just before one found, after `floor`."""
    start = max(floor, found.first - 2 * len(needle) - 8)
    window = tracks[found.track].text[start : found.first]
    return _fuzzy_in(found.track, start, window, needle)


def _anchor(tracks: list[SubtitleTrack], needle: str, order: list[int]) -> _Found | None:
    """The sentence anywhere in the audio, when it can't be mistaken: long enough, and there only once."""
    if len(needle) < ANCHOR_MIN_CHARS:
        return None
    found = None
    for t in order:
        count = tracks[t].text.count(needle)
        if count > 1 or (count and found):
            return None
        if count:
            at = tracks[t].text.find(needle)
            found = _Found(t, at, at + len(needle))
    return found


def _span(tracks: list[SubtitleTrack], found: _Found) -> Span:
    track = tracks[found.track]
    return Span(found.track, round(_time(track, found.first, False), 3), round(_time(track, found.last, True), 3))


def _fill_gaps(needles: list[str], spans: list[Span | None]) -> None:
    """The sentences not found between two found in the same track share the time between them, by their length,
    when it's about the time they take to read (the seconds per character of the sentences found)."""
    rates = [(s.end - s.start) / len(n) for s, n in zip(spans, needles) if s is not None and n and s.end > s.start]
    rate = median(rates) if rates else None
    i = 0
    while i < len(spans):
        if spans[i] is not None or not needles[i]:
            i += 1
            continue
        j = i
        while j < len(spans) and spans[j] is None:
            j += 1
        before = next((spans[k] for k in range(i - 1, -1, -1) if spans[k] is not None), None)
        after = spans[j] if j < len(spans) else None
        if before and after and before.track == after.track and after.start >= before.end:
            gap = [k for k in range(i, j) if needles[k]]
            total = sum(len(needles[k]) for k in gap)
            if rate is not None and after.start - before.end > GAP_MAX_RATIO * total * rate + GAP_SLACK_S:
                i = j
                continue
            t = before.end
            for k in gap:
                d = (after.start - before.end) * len(needles[k]) / total
                spans[k] = Span(before.track, round(t, 3), round(t + d, 3))
                t += d
        i = j


def sync(needles: list[str], tracks: list[SubtitleTrack], order: list[int] | None = None) -> list[Span | None]:
    """The time span of each sentence (normalized as the tracks' text, see sentence_search.normalize) in the tracks,
    or None when it can't be told.
    `order`: the tracks where the first sentences are most likely (the one the last chapter ended in first)."""
    order = order if order is not None else list(range(len(tracks)))
    found: list[_Found | None] = [None] * len(needles)
    cursor: tuple[int, int] | None = None
    skipped = 0  # characters of the sentences not found since the cursor
    for i, needle in enumerate(needles):
        if not needle:
            continue
        hit = None
        if cursor is not None:
            hit = _exact_after(tracks, cursor, needle, LOOKAHEAD + skipped) or _fuzzy_after(tracks, cursor, needle)
        if hit is None:
            hit = _anchor(tracks, needle, order)
        if hit is None:
            skipped += len(needle)
            continue
        found[i] = hit
        cursor = (hit.track, hit.last)
        skipped = 0
    # the sentences still not found, just before the next one found (and after the one found before them: the
    # sentences stay in order)
    before: list[_Found | None] = []
    last = None
    for f in found:
        before.append(last)
        last = f or last
    after, skipped = None, 0
    for i in range(len(needles) - 1, -1, -1):
        if found[i] is None and needles[i] and after is not None:
            prev = before[i]
            floor = prev.last if prev is not None and prev.track == after.track else 0
            if prev is not None and prev.track > after.track:
                floor = after.first  # nowhere: the one before is in a later track
            found[i] = _exact_before(tracks, after, needles[i], LOOKAHEAD + skipped, floor) or _fuzzy_before(
                tracks, after, needles[i], floor
            )
            if found[i] is None:
                skipped += len(needles[i])
        if found[i] is not None:
            after, skipped = found[i], 0
    spans = [None if f is None else _span(tracks, f) for f in found]
    _fill_gaps(needles, spans)
    return spans
