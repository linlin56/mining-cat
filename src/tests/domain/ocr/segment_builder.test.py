from miningcat.domain.ocr.segment_builder import (
    _consensus_text,
    build_segments,
    lines_are_near_duplicate,
    merge_near_duplicates,
)
from miningcat.domain.subtitles.segment import Segment


def test_continuous_line_becomes_one_segment():
    frame_records = [(0.0, "hello"), (1.0, "hello"), (2.0, "hello")]
    segs = build_segments(frame_records)
    assert len(segs) == 1
    assert segs[0].start == 0.0
    assert segs[0].end == 3.0
    assert segs[0].text == "hello"


def test_single_blank_frame_does_not_fragment_line():
    frame_records = [(0.0, "hello"), (1.0, ""), (2.0, "hello")]
    segs = build_segments(frame_records)
    assert len(segs) == 1
    assert segs[0].start == 0.0
    assert segs[0].end == 3.0


def test_two_consecutive_blank_frames_close_the_line():
    frame_records = [(0.0, "hello"), (1.0, ""), (2.0, ""), (3.0, "hello")]
    segs = build_segments(frame_records)
    assert len(segs) == 2
    assert segs[0].start == 0.0
    assert segs[0].end == 1.0  # The end is the last detection plus frame_duration, not stretched through the blanks.
    assert segs[1].start == 3.0


def test_fuzzy_merge_keeps_longest_text_variant():
    frame_records = [(0.0, "Bonjour tout le mond"), (1.0, "Bonjour tout le monde")]
    segs = build_segments(frame_records)
    assert len(segs) == 1
    assert segs[0].text == "Bonjour tout le monde"


def test_dissimilar_text_starts_a_new_line():
    frame_records = [(0.0, "first line"), (1.0, "completely different text")]
    segs = build_segments(frame_records)
    assert len(segs) == 2
    assert segs[0].text == "first line"
    assert segs[1].text == "completely different text"


def test_trailing_open_line_is_flushed_at_end():
    frame_records = [(0.0, "hello"), (1.0, "hello")]
    segs = build_segments(frame_records)
    assert len(segs) == 1
    assert segs[0].end == 2.0


def test_no_frames_produces_no_segments():
    assert build_segments([]) == []


def test_all_blank_frames_produce_no_segments():
    assert build_segments([(0.0, ""), (1.0, ""), (2.0, "")]) == []


def test_custom_frame_duration_extends_segment_end():
    frame_records = [(0.0, "hello"), (0.5, "hello")]
    segs = build_segments(frame_records, frame_duration=0.5)
    assert segs[0].end == 1.0


# These tests cover merge_near_duplicates.
def test_merge_near_duplicates_reproduces_reported_bug():
    # In this real case, 我可以明白 was read as 我可以明口, with 白 misread as 口.
    # The build_segments function split it into two touching segments with no gap.
    segs = [
        Segment(1, 18 * 60 + 5, 18 * 60 + 6, "我可以明白"),
        Segment(2, 18 * 60 + 6, 18 * 60 + 6.5, "我可以明口"),
    ]
    merged = merge_near_duplicates(segs)
    assert len(merged) == 1
    assert merged[0].text == "我可以明白"  # It keeps the first, earlier reading.
    assert merged[0].start == 18 * 60 + 5
    assert merged[0].end == 18 * 60 + 6.5


def test_merge_near_duplicates_chains_three_in_a_row():
    segs = [
        Segment(1, 0.0, 1.0, "hello world"),
        Segment(2, 1.0, 2.0, "hallo world"),
        Segment(3, 2.0, 3.0, "hellp world"),
    ]
    merged = merge_near_duplicates(segs)
    assert len(merged) == 1
    assert merged[0].text == "hello world"
    assert merged[0].end == 3.0


def test_merge_near_duplicates_leaves_dissimilar_segments_alone():
    segs = [
        Segment(1, 0.0, 1.0, "first line"),
        Segment(2, 1.0, 2.0, "completely different text"),
    ]
    merged = merge_near_duplicates(segs)
    assert len(merged) == 2


def test_merge_near_duplicates_does_not_merge_across_a_real_gap():
    # The same text separated by a real gap, as when the line disappeared and reappeared, must not be merged.
    segs = [
        Segment(1, 0.0, 1.0, "hello"),
        Segment(2, 3.0, 4.0, "hello"),
    ]
    merged = merge_near_duplicates(segs, max_gap=0.0)
    assert len(merged) == 2


def test_merge_near_duplicates_respects_max_gap_tolerance():
    segs = [
        Segment(1, 0.0, 1.0, "hello"),
        Segment(2, 1.4, 2.0, "hallo"),
    ]
    assert len(merge_near_duplicates(segs, max_gap=0.5)) == 1
    assert len(merge_near_duplicates(segs, max_gap=0.1)) == 2


def test_merge_near_duplicates_empty_list():
    assert merge_near_duplicates([]) == []


def test_merge_near_duplicates_single_segment():
    segs = [Segment(1, 0.0, 1.0, "hello")]
    merged = merge_near_duplicates(segs)
    assert len(merged) == 1
    assert merged[0].text == "hello"


