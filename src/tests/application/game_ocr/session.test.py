from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from miningcat.application.game_ocr import session as game_session
from miningcat.application.game_ocr.session import ChangeDetector, GameOcrSession, crop_areas, crop_region, join_lines
from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.domain.languages import Language
from miningcat.infrastructure.capture import CaptureBackend, CaptureError


class FakeBackend(CaptureBackend):
    window_label = ""

    def __init__(self, frame: Image.Image):
        self.frame = frame
        self.closed = False
        self.restored_with = None

    def grab_frame(self):
        return self.frame

    def restore(self, state):
        self.restored_with = state

    @property
    def state(self):
        return {"token": "new"}

    def close(self):
        self.closed = True


class FakeEngine:
    def __init__(self, text="你好世界"):
        self.text = text
        self.calls = []

    def read_text(self, image, drop_narrow_lines=True):
        self.calls.append((image.size, drop_narrow_lines))
        return self.text


def _settings(**overrides) -> GameOcrSettings:
    values = dict(
        backend="macos",
        backend_state={"id": 1, "owner": "Game"},
        window_label="Game",
        screenshot_region=(0.0, 0.0, 1.0, 1.0),
        text_region=(0.0, 0.5, 1.0, 0.5),
    )
    values.update(overrides)
    return GameOcrSettings(**values)


def _session(frame=None, engine=None, language=Language.MANDARIN_TW, **kwargs) -> GameOcrSession:
    frame = frame or Image.new("RGB", (200, 100), "black")
    return GameOcrSession(FakeBackend(frame), _settings(), language, engine=engine or FakeEngine(), **kwargs)


# These tests cover the crops.
def test_crop_region_none_is_whole_image():
    image = Image.new("RGB", (200, 100))
    assert crop_region(image, None).size == (200, 100)


def test_crop_areas_text_area_is_relative_to_screenshot_area():
    frame = Image.new("RGB", (400, 200))
    screenshot, text = crop_areas(frame, (0.5, 0.0, 0.5, 1.0), (0.0, 0.5, 1.0, 0.5))
    assert screenshot.size == (200, 200)
    assert text.size == (200, 100)


# These tests cover join_lines.
@pytest.mark.parametrize(
    "language, expected",
    [
        (Language.MANDARIN_TW, "今天天氣很好我們去散步"),
        (Language.JAPANESE, "今天天氣很好我們去散步"),
        (Language.FRENCH, "今天天氣很好 我們去散步"),
        (Language.KOREAN, "今天天氣很好 我們去散步"),
    ],
)
def test_join_lines_depends_on_language(language, expected):
    assert join_lines("今天天氣很好\n 我們去散步 \n\n", language) == expected


# These tests cover ChangeDetector.
def _solid(color):
    return Image.new("RGB", (64, 32), color)


def test_change_detector_waits_for_a_stable_area_then_reads_once():
    detector = ChangeDetector()
    assert detector.should_read(_solid("white")) is False  # This is the first poll.
    assert detector.should_read(_solid("white")) is True  # The image is stable, so it is read.
    assert detector.should_read(_solid("white")) is False  # It was already read.


def test_change_detector_skips_while_text_is_still_drawing():
    detector = ChangeDetector()
    detector.should_read(_solid("white"))
    detector.should_read(_solid("white"))
    assert detector.should_read(_solid("black")) is False  # It changed, so it waits.
    assert detector.should_read(_solid("gray")) is False  # It is still changing.
    assert detector.should_read(_solid("gray")) is True  # It settled on new text.


def test_change_detector_tells_when_the_text_it_reads_appeared():
    times = iter([10.0, 11.0, 12.0, 13.0, 14.0])
    detector = ChangeDetector(clock=lambda: next(times))
    detector.should_read(_solid("white"))  # At 10, this is the first poll.
    assert detector.should_read(_solid("white")) is True  # This poll is at 11.
    assert detector.changed_at == 10.0
    assert detector.should_read(_solid("black")) is False  # At 12, the new text appeared since the poll at 11.
    assert detector.should_read(_solid("gray")) is False  # At 13, it is still drawing.
    assert detector.should_read(_solid("gray")) is True  # This poll is at 14.
    assert detector.changed_at == 11.0


# These tests cover GameOcrSession.read.
def test_read_keeps_every_line_and_joins_them():
    engine = FakeEngine("第一行\n第二行")
    assert _session(engine=engine).read(Image.new("RGB", (10, 10))) == "第一行第二行"
    assert engine.calls == [((10, 10), False)]


