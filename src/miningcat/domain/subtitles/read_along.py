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

# The next sentence is looked for within this many characters after the last one found, plus the sentences skipped since.
LOOKAHEAD = 300
# This share of a sentence's characters must be in the subtitles where it is roughly found.
FUZZY_MIN_RATIO = 0.6
# A lone matching character is chance, so shorter pieces do not mark where a rough match begins or ends.
FUZZY_MIN_PIECE = 2
# A sentence found anywhere, not just after the last one, must occur only once in the whole audio.
# It must also be at least this long, because a short one like "Yes." is found everywhere.
ANCHOR_MIN_CHARS = 4
# Sentences not found only get the time between their neighbours when it is at most this many times their reading time plus GAP_SLACK_S.
# A longer gap is something else, like a table of contents whose lines are the titles of chapters far apart.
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
    first: int  # This is the position of the sentence's first character in the track's text.
    last: int  # This is the position after its last character.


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
    current_cue = track.cues[cue]
    if length <= 0:
        return current_cue.end if end else current_cue.start
    share = (pos - track.starts[cue]) / length
    return current_cue.start + max(0.0, min(1.0, share)) * (current_cue.end - current_cue.start)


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
    blocks = [block for block in matcher.get_matching_blocks() if block.size >= min(FUZZY_MIN_PIECE, len(needle))]
    if sum(block.size for block in blocks) < FUZZY_MIN_RATIO * len(needle):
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
    for track_index in order:
        count = tracks[track_index].text.count(needle)
        if count > 1 or (count and found):
            return None
        if count:
            at = tracks[track_index].text.find(needle)
            found = _Found(track_index, at, at + len(needle))
    return found


def _span(tracks: list[SubtitleTrack], found: _Found) -> Span:
    track = tracks[found.track]
    return Span(found.track, round(_time(track, found.first, False), 3), round(_time(track, found.last, True), 3))


def _fill_gaps(needles: list[str], spans: list[Span | None]) -> None:
    """The sentences not found between two found in the same track share the time between them, by their length,
    when it's about the time they take to read (the seconds per character of the sentences found)."""
    rates = [
        (span.end - span.start) / len(needle)
        for span, needle in zip(spans, needles)
        if span is not None and needle and span.end > span.start
    ]
    rate = median(rates) if rates else None
    gap_start = 0
    while gap_start < len(spans):
        if spans[gap_start] is not None or not needles[gap_start]:
            gap_start += 1
            continue
        gap_end = gap_start
        while gap_end < len(spans) and spans[gap_end] is None:
            gap_end += 1
        before = next((spans[index] for index in range(gap_start - 1, -1, -1) if spans[index] is not None), None)
        after = spans[gap_end] if gap_end < len(spans) else None
        if before and after and before.track == after.track and after.start >= before.end:
            gap = [index for index in range(gap_start, gap_end) if needles[index]]
            total = sum(len(needles[index]) for index in gap)
            if rate is not None and after.start - before.end > GAP_MAX_RATIO * total * rate + GAP_SLACK_S:
                gap_start = gap_end
                continue
            time = before.end
            for index in gap:
                duration = (after.start - before.end) * len(needles[index]) / total
                spans[index] = Span(before.track, round(time, 3), round(time + duration, 3))
                time += duration
        gap_start = gap_end


def sync(needles: list[str], tracks: list[SubtitleTrack], order: list[int] | None = None) -> list[Span | None]:
    """The time span of each sentence (normalized as the tracks' text, see sentence_search.normalize) in the tracks,
    or None when it can't be told.
    `order`: the tracks where the first sentences are most likely (the one the last chapter ended in first)."""
    order = order if order is not None else list(range(len(tracks)))
    found: list[_Found | None] = [None] * len(needles)
    cursor: tuple[int, int] | None = None
    skipped = 0  # This counts the characters of the sentences not found since the cursor.
    for sentence_index, needle in enumerate(needles):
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
        found[sentence_index] = hit
        cursor = (hit.track, hit.last)
        skipped = 0
    # Sentences still not found are looked for just before the next one found and after the previous one, to keep the order.
    before: list[_Found | None] = []
    last = None
    for result in found:
        before.append(last)
        last = result or last
    after, skipped = None, 0
    for sentence_index in range(len(needles) - 1, -1, -1):
        if found[sentence_index] is None and needles[sentence_index] and after is not None:
            prev = before[sentence_index]
            floor = prev.last if prev is not None and prev.track == after.track else 0
            if prev is not None and prev.track > after.track:
                floor = after.first  # The sentence before is in a later track, so there is no room left.
            found[sentence_index] = _exact_before(
                tracks, after, needles[sentence_index], LOOKAHEAD + skipped, floor
            ) or _fuzzy_before(tracks, after, needles[sentence_index], floor)
            if found[sentence_index] is None:
                skipped += len(needles[sentence_index])
        if found[sentence_index] is not None:
            after, skipped = found[sentence_index], 0
    spans = [None if result is None else _span(tracks, result) for result in found]
    _fill_gaps(needles, spans)
    return spans
