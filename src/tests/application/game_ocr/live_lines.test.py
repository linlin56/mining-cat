from miningcat.application.game_ocr.live_lines import LiveLines

BOX = [0.1, 0.8, 0.5, 0.1]


def _block(text, box=BOX):
    return {"text": text, "box": box}


def test_a_line_drawn_letter_by_letter_appeared_with_its_first_letters():
    lines = LiveLines()
    ids = []
    for i, text in enumerate(["我們", "我們去圖書", "我們去圖書館吧"]):
        block = _block(text, [0.1, 0.8, 0.1 * (i + 1), 0.1])
        assert lines.update([block], appeared_at=10.0 + i, now=10.5 + i) == []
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