def test_read_can_keep_line_breaks():
    assert (
        _session(engine=FakeEngine("第一行\n第二行"), join=False).read(Image.new("RGB", (10, 10))) == "第一行\n第二行"
    )


def test_read_rejects_text_not_in_the_language_script():
    assert _session(engine=FakeEngine("|||")).read(Image.new("RGB", (10, 10))) == ""


def test_read_converts_chinese_script():
    text = _session(engine=FakeEngine("這是測試"), convert_target="s").read(Image.new("RGB", (10, 10)))
    assert text == "这是测试"


def test_convert_target_ignored_for_non_chinese_language():
    text = _session(engine=FakeEngine("Bonjour"), language=Language.FRENCH, convert_target="s").read(
        Image.new("RGB", (10, 10))
    )
    assert text == "Bonjour"


# These tests cover GameOcrSession.capture.
def test_capture_force_reads_immediately():
    result, reason = _session().capture(force=True)
    assert reason == ""
    assert result.text == "你好世界"
    assert result.screenshot.size == (200, 100)
    assert result.ms >= 0


def test_capture_auto_skips_until_area_is_stable():
    session = _session()
    assert session.capture() == (None, "text area unchanged")
    result, _ = session.capture()
    assert result.text == "你好世界"


def test_capture_skips_empty_text():
    assert _session(engine=FakeEngine("")).capture(force=True) == (None, "no text detected")


def test_capture_skips_repeated_text_until_forgotten():
    session = _session()
    session.capture(force=True)
    assert session.capture(force=True) == (None, "same text as the previous capture")
    session.forget_last_text()
    assert session.capture(force=True)[0] is not None


def _continuous_session(engine):
    session = _session(engine=engine)
    session._detector.should_read = lambda _crop: True  # Every poll sees a changed, settled text area.
    return session


@pytest.mark.parametrize(
    "first, again",
    [
        ("今天天氣很好我們一起去散步", "今天天氣很好我們一起去散歩"),  # One character is OCR jitter.
        ("她說\n今天天氣很好我們一起去散步", "今天天氣很好我們一起去散步"),  # A line dropped out.
        ("今天天氣很好\n我們一起去散步", "今天天氣很好我們一起去散步"),  # The lines read run together.
        ("今天天氣很好\n我們一起去散步", "我們一起去散步\n今天天氣很好"),  # The lines are swapped.
    ],
)
def test_continuous_capture_skips_near_duplicate_readings(first, again):
    engine = FakeEngine(first)
    session = _continuous_session(engine)
    assert session.capture()[0] is not None
    engine.text = again
    assert session.capture() == (None, "same text as the previous capture")


def test_continuous_capture_pushes_a_different_line():
    engine = FakeEngine("今天天氣很好我們一起去散步")
    session = _continuous_session(engine)
    session.capture()
    engine.text = "明天見"
    assert session.capture()[0].text == "明天見"


def test_key_capture_only_skips_exact_repeats():
    engine = FakeEngine("好的")
    session = _session(engine=engine)
    session.capture(force=True)
    assert session.capture(force=True)[1] == "same text as the previous capture"
    engine.text = "好吧"  # It is close, but asked for with the key, so it is a real new line.
    assert session.capture(force=True)[0].text == "好吧"


def test_repeats_are_compared_before_conversion_and_joining():
    engine = FakeEngine("這是\n測試")
    session = _session(engine=engine, convert_target="s")
    assert session.capture(force=True)[0].text == "这是测试"
    assert session.capture(force=True)[1] == "same text as the previous capture"


def test_session_builds_ocr_engine_for_language_by_default():
    with patch("miningcat.infrastructure.ocr.engine.OcrEngine") as engine_cls:
        GameOcrSession(FakeBackend(Image.new("RGB", (1, 1))), _settings(), Language.JAPANESE)
    engine_cls.assert_called_once_with(Language.JAPANESE, preferred="auto")


