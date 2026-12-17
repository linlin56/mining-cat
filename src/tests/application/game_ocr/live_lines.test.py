from miningcat.application.game_ocr.live_lines import LiveLines, SteadyText

BOX = [0.1, 0.8, 0.5, 0.1]


def _block(text, box=BOX):
    return {"text": text, "box": box}


def test_a_line_drawn_letter_by_letter_appeared_with_its_first_letters():
    lines = LiveLines()
    ids = []
    for index, text in enumerate(["我們", "我們去圖書", "我們去圖書館吧"]):
        block = _block(text, [0.1, 0.8, 0.1 * (index + 1), 0.1])
        assert lines.update([block], appeared_at=10.0 + index, now=10.5 + index) == []
        ids.append(block["id"])
    assert len(set(ids)) == 1
    assert lines.get(ids[0]).at == 10.0


def test_the_next_line_ends_the_previous_one():
    lines = LiveLines()
    first, second = _block("我們去圖書館吧"), _block("時間不多了")
    lines.update([first], 10.0, 10.2)
    gone = lines.update([second], 15.0, 15.2)
    assert [(line.id, line.end) for line in gone] == [(first["id"], 15.0)]
    assert second["id"] != first["id"]
    assert lines.get(second["id"]).at == 15.0


def test_a_line_that_flickered_is_the_same():
    lines = LiveLines()
    first, again = _block("我們去圖書館吧"), _block("我們去圖書館吧")
    lines.update([first], 10.0, 10.2)
    lines.update([], 11.0, 11.2)
    lines.update([again], 11.5, 11.7)
    assert again["id"] == first["id"]
    assert lines.get(first["id"]).end is None


def test_the_same_text_later_is_another_line():
    lines = LiveLines()
    first, later = _block("好"), _block("好")
    lines.update([first], 10.0, 10.2)
    lines.update([], 11.0, 11.2)
    lines.update([later], 20.0, 20.2)
    assert later["id"] != first["id"]


def test_the_same_text_elsewhere_is_another_line():
    lines = LiveLines()
    blocks = [_block("好"), _block("好", [0.1, 0.1, 0.1, 0.1])]
    lines.update(blocks, 10.0, 10.2)
    assert blocks[0]["id"] != blocks[1]["id"]


def test_a_line_is_settled_once_when_its_text_stops_changing():
    lines = LiveLines()
    lines.update([_block("我們")], 10.0, 10.2, "a")
    lines.update([_block("我們去圖書館吧")], 10.2, 10.9, "b")
    assert lines.settled(12.3) == []
    (line,) = lines.settled(12.5)
    assert (line.text, line.screenshot, line.block["text"]) == ("我們去圖書館吧", "b", "我們去圖書館吧")
    assert lines.settled(13.0) == []


def test_a_line_skipped_before_it_settles_is_told_before_the_next_one():
    lines = LiveLines()
    lines.update([_block("我們去圖書館吧")], 10.0, 10.2, "a")
    lines.update([_block("時間不多了")], 10.6, 10.8, "b")
    assert [line.text for line in lines.settled(11.7)] == ["我們去圖書館吧"]
    assert [line.text for line in lines.settled(12.4)] == ["時間不多了"]


def test_a_line_told_lately_is_not_told_again_until_the_history_is_cleared():
    lines = LiveLines()
    for start, told in ((10.0, 1), (20.0, 0)):
        lines.update([_block("我們去圖書館吧")], start, start, "a")
        assert len(lines.settled(start + 2)) == told
        lines.update([], start + 3, start + 3)
    lines.clear_history()
    lines.update([_block("我們去圖書館吧")], 30.0, 30.0, "a")
    assert len(lines.settled(32.0)) == 1


def test_a_line_still_shown_does_not_come_back_after_clear():
    lines = LiveLines()
    lines.update([_block("我們去圖書館吧")], 10.0, 10.0, "a")
    lines.settled(12.0)
    lines.clear_history()
    lines.update([_block("我們去圖書館吧")], 13.0, 13.0, "a")
    assert lines.settled(15.0) == []


def test_a_line_that_goes_on_after_a_pause_is_told_again_whole():
    lines = LiveLines()
    lines.update([_block("我想…")], 10.0, 10.0, "a")
    (start,) = lines.settled(12.0)
    lines.update([_block("我想…去圖書館")], 12.5, 12.6, "b")
    (whole,) = lines.settled(14.2)
    assert (whole.id, whole.text, whole.at, whole.screenshot) == (start.id, "我想…去圖書館", 10.0, "b")


def test_another_line_in_place_of_one_told_is_told_too():
    lines = LiveLines()
    lines.update([_block("我昨天在圖書館看到他了")], 10.0, 10.0, "a")
    (first,) = lines.settled(12.0)
    lines.update([_block("我昨天在圖書館看到她了")], 15.0, 15.1, "b")
    (second,) = lines.settled(17.0)
    assert (second.id != first.id, second.text, second.at) == (True, "我昨天在圖書館看到她了", 15.0)


