from miningcat.domain.subtitles.read_along import Span, sync
from miningcat.domain.subtitles.sentence_search import normalize, track_of
from miningcat.domain.subtitles.srt import Cue


def track(*cues):
    return track_of([Cue(start, end, text) for start, end, text in cues], "zh")


def needles(*sentences):
    return [normalize(sentence, "zh") for sentence in sentences]


def test_a_book_read_by_a_voice_one_subtitle_per_sentence():
    subtitles = track((0.0, 2.0, "第一章"), (2.2, 5.0, "他說話很快。"), (5.2, 8.0, "我們都聽不懂。"))
    assert sync(needles("第一章", "他說話很快。", "我們都聽不懂。"), [subtitles]) == [
        Span(0, 0.0, 2.0),
        Span(0, 2.2, 5.0),
        Span(0, 5.2, 8.0),
    ]


def test_a_subtitle_holding_two_sentences_is_shared_by_their_length():
    subtitles = track((10.0, 16.0, "今天天氣很好。我們去夜市吧！"))
    spans = sync(needles("今天天氣很好。", "我們去夜市吧！"), [subtitles])
    # Each has 6 characters, since punctuation doesn't count.
    assert spans == [Span(0, 10.0, 13.0), Span(0, 13.0, 16.0)]


def test_a_sentence_over_several_subtitles():
    subtitles = track((0.0, 2.5, "他說話很快，"), (2.5, 4.0, "我們都聽不懂。"), (4.0, 7.25, "今天天氣很好。"))
    assert sync(needles("他說話很快，我們都聽不懂。", "今天天氣很好。"), [subtitles]) == [
        Span(0, 0.0, 4.0),
        Span(0, 4.0, 7.25),
    ]


def test_a_transcription_a_little_different_from_the_book():
    subtitles = track((0.0, 3.0, "I went to a market yesterday."), (3.0, 5.0, "It was very busy."))
    spans = sync([normalize("I went to the market yesterday."), normalize("It was very busy.")], [subtitles])
    assert spans[0].track == 0 and spans[0].start == 0.0 and 2.5 < spans[0].end <= 3.0
    assert spans[1] == Span(0, 3.0, 5.0)


def test_sentences_not_in_the_audio_share_the_time_between_their_neighbours():
    subtitles = track((0.0, 2.0, "他說話很快。"), (6.0, 8.0, "今天天氣很好。"))
    spans = sync(needles("他說話很快。", "完全不一樣的話", "另一句", "今天天氣很好。"), [subtitles])
    assert spans[0] == Span(0, 0.0, 2.0) and spans[3] == Span(0, 6.0, 8.0)
    # The 4 seconds are shared out between 7 and 3 characters.
    assert spans[1] == Span(0, 2.0, 4.8) and spans[2] == Span(0, 4.8, 6.0)


def test_sentences_not_in_the_audio_far_apart_get_no_time():
    # In a table of contents, the lines are the titles of chapters minutes apart.
    subtitles = track(
        (0.0, 2.0, "第一話貓貓。"),
        *[(2.0 + index, 3.0 + index, f"第{index}句很長的句子在這裡。") for index in range(1, 200)],
        (300.0, 302.0, "第二話兩位嬪妃。"),
    )
    spans = sync(needles("第一話貓貓。", "十七話園遊會", "第二話兩位嬪妃。"), [subtitles])
    assert spans[0] == Span(0, 0.0, 2.0) and spans[2] == Span(0, 300.0, 302.0)
    assert spans[1] is None


def test_the_reading_goes_on_into_the_next_track():
    first = track((0.0, 2.0, "第一章的最後一句話。"))
    second = track((0.0, 3.0, "第二章開始了。"), (3.0, 5.0, "好。"))
    assert sync(needles("第一章的最後一句話。", "第二章開始了。", "好。"), [first, second]) == [
        Span(0, 0.0, 2.0),
        Span(1, 0.0, 3.0),
        Span(1, 3.0, 5.0),
    ]


def test_a_chapter_is_found_anywhere_by_a_sentence_there_only_once():
    first = track((0.0, 2.0, "好。"), (2.0, 4.0, "很久很久以前。"))
    second = track((0.0, 2.0, "好。"), (2.0, 5.0, "有一個小女孩住在山上。"), (5.0, 6.0, "好。"))
    # Since "好" is everywhere, only the sentence after it tells where the chapter is, and the reading goes on from there.
    spans = sync(needles("好。", "有一個小女孩住在山上。", "好。"), [first, second], order=[0, 1])
    assert spans == [Span(1, 0.0, 2.0), Span(1, 2.0, 5.0), Span(1, 5.0, 6.0)]
    assert sync(needles("好。"), [first, second]) == [None]


def test_a_short_title_before_the_first_sentence_found():
    subtitles = track((0.0, 1.0, "序"), (1.0, 4.0, "很久很久以前，"), (4.0, 6.0, "有一座山。"))
    assert sync(needles("序", "很久很久以前，有一座山。"), [subtitles]) == [Span(0, 0.0, 1.0), Span(0, 1.0, 6.0)]


def test_sentences_with_nothing_to_read_are_passed_over():
    subtitles = track((0.0, 2.0, "他說話很快。"))
    assert sync(["", *needles("他說話很快。"), ""], [subtitles]) == [None, Span(0, 0.0, 2.0), None]


def test_a_sentence_not_found_stays_between_its_neighbours():
    # The audio only has "好的。" before the sentence that precedes it in the book, so it's not taken from there.
    subtitles = track(
        (0.0, 1.0, "好的。"), (1.0, 4.0, "他說話很快。"), (4.0, 6.0, "今天下雨了。"), (6.0, 9.0, "我們都聽不懂。")
    )
    spans = sync(needles("他說話很快。", "好的。", "我們都聽不懂。"), [subtitles])
    assert spans[0] == Span(0, 1.0, 4.0) and spans[2] == Span(0, 6.0, 9.0)
    assert spans[1] is None or 4.0 <= spans[1].start <= spans[1].end <= 6.0