# These tests cover open_saved_window.
def test_open_saved_window_restores_and_saves_new_state():
    backend = FakeBackend(Image.new("RGB", (1, 1)))
    settings = _settings()
    save = MagicMock()
    with (
        patch.object(game_session.capture, "backend_info", return_value=MagicMock(id="macos")),
        patch.object(game_session.capture, "create_backend", return_value=backend),
    ):
        assert game_session.open_saved_window(settings, save=save) is backend
    assert backend.restored_with == {"id": 1, "owner": "Game"}
    assert settings.backend_state == {"token": "new"}
    assert settings.window_label == "Game"  # FakeBackend has no label, so the saved one is kept.
    save.assert_called_once_with(settings)


def test_open_saved_window_updates_label_of_retitled_window():
    class RetitledBackend(FakeBackend):
        window_label = "Game - New title"

    backend = RetitledBackend(Image.new("RGB", (1, 1)))
    settings = _settings()
    with (
        patch.object(game_session.capture, "backend_info", return_value=MagicMock(id="macos")),
        patch.object(game_session.capture, "create_backend", return_value=backend),
    ):
        game_session.open_saved_window(settings, save=MagicMock())
    assert settings.window_label == "Game - New title"


def test_open_saved_window_rejects_settings_from_another_backend():
    with patch.object(game_session.capture, "backend_info", return_value=MagicMock(id="linux_wayland")):
        with pytest.raises(CaptureError, match="select the game window first"):
            game_session.open_saved_window(_settings(), save=MagicMock())


def test_open_saved_window_rejects_missing_window():
    with pytest.raises(CaptureError):
        game_session.open_saved_window(GameOcrSettings(), save=MagicMock())


def test_open_saved_window_closes_backend_when_restore_fails():
    backend = FakeBackend(Image.new("RGB", (1, 1)))
    backend.restore = MagicMock(side_effect=CaptureError("gone"))
    save = MagicMock()
    with (
        patch.object(game_session.capture, "backend_info", return_value=MagicMock(id="macos")),
        patch.object(game_session.capture, "create_backend", return_value=backend),
    ):
        with pytest.raises(CaptureError, match="gone"):
            game_session.open_saved_window(_settings(), save=save)
    assert backend.closed
    save.assert_not_called()


class LinesEngine:
    def __init__(self, lines):
        self.lines = lines

    def read_lines(self, _image):
        return self.lines


def test_read_blocks_places_the_text_in_the_screenshot():
    session = _session(
        engine=LinesEngine([("你好", 20.0, 10.0, 40.0, 20.0)])
    )  # The text area is the bottom half of 200 x 100.
    assert session.read_blocks(Image.new("RGB", (200, 100)))[0]["box"] == [0.1, 0.6, 0.2, 0.2]


def test_read_blocks_drops_text_of_another_script():
    assert (
        _session(engine=LinesEngine([("HP 100", 0.0, 0.0, 40.0, 10.0)])).read_blocks(Image.new("RGB", (200, 100))) == []
    )


_CUT_WORD = [("我的头", 0.0, 0.0, 60.0, 20.0), ("发很长", 0.0, 22.0, 60.0, 20.0)]


def _blocks(session):
    return session.read_blocks(Image.new("RGB", (200, 100)))


def _texts(blocks):
    return [line["text"] for block in blocks for line in block["lines"]]


def test_convert_blocks_converts_a_word_cut_by_the_end_of_a_line():
    session = _session(engine=LinesEngine(_CUT_WORD))
    blocks = _blocks(session)
    converted = session.convert_blocks(blocks, "traditional")
    assert _texts(converted) == ["我的頭", "髮很長"]
    assert converted[0]["text"] == "我的頭髮很長"
    assert all(line["converted"] for line in converted[0]["lines"])
    assert _texts(blocks) == ["我的头", "发很长"]  # The reading is kept for the other pages.
    assert session.convert_blocks(blocks, None) == blocks


def test_convert_blocks_marks_only_the_lines_it_changed():
    session = _session(engine=LinesEngine([("你好", 0.0, 0.0, 40.0, 20.0), ("头发", 0.0, 22.0, 40.0, 20.0)]))
    lines = session.convert_blocks(_blocks(session), "traditional")[0]["lines"]
    assert [line["converted"] for line in lines] == [False, True]


def test_convert_blocks_to_simplified():
    session = _session(engine=LinesEngine([("頭髮", 0.0, 0.0, 40.0, 20.0)]))
    assert _texts(session.convert_blocks(_blocks(session), "simplified")) == ["头发"]


def test_chinese_target_is_the_captures():
    assert _session().chinese_target is None
    assert _session(convert_target="s").chinese_target == "simplified"
    assert _session(language=Language.MANDARIN_CN, convert_target="t").chinese_target == "traditional"
    assert not _session(language=Language.JAPANESE).is_chinese


