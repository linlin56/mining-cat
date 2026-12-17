"""Timing a subtitle track on another one, of the same video in another language: the lines start at the same
moments (the same people speak), whatever they say. Only the start times are compared.

The timing found maps the track's times to the video's: video = scale × track + offset. The scale corrects a
track made for another frame rate (a 25 fps PAL release against a 23.976 fps Blu-ray)."""

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from statistics import median

# The scales are 1, then the usual frame rate conversions both ways.
SCALES = (1.0, 25 / (24000 / 1001), (24000 / 1001) / 25, 25 / 24, 24 / 25, 24 / (24000 / 1001), (24000 / 1001) / 24)
MAX_OFFSET_S = 600
TOLERANCE_S = 0.25  # Within this, a line starts at the same time as the reference line.
_BIN_S = 0.1
_CANDIDATES = 12  # This many of the most common start differences are tried for each scale.
MIN_MATCHED = 0.3  # Without this share of lines finding their reference line, there is no alignment.


@dataclass(frozen=True)
class Timing:
    offset: float
    scale: float
    matched: int  # This counts the lines that start with a reference line once aligned.
    lines: int


def _matches(reference: list[float], starts: list[float], scale: float, offset: float) -> list[tuple[float, float]]:
    """(line start, reference start) of each line starting within the tolerance of a reference line."""
    pairs = []
    for start in starts:
        moved = scale * start + offset
        insertion = bisect_left(reference, moved)
        near = min(
            (reference[index] for index in (insertion - 1, insertion) if 0 <= index < len(reference)),
            key=lambda reference_start: abs(reference_start - moved),
        )
        if abs(near - moved) <= TOLERANCE_S:
            pairs.append((start, near))
    return pairs


def align(reference: list[float], starts: list[float]) -> Timing | None:
    """The timing of the lines starting at `starts` on the lines starting at `reference`, or None if they don't
    match (another episode, or too few lines alike)."""
    reference = sorted(reference)
    starts = sorted(starts)
    if not reference or not starts:
        return None
    best: tuple[int, float, float] | None = None
    for scale in SCALES:
        # The offset that makes most lines start together is among the most common start differences.
        bins = Counter(
            round((reference_start - scale * start) / _BIN_S)
            for start in starts
            for reference_start in reference
            if abs(reference_start - scale * start) <= MAX_OFFSET_S
        )
        for bin_index, _ in bins.most_common(_CANDIDATES):
            offset = bin_index * _BIN_S
            pairs = _matches(reference, starts, scale, offset)
            if not pairs:
                continue
            # The offset is refined on the lines that match.
            offset = median(reference_start - scale * start for start, reference_start in pairs)
            matched = len(_matches(reference, starts, scale, offset))
            # A scale other than 1 must do clearly better, or its result is chance.
            if best is None or matched > best[0] * (1.0 if scale == 1.0 else 1.1):
                best = (matched, scale, offset)
    if best is None or best[0] < MIN_MATCHED * len(starts):
        return None
    matched, scale, offset = best
    return Timing(round(offset, 3), scale, matched, len(starts))