# These tests cover _consensus_text.
def test_consensus_text_single_reading_returned_as_is():
    assert _consensus_text(["hello"]) == "hello"


def test_consensus_text_picks_majority_character_per_position():
    # Scattered errors at different positions -> the correct char wins at each.
    assert _consensus_text(["hello", "hallo", "hellp", "hxllo"]) == "hello"


def test_consensus_text_breaks_ties_toward_first_reading():
    assert _consensus_text(["我可以明白", "我可以明口"]) == "我可以明白"


def test_consensus_text_ignores_minority_length_outliers():
    # "hell" (missing a char) is a length outlier and shouldn't affect voting.
    assert _consensus_text(["hello", "hello", "hallo", "hell"]) == "hello"


# These tests cover the clustering and consensus voting of merge_near_duplicates on longer noisy runs.
def test_merge_near_duplicates_recovers_correct_text_from_scattered_noise():
    # This simulates a higher-fps run, with many noisy OCR reads of the same line.
    texts = [
        "電腦終端機沒有人的時候",
        "電脶終端機沒有人的時候",
        "電腦終端横沒有人的時候",
        "铝腦終端機沒有人的時候",
        "電腦終端機沒有人的哮候",
        "電腦終端機没有人的時候",
        "電腦終端機沒有人的時候",
    ]
    segs = [Segment(index, index * 0.125, (index + 1) * 0.125, text) for index, text in enumerate(texts)]
    merged = merge_near_duplicates(segs, max_gap=0.125)
    assert len(merged) == 1
    assert merged[0].text == "電腦終端機沒有人的時候"
    assert merged[0].start == 0.0
    assert merged[0].end == len(texts) * 0.125


def test_merge_near_duplicates_cluster_scales_tolerance_with_length():
    # The texts "hello world" and "hallo wxrld" differ by 2 characters, more than the base max_edits of 1.
    # That stays within the scaled cluster tolerance for an 11-character line, using the regular ratio.
    segs = [
        Segment(1, 0.0, 0.5, "hello world"),
        Segment(2, 0.7, 1.0, "hallo wxrld"),
    ]
    merged = merge_near_duplicates(segs, max_gap=0.2)
    assert len(merged) == 1


def test_merge_near_duplicates_contiguous_pair_gets_higher_tolerance():
    # In this real case, the two segments touch exactly and differ by 4 of 11 characters, about 36%.
    # That is too much for the regular 30% cluster ratio, but within the contiguous 50% one.
    segs = [
        Segment(1, 0.0, 1.0, "芚腦纲上到底有沒有花8"),
        Segment(2, 1.0, 1.5, "電腦網上到成有沒有花？"),
    ]
    merged = merge_near_duplicates(segs, max_gap=0.125)
    assert len(merged) == 1


def test_merge_near_duplicates_same_diff_with_a_gap_is_not_merged():
    # This has the same 36% difference as the contiguous case above, but with a small nonzero gap.
    # A gap is weaker evidence that the line didn't change, so the stricter regular ratio applies and it is not merged.
    segs = [
        Segment(1, 0.0, 1.0, "芚腦纲上到底有沒有花8"),
        Segment(2, 1.1, 1.5, "電腦網上到成有沒有花？"),
    ]
    merged = merge_near_duplicates(segs, max_gap=0.125)
    assert len(merged) == 2


def test_merge_near_duplicates_contiguous_recovers_despite_dissimilar_middle():
    # The first and third readings are identical, while the middle one differs enough to split a pairwise comparison into two groups.
    # The contiguous tolerance keeps all three in one cluster, and voting recovers the majority reading.
    segs = [
        Segment(1, 0.0, 1.375, "例是有一些關於查的傳用"),
        Segment(2, 1.375, 3.375, "倒是有一些關於官的傅聞"),
        Segment(3, 3.375, 4.125, "例是有一些關於查的傳用"),
    ]
    merged = merge_near_duplicates(segs, max_gap=0.125)
    assert len(merged) == 1
    assert merged[0].text == "例是有一些關於查的傳用"


def test_merge_near_duplicates_default_max_gap_bridges_a_brief_ocr_dropout():
    # A 0.5 s gap, an OCR dropout rather than a line change, separates two readings one character apart.
    # The default max_gap of 1 second bridges it without an explicit override.
    segs = [
        Segment(51, 6 * 60 + 6.000, 6 * 60 + 6.250, "其實我在前些哮候"),
        Segment(52, 6 * 60 + 6.750, 6 * 60 + 7.500, "其實我在前些時候"),
    ]
    merged = merge_near_duplicates(segs)
    assert len(merged) == 1
    assert merged[0].start == 6 * 60 + 6.000
    assert merged[0].end == 6 * 60 + 7.500


def test_merge_near_duplicates_default_max_gap_is_one_second():
    from miningcat.domain.ocr.segment_builder import DEFAULT_MAX_MERGE_GAP

    assert DEFAULT_MAX_MERGE_GAP == 1.0