def test_other_languages_are_not_converted():
    session = _session(engine=LinesEngine([("学校", 0.0, 0.0, 40.0, 20.0)]), language=Language.JAPANESE)
    blocks = _blocks(session)
    assert "bg" not in blocks[0]["lines"][0]
    assert session.convert_blocks(blocks, "traditional") == blocks


def test_text_boxes_are_in_the_text_crop():
    session = _session(engine=LinesEngine([("你好", 20.0, 10.0, 40.0, 20.0)]))
    assert session.text_boxes(_blocks(session), Image.new("RGB", (200, 100))) == [(0, 0, 100, 40)]


class FakeFolder(FakeBackend):
    takes_shots = True

    def __init__(self, shots):
        super().__init__(shots[0] if shots else Image.new("RGB", (1, 1)))
        self.shots = list(shots)

    def next_shot(self):
        if not self.shots:
            return None
        self.frame = self.shots.pop(0)
        return self.frame


def _folder_session(shots, engine, **kwargs):
    return GameOcrSession(FakeFolder(shots), _settings(), Language.MANDARIN_TW, engine=engine, **kwargs)


def test_each_screenshot_of_a_folder_is_read_once_as_it_arrives():
    engine = FakeEngine("你好")
    session = _folder_session([Image.new("RGB", (200, 100))] * 2, engine)
    assert session.takes_shots
    result, reason = session.capture()
    assert (result.text, reason) == ("你好", "")
    engine.text = "再見"
    assert session.capture()[0].text == "再見"  # Without change detection, each one is read.
    assert session.capture() == (None, game_session.NO_NEW_SHOT)


def test_a_screenshot_with_the_same_text_as_the_last_is_skipped():
    session = _folder_session([Image.new("RGB", (200, 100))] * 2, FakeEngine("你好"))
    session.capture()
    assert session.capture() == (None, "same text as the previous capture")


def test_the_capture_key_reads_the_last_screenshot_again():
    session = _folder_session([Image.new("RGB", (200, 100))], FakeEngine("你好"))
    session.capture()
    session.forget_last_text()
    assert session.capture(force=True)[0].text == "你好"


def test_the_names_of_the_game_are_replaced_in_the_captures():
    settings = _settings(replacements={"小美": "她", "Alex": "妳"})
    session = GameOcrSession(
        FakeBackend(Image.new("RGB", (200, 100))),
        settings,
        Language.MANDARIN_TW,
        engine=FakeEngine("小美：\nAlex，早安！"),
    )
    assert session.capture(force=True)[0].text == "她：妳，早安！"


def test_the_names_are_replaced_whether_written_before_or_after_the_conversion():
    settings = _settings(replacements={"張偉": "他"})
    session = GameOcrSession(
        FakeBackend(Image.new("RGB", (200, 100))),
        settings,
        Language.MANDARIN_TW,
        convert_target="s",
        engine=FakeEngine("張偉來了"),
    )
    # The name is in the game's characters.
    assert session.capture(force=True)[0].text == "他来了"
    # The name can also be in the converted characters.
    settings.replacements = {"张伟": "他"}
    session.forget_last_text()
    assert session.capture(force=True)[0].text == "他来了"


def test_the_names_are_replaced_in_the_live_text():
    engine = LinesEngine([("小美你好", 0.0, 0.0, 80.0, 20.0), ("小美", 0.0, 22.0, 40.0, 20.0)])
    session = GameOcrSession(
        FakeBackend(Image.new("RGB", (200, 100))),
        _settings(replacements={"小美": "她"}),
        Language.MANDARIN_TW,
        engine=engine,
    )
    blocks = session.convert_blocks(_blocks(session), None)
    assert _texts(blocks) == ["她你好", "她"]
    assert blocks[0]["text"] == "她你好她"


def test_the_names_of_the_live_text_are_replaced_in_the_game_characters_too():
    session = GameOcrSession(
        FakeBackend(Image.new("RGB", (200, 100))),
        _settings(replacements={"張偉": "他"}),
        Language.MANDARIN_TW,
        engine=LinesEngine([("張偉來了", 0.0, 0.0, 80.0, 20.0)]),
    )
    assert _texts(session.convert_blocks(_blocks(session), "simplified")) == ["他来了"]