def test_a_line_told_whose_numbers_change_is_not_told_again():
    lines = LiveLines()
    first = _block("追上小女孩布蘭奇1161m")
    lines.update([first], 10.0, 10.0, "a")
    lines.settled(12.0)
    again = _block("追上小女孩布蘭奇1163m")
    lines.update([again], 12.5, 12.6, "b")
    assert again["id"] == first["id"]
    assert lines.settled(15.0) == []


def test_a_line_whose_numbers_all_change_is_the_same_line():
    lines = LiveLines()
    first = _block("追上小女孩布蘭奇2000m")
    lines.update([first], 10.0, 10.0, "a")
    lines.settled(12.0)
    again = _block("追上小女孩布蘭奇1998m")
    lines.update([again], 12.5, 12.6, "b")
    assert again["id"] == first["id"]


def test_punctuation_read_again_is_not_another_line():
    lines = LiveLines()
    lines.update([_block("我們去圖書館吧")], 10.0, 10.0, "a")
    lines.settled(12.0)
    lines.update([_block("我們去圖書館吧。")], 12.5, 12.6, "b")
    assert lines.settled(15.0) == []


def test_closing_tells_the_lines_left_once():
    lines = LiveLines()
    block = _block("我們去圖書館吧")
    lines.update([block], 10.0, 10.0, "a")
    gone, told = lines.close(10.5)
    assert [(line.id, line.end) for line in gone] == [(block["id"], 10.5)]
    assert [line.text for line in told] == ["我們去圖書館吧"]
    assert lines.settled(700.0) == []


def _shown(steady, blocks):
    return steady.update(blocks)[0]


def test_a_character_misread_once_is_not_shown():
    steady = SteadyText()
    right = _block("我們去圖書館吧")
    assert _shown(steady, [right]) == [right]
    assert _shown(steady, [_block("我們去圖書館巴")]) == [right]
    assert steady.unsure  # It is to be read again at once.
    again = _block("我們去圖書館吧")
    assert _shown(steady, [again]) == [again]
    assert not steady.unsure


def test_a_short_name_misread_once_is_not_shown():
    steady = SteadyText()
    name = _block("砂糖")
    steady.update([name])
    assert _shown(steady, [_block("砂粗")]) == [name]
    assert _shown(steady, [_block("砂糖")]) == [_block("砂糖")]
    assert _shown(steady, [_block("砂")]) == [_block("砂糖")]


def test_a_text_read_twice_in_a_row_is_shown():
    steady = SteadyText()
    steady.update([_block("他走了嗎")])
    assert _shown(steady, [_block("她走了嗎")])[0]["text"] == "他走了嗎"
    assert _shown(steady, [_block("她走了嗎")])[0]["text"] == "她走了嗎"


def test_a_new_text_read_two_ways_is_shown_all_the_same():
    steady = SteadyText()
    steady.update([_block("我昨天在圖書館看到他了")])
    assert _shown(steady, [_block("我昨天在圖書館看到她了")])[0]["text"] == "我昨天在圖書館看到他了"
    assert _shown(steady, [_block("我昨天在圖書館看到她子")])[0]["text"] == "我昨天在圖書館看到他了"
    assert _shown(steady, [_block("我昨天在圖書舘看到她了")])[0]["text"] == "我昨天在圖書舘看到她了"


def test_a_number_that_changes_is_shown_at_once():
    steady = SteadyText()
    steady.update([_block("追上小女孩布蘭奇1181m")])
    nearer = _block("追上小女孩布蘭奇1179m")
    assert _shown(steady, [nearer]) == [nearer]
    assert not steady.unsure


def test_a_misread_next_to_a_number_that_changes_is_not_shown():
    steady = SteadyText()
    steady.update([_block("追上小女孩布蘭奇1181m")])
    assert _shown(steady, [_block("温上小女孩布蘭奇1179m")])[0]["text"] == "追上小女孩布蘭奇1181m"
    assert _shown(steady, [_block("追上小女孩布園草1177m")])[0]["text"] == "追上小女孩布蘭奇1181m"
    right = _block("追上小女孩布蘭奇1176m")
    assert _shown(steady, [right]) == [right]


def test_a_line_drawn_letter_by_letter_is_shown_at_once():
    steady = SteadyText()
    steady.update([_block("我們去圖書")])
    more = _block("我們去圖書館吧")
    assert _shown(steady, [more]) == [more]


def test_the_next_line_is_shown_at_once():
    steady = SteadyText()
    steady.update([_block("我們去圖書館吧")])
    following = _block("時間不多了")
    assert _shown(steady, [following]) == [following]


def test_a_block_missed_once_stays_in_its_place_but_its_line_is_gone():
    steady = SteadyText()
    line = _block("我們去圖書館吧")
    other = _block("時間不多了", [0.1, 0.1, 0.5, 0.1])
    steady.update([line, other])
    assert steady.update([other]) == ([line, other], [other])
    assert steady.update([other]) == ([other], [other])


def test_a_block_gone_for_good_goes_after_one_reading():
    steady = SteadyText()
    steady.update([_block("我們去圖書館吧")])
    following = _block("時間不多了")
    assert _shown(steady, [following]) == [following]
    assert _shown(steady, []) == [following]  # A line missed once stays until the next reading.
    assert _shown(steady, []) == []