# These tests cover the multi-line comparison of lines_are_near_duplicate.
def test_lines_are_near_duplicate_reduces_to_single_line_comparison():
    assert lines_are_near_duplicate("hello", "hallo", max_edits=1, is_contiguous=False) is True
    assert lines_are_near_duplicate("hello", "xyz", max_edits=1, is_contiguous=False) is False


def test_lines_are_near_duplicate_tolerates_a_missing_line():
    # Real case from Layer8_ocr.srt: second line dropped out entirely for a frame.
    anchor = "會對電膦綱絡造成\n非带大的报街"
    candidate = "會對電膦綱絡造成"  # The second line is missing from this frame.
    assert lines_are_near_duplicate(anchor, candidate, max_edits=1, is_contiguous=True) is True


def test_lines_are_near_duplicate_tolerates_the_other_line_missing():
    # Same as above but the FIRST line is the one missing this time.
    anchor = "會對電膦綱絡造成\n非带大的报街"
    candidate = "非常大的报街"  # The first line is missing, and the second one is noisy.
    assert lines_are_near_duplicate(anchor, candidate, max_edits=1, is_contiguous=True) is True


def test_lines_are_near_duplicate_false_when_no_line_matches():
    anchor = "會對電膦綱絡造成\n非带大的报街"
    candidate = "completely unrelated content here"
    assert lines_are_near_duplicate(anchor, candidate, max_edits=1, is_contiguous=True) is False


def test_lines_are_near_duplicate_tolerates_swapped_line_order():
    assert lines_are_near_duplicate("不會的\n不是", "不是\n不會的", max_edits=1, is_contiguous=True) is True


# These tests cover the multi-line clustering and reconstruction of merge_near_duplicates.
def test_merge_near_duplicates_recovers_multiline_subtitle_with_dropped_lines():
    # In this two-line subtitle, one line or the other drops out for some frames.
    # It used to stay split into 5 entries, since the whole text was compared as one string.
    segs = [
        Segment(74, 9 * 60 + 38.250, 9 * 60 + 39.000, "會對電膦綱絡造成\n非带大的报街"),
        Segment(75, 9 * 60 + 39.000, 9 * 60 + 39.125, "會對芚膦綱絳造成"),
        Segment(76, 9 * 60 + 39.125, 9 * 60 + 41.375, "會對電膦綱絡造成\n非常大的損等"),
        Segment(77, 9 * 60 + 41.375, 9 * 60 + 41.500, "非常大的报街"),
        Segment(78, 9 * 60 + 41.500, 9 * 60 + 42.750, "會對電膦綱絡造成\n非常大的損安"),
    ]
    merged = merge_near_duplicates(segs)
    assert len(merged) == 1
    assert merged[0].start == 9 * 60 + 38.250
    assert merged[0].end == 9 * 60 + 42.750
    lines = merged[0].text.split("\n")
    assert len(lines) == 2
    assert lines[0] == "會對電膦綱絡造成"


def test_consensus_text_multiline_votes_per_line_independently():
    texts = [
        "line one\nline two",
        "line onx\nline two",
        "line one\nlino two",
    ]
    assert _consensus_text(texts) == "line one\nline two"


# These tests cover the joined-lines fallback of lines_are_near_duplicate, for lines the OCR runs together.
def test_lines_are_near_duplicate_matches_joined_lines_same_order():
    anchor = "line one\nline two"
    candidate = "line oneline two"  # Both lines are read together, with no break.
    assert lines_are_near_duplicate(anchor, candidate, max_edits=1, is_contiguous=True) is True


def test_lines_are_near_duplicate_matches_joined_lines_reversed_order():
    # The two lines are read in reverse order and joined into a single line in the same frame.
    anchor = "直在然視我\n思不到你"
    candidate = "思不到你一直在然視我"  # The lines are reversed and joined, with one stray character.
    assert lines_are_near_duplicate(anchor, candidate, max_edits=1, is_contiguous=True) is True


def test_lines_are_near_duplicate_rejects_unrelated_single_line():
    anchor = "line one\nline two"
    candidate = "completely unrelated content here"
    assert lines_are_near_duplicate(anchor, candidate, max_edits=1, is_contiguous=True) is False


def test_merge_near_duplicates_recovers_multiline_subtitle_with_joined_and_reordered_reading():
    # In this two-line subtitle, the middle reading joins both lines, reversed and with no line break.
    # It used to stay split into 3 entries.
    segs = [
        Segment(136, 15 * 60 + 43.125, 15 * 60 + 44.250, "直在然視我\n思不到你"),
        Segment(137, 15 * 60 + 44.250, 15 * 60 + 44.500, "思不到你一直在然視我"),
        Segment(138, 15 * 60 + 44.500, 15 * 60 + 45.625, "思不到你\n宜在盈視我"),
    ]
    merged = merge_near_duplicates(segs)
    assert len(merged) == 1
    assert merged[0].start == 15 * 60 + 43.125
    assert merged[0].end == 15 * 60 + 45.625
