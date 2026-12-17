"""Subtitle segments from the readings of sampled frames: a line lasts while the frames read the same text."""

from collections import Counter

from miningcat.domain.ocr.text_similarity import TEXT_SIMILARITY_THRESHOLD, is_near_duplicate, text_similarity
from miningcat.domain.subtitles.segment import Segment

# A line is only closed after this many consecutive blank frames.
EMPTY_FRAME_TOLERANCE = 2

# OCR makes mistakes on poor frames, so adjacent segments this many character edits apart are still the same line.
NEAR_DUPLICATE_MAX_EDITS = 1

# Near duplicates may differ by up to this share of the anchor text's length.
CLUSTER_EDIT_RATIO = 0.3

# Two segments without any gap are almost always one line caught mid-transition, since a real change rarely has no blank frame.
CLUSTER_EDIT_RATIO_CONTIGUOUS = 0.5
# Segments closer than this are contiguous, which absorbs floating-point errors in the timestamps.
_CONTIGUOUS_EPSILON = 1e-6

# A brief OCR dropout can leave a gap inside one line, and a full second bridges it without merging distinct lines.
DEFAULT_MAX_MERGE_GAP = 1.0


# The frame records are (timestamp, text) pairs in increasing order, with a blank text when no subtitle was read.
def build_segments(frame_records: list[tuple[float, str]], frame_duration: float = 1.0) -> list[Segment]:
    segments: list[Segment] = []
    active_start: float | None = None
    active_text = ""
    active_last_seen = 0.0
    empty_count = 0

    def close_active() -> None:
        segments.append(Segment(0, active_start, active_last_seen + frame_duration, active_text))

    for timestamp, raw_text in frame_records:
        text = (raw_text or "").strip()

        if not text:
            if active_start is not None:
                empty_count += 1
                if empty_count >= EMPTY_FRAME_TOLERANCE:
                    close_active()
                    active_start = None
                    active_text = ""
                    empty_count = 0
            continue

        if active_start is None:
            active_start = timestamp
            active_text = text
            active_last_seen = timestamp
            empty_count = 0
        elif text_similarity(active_text, text) >= TEXT_SIMILARITY_THRESHOLD:
            active_last_seen = timestamp
            if len(text) > len(active_text):
                active_text = text
            empty_count = 0
        else:
            close_active()
            active_start = timestamp
            active_text = text
            active_last_seen = timestamp
            empty_count = 0

    if active_start is not None:
        close_active()

    return segments


def _cluster_max_edits(anchor_text: str, max_edits: int, is_contiguous: bool) -> int:
    ratio = CLUSTER_EDIT_RATIO_CONTIGUOUS if is_contiguous else CLUSTER_EDIT_RATIO
    return max(max_edits, round(len(anchor_text) * ratio))


# A multi-line subtitle sometimes loses one of its lines for a frame, which a whole-text comparison would see as a big change.
# Each line of the shorter reading only has to match some line of the longer one, which also tolerates swapped lines.
def lines_are_near_duplicate(anchor_text: str, candidate_text: str, max_edits: int, is_contiguous: bool) -> bool:
    anchor_lines = anchor_text.split("\n")
    candidate_lines = candidate_text.split("\n")
    shorter, longer = (
        (anchor_lines, candidate_lines)
        if len(anchor_lines) <= len(candidate_lines)
        else (candidate_lines, anchor_lines)
    )
    if all(
        any(is_near_duplicate(line, other, _cluster_max_edits(line, max_edits, is_contiguous)) for other in longer)
        for line in shorter
    ):
        return True
    # The OCR sometimes reads the lines of a subtitle run together as one line, in either order.
    if len(shorter) == 1:
        joined = "".join(longer)
        allowed = _cluster_max_edits(joined, max_edits, is_contiguous)
        if is_near_duplicate(joined, shorter[0], allowed):
            return True
        joined_reversed = "".join(reversed(longer))
        if is_near_duplicate(joined_reversed, shorter[0], allowed):
            return True
    return False


# OCR misreads are scattered at random, so a vote at each position finds the right line even when no reading is fully right.
# On a tie, the character of the first reading wins.
def _consensus_line(texts: list[str]) -> str:
    if len(texts) == 1:
        return texts[0]
    common_length, _ = Counter(len(text) for text in texts).most_common(1)[0]
    candidates = [text for text in texts if len(text) == common_length]
    return "".join(
        Counter(candidate[position] for candidate in candidates).most_common(1)[0][0]
        for position in range(common_length)
    )


# Readings of several lines vote line by line, among those with the most common number of lines.
def _consensus_text(texts: list[str]) -> str:
    if len(texts) == 1:
        return texts[0]
    lines_per_text = [text.split("\n") for text in texts]
    common_line_count, _ = Counter(len(lines) for lines in lines_per_text).most_common(1)[0]
    candidates = [lines for lines in lines_per_text if len(lines) == common_line_count]
    return "\n".join(
        _consensus_line([lines[line_index] for lines in candidates]) for line_index in range(common_line_count)
    )


# OCR problems can split one subtitle into several segments, which are merged back once all segments are built.
def merge_near_duplicates(
    segments: list[Segment],
    max_edits: int = NEAR_DUPLICATE_MAX_EDITS,
    max_gap: float = DEFAULT_MAX_MERGE_GAP,
) -> list[Segment]:
    if not segments:
        return []

    clusters: list[list[Segment]] = [[segments[0]]]
    for seg in segments[1:]:
        cluster = clusters[-1]
        anchor = cluster[0]
        gap = seg.start - cluster[-1].end
        is_contiguous = gap <= _CONTIGUOUS_EPSILON
        if gap <= max_gap and lines_are_near_duplicate(anchor.text, seg.text, max_edits, is_contiguous):
            cluster.append(seg)
        else:
            clusters.append([seg])

    merged = []
    for cluster in clusters:
        if len(cluster) == 1:
            merged.append(cluster[0])
        else:
            text = _consensus_text([seg.text for seg in cluster])
            merged.append(Segment(cluster[0].index, cluster[0].start, cluster[-1].end, text))
    return merged
