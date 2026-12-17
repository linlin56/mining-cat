from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from miningcat.domain.languages import Language
from miningcat.infrastructure.ocr import engine


# Each test starts without a Screen AI engine kept from another test, and without asking the real Mac for its languages.
@pytest.fixture(autouse=True)
def _fresh_engines():
    with patch.object(engine, "_screen_ai", None), patch.object(engine, "_apple_languages", lambda: None):
        yield


def _fake_line(text, width=0.8, center_y=0.5, center_x=0.5, height=0.05):
    return SimpleNamespace(
        text=text, bounding_box=SimpleNamespace(width=width, center_y=center_y, center_x=center_x, height=height)
    )


def _fake_ocr_result(*lines):
    # Plain strings get default bounding boxes, while fake lines from _fake_line set a custom width or position.
    wrapped = [line if hasattr(line, "bounding_box") else _fake_line(line) for line in lines]
    return SimpleNamespace(paragraphs=[SimpleNamespace(lines=wrapped)])


# These tests cover _flatten_text.
def test_flatten_text_joins_lines_across_paragraphs():
    result = SimpleNamespace(
        paragraphs=[
            SimpleNamespace(lines=[_fake_line("line one", center_y=0.4), _fake_line("line two", center_y=0.6)]),
            SimpleNamespace(lines=[_fake_line("line three", center_y=0.8)]),
        ]
    )
    assert engine._flatten_text(result) == "line one\nline two\nline three"


def test_flatten_text_no_lines_returns_empty_string():
    result = _fake_ocr_result()
    assert engine._flatten_text(result) == ""


def test_flatten_text_drops_narrow_lines_relative_to_widest():
    # A wide, centered subtitle line alongside a narrow staff-credit-like column.
    result = _fake_ocr_result(_fake_line("dialogue subtitle line", width=0.8), _fake_line("原田", width=0.15))
    assert engine._flatten_text(result) == "dialogue subtitle line"


def test_flatten_text_keeps_comparably_wide_wrapped_lines_sorted_top_to_bottom():
    # A subtitle wrapped across two comparably-wide lines should be kept, in reading order.
    result = _fake_ocr_result(
        _fake_line("second wrapped line", width=0.75, center_y=0.7),
        _fake_line("first wrapped line", width=0.8, center_y=0.5),
    )
    assert engine._flatten_text(result) == "first wrapped line\nsecond wrapped line"


def test_flatten_text_joins_the_pieces_of_a_row():
    # RapidOCR cuts "今天天氣很好，我們去公園吧。" at its comma, the right piece a little higher: once a narrow line.
    result = _fake_ocr_result(
        _fake_line("我們去公園吧。", width=0.3, center_x=0.6, center_y=0.49),
        _fake_line("今天天氣很好", width=0.3, center_x=0.25, center_y=0.5),
        _fake_line("Hello", width=0.1, center_x=0.1, center_y=0.8),
        _fake_line("world", width=0.1, center_x=0.25, center_y=0.8),
    )
    assert engine._flatten_text(result, drop_narrow_lines=False) == "今天天氣很好我們去公園吧。\nHello world"


def test_flatten_text_keeps_vertical_columns_apart():
    result = _fake_ocr_result(
        _fake_line("右", width=0.05, height=0.6, center_x=0.8), _fake_line("左", width=0.05, height=0.6, center_x=0.2)
    )
    assert sorted(engine._flatten_text(result, drop_narrow_lines=False).split("\n")) == ["右", "左"]


def test_flatten_text_skips_none_lines():
    result = _fake_ocr_result("hello", None)
    assert engine._flatten_text(result) == "hello"


# These tests cover the engines _build_impl tries, in order.
def _installed(*names):
    """engine_installed for a computer having only `names`."""
    return lambda name: name in names


def test_build_impl_uses_apple_vision_on_darwin():
    mock_apple_vision_cls = MagicMock(return_value=MagicMock(available=True))
    fake_module = MagicMock(AppleVision=mock_apple_vision_cls)

    with (
        patch.object(engine.sys, "platform", "darwin"),
        patch.object(engine, "engine_installed", _installed("avision", "screenai", "easyocr")),
        patch.object(engine, "_ensure_owocr_objc_global"),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        impl = engine._build_impl("fr-FR", "fr")

    mock_apple_vision_cls.assert_called_once_with(language="fr-FR", config={"language_correction": True})
    assert impl is mock_apple_vision_cls.return_value


def test_build_impl_falls_back_to_the_next_engine_when_apple_vision_unavailable():
    mock_apple_vision_cls = MagicMock(return_value=MagicMock(available=False))
    mock_easyocr_cls = MagicMock(return_value=MagicMock(available=True))
    fake_module = MagicMock(AppleVision=mock_apple_vision_cls, EasyOCR=mock_easyocr_cls)

    with (
        patch.object(engine.sys, "platform", "darwin"),
        patch.object(engine, "engine_installed", _installed("avision", "easyocr")),
        patch.object(engine, "_ensure_owocr_objc_global"),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        impl = engine._build_impl("fr-FR", "fr")

    mock_easyocr_cls.assert_called_once_with(config={}, language="fr")
    assert impl is mock_easyocr_cls.return_value


def test_build_impl_skips_apple_engines_for_a_language_apple_cant_read():
    fake_module = MagicMock()
    fake_module.ChromeScreenAI.return_value = MagicMock(available=True)
    with (
        patch.object(engine.sys, "platform", "darwin"),
        patch.object(engine, "engine_installed", _installed("avision", "screenai", "easyocr")),
        patch.object(engine, "_apple_languages", lambda: frozenset({"en", "fr", "zh"})),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        impl = engine._build_impl("cs-CZ", "cs")

    fake_module.AppleVision.assert_not_called()
    assert impl is fake_module.ChromeScreenAI.return_value


def test_chrome_screen_ai_starts_once_per_process():
    fake_module = MagicMock()
    fake_module.ChromeScreenAI.return_value = MagicMock(available=True)
    with (
        patch.object(engine.sys, "platform", "darwin"),
        patch.object(engine, "engine_installed", _installed("screenai")),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        first = engine._build_impl("cs-CZ", "cs")
        second = engine._build_impl("pl-PL", "pl")

    assert first is second
    fake_module.ChromeScreenAI.assert_called_once_with()


def test_apple_engines_compare_languages_without_the_region():
    with patch.object(engine.sys, "platform", "darwin"):
        with patch.object(engine, "_apple_languages", lambda: frozenset({"en", "pt", "vi", "zh", "yue"})):
            assert engine._apple_reads("en-GB") and engine._apple_reads("pt-PT") and engine._apple_reads("zh-Hant")
            assert engine._apple_reads("yue-Hant")
            assert not engine._apple_reads("pl-PL")
        assert engine._apple_reads("pl-PL")  # This is when the Mac can't tell its languages.


def test_apple_vision_chosen_by_hand_is_kept_for_any_language():
    with patch.object(engine.sys, "platform", "darwin"):
        auto = engine._chain(engine.AUTO, vertical=True, latin=False, japanese=False, apple_reads=False)
        chosen = engine._chain("avision", vertical=False, latin=False, japanese=False, apple_reads=False)
    assert "alivetext" not in auto and auto[-1] == "avision"
    assert chosen[0] == "avision"


def test_apple_vision_reads_last_when_no_other_engine_starts():
    fake_module = MagicMock()
    fake_module.ChromeScreenAI.return_value = MagicMock(available=False)
    fake_module.AppleVision.return_value = MagicMock(available=True)
    with (
        patch.object(engine.sys, "platform", "darwin"),
        patch.object(engine, "engine_installed", _installed("avision", "screenai")),
        patch.object(engine, "_ensure_owocr_objc_global"),
        patch.object(engine, "_apple_languages", lambda: frozenset({"en"})),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        impl = engine._build_impl("pl-PL", "pl")

    assert impl is fake_module.AppleVision.return_value


def test_build_impl_prefers_what_windows_has():
    fake_module = MagicMock()
    with (
        patch.object(engine.sys, "platform", "win32"),
        patch.object(engine, "engine_installed", _installed("oneocr", "screenai", "winrtocr", "easyocr")),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        impl = engine._build_impl("zh-Hant", "ch_tra")

    assert impl is fake_module.OneOCR.return_value
    fake_module.EasyOCR.assert_not_called()


def test_build_impl_gives_windows_ocr_its_language_tag():
    fake_module = MagicMock()
    fake_module.OneOCR.return_value = MagicMock(available=False)
    fake_module.ChromeScreenAI.return_value = MagicMock(available=False)
    with (
        patch.object(engine.sys, "platform", "win32"),
        patch.object(engine, "engine_installed", _installed("oneocr", "screenai", "winrtocr")),
        patch.object(engine, "_winrt_languages", lambda: ["en-US", "zh-Hant-TW"]),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        impl = engine._build_impl("zh-Hant", "ch_tra")

    fake_module.WinRTOCR.assert_called_once_with(config={}, language="zh-Hant-TW")
    assert impl is fake_module.WinRTOCR.return_value


def test_windows_ocr_without_the_language_pack_gives_way():
    fake_module = MagicMock()
    with (
        patch.object(engine.sys, "platform", "win32"),
        patch.object(engine, "engine_installed", _installed("winrtocr", "rapidocr")),
        patch.object(engine, "_winrt_languages", lambda: ["en-US", "fr-FR"]),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        impl = engine._build_impl("zh-Hant", "ch_tra")

    fake_module.WinRTOCR.assert_not_called()
    assert impl is fake_module.RapidOCR.return_value


def test_windows_ocr_language_tags():
    assert engine._winrt_language("zh-Hant", ["zh-Hans-CN", "zh-Hant-TW"]) == "zh-Hant-TW"
    assert engine._winrt_language("zh-Hant", ["zh-TW"]) == "zh-TW"
    assert engine._winrt_language("zh-Hans", ["zh-Hant-TW"]) is None
    assert engine._winrt_language("ja-JP", ["en-US", "ja"]) == "ja"
    assert engine._winrt_language("fr-FR", ["fr-CA"]) == "fr-CA"
    assert engine._winrt_language("ko-KR", ["en-US"]) is None


def test_build_impl_skips_engines_not_installed_on_linux():
    mock_easyocr_cls = MagicMock(return_value=MagicMock(available=True))
    fake_module = MagicMock(EasyOCR=mock_easyocr_cls)

    with (
        patch.object(engine.sys, "platform", "linux"),
        patch.object(engine, "engine_installed", _installed("easyocr")),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        impl = engine._build_impl("en-US", "en")

    mock_easyocr_cls.assert_called_once_with(config={}, language="en")
    fake_module.ChromeScreenAI.assert_not_called()
    assert impl is mock_easyocr_cls.return_value


def test_build_impl_reads_chinese_with_rapidocrs_chinese_model():
    fake_module = MagicMock()
    with (
        patch.object(engine.sys, "platform", "linux"),
        patch.object(engine, "engine_installed", _installed("rapidocr")),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        engine._build_impl("zh-Hans", "ch_sim")

    fake_module.RapidOCR.assert_called_once_with(config={}, language="zh")


def test_build_impl_reads_ukrainian_with_rapidocrs_east_slavic_model():
    fake_module = MagicMock()
    with (
        patch.object(engine.sys, "platform", "linux"),
        patch.object(engine, "engine_installed", _installed("rapidocr")),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        engine._build_impl("uk-UA", "uk")

    fake_module.RapidOCR.assert_called_once_with(config={}, language="ru")


def test_meikiocr_is_only_tried_for_japanese():
    assert (
        "meikiocr" in engine._chain(engine.AUTO, vertical=False, latin=False, japanese=True)
        or engine._system() != "linux"
    )
    assert "meikiocr" not in engine._chain(engine.AUTO, vertical=False, latin=False, japanese=False)


def test_online_engines_are_used_when_chosen_but_never_automatically():
    for system in ("darwin", "win32", "linux"):
        with patch.object(engine.sys, "platform", system):
            auto = engine._chain(engine.AUTO, vertical=True, latin=False, japanese=True)
            chosen = engine._chain("glens", vertical=False, latin=False, japanese=False)
        assert not {"glens", "bing", "gvision"} & set(auto)
        assert chosen[0] == "glens" and not {"bing", "gvision"} & set(chosen)


def test_a_chosen_engine_that_cant_run_gives_way_to_the_automatic_choice():
    fake_module = MagicMock()
    fake_module.GoogleVision.return_value = MagicMock(available=False)
    with (
        patch.object(engine.sys, "platform", "linux"),
        patch.object(engine, "engine_installed", _installed("gvision", "rapidocr")),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        impl = engine._build_impl("ja-JP", "ja", preferred="gvision")

    assert impl is fake_module.RapidOCR.return_value


def test_build_impl_raises_when_no_engine_available():
    mock_easyocr_cls = MagicMock(return_value=MagicMock(available=False))
    fake_module = MagicMock(EasyOCR=mock_easyocr_cls)

    with (
        patch.object(engine.sys, "platform", "linux"),
        patch.object(engine, "engine_installed", _installed("easyocr")),
        patch.dict("sys.modules", {"owocr.ocr": fake_module}),
    ):
        with pytest.raises(RuntimeError, match="Settings › Components"):
            engine._build_impl("en-US", "en")


def test_google_vision_key_must_be_a_service_account(tmp_path):
    with patch.object(engine, "GOOGLE_VISION_CREDENTIALS", tmp_path / "google_vision.json"):
        with pytest.raises(engine.CredentialsError):
            engine.save_google_vision_credentials(b'{"type": "authorized_user"}')
        with pytest.raises(engine.CredentialsError):
            engine.save_google_vision_credentials(b"not json")
        engine.save_google_vision_credentials(b'{"type": "service_account", "private_key": "k"}')
        assert (tmp_path / "google_vision.json").exists()


# These tests cover OcrEngine.read_text.
def test_read_text_returns_flattened_text_on_success():
    result = _fake_ocr_result("recognized text")
    fake_impl = MagicMock(return_value=(True, result))

    with patch.object(engine, "_build_impl", return_value=fake_impl):
        ocr_engine = engine.OcrEngine(Language.FRENCH)
        text = ocr_engine.read_text("frame_000000.jpg")

    assert text == "recognized text"
    # The engines of owocr check `isinstance(img, Path)` internally and reject a plain str.
    # That is why read_text must convert the path before calling the underlying engine.
    fake_impl.assert_called_once_with(Path("frame_000000.jpg"))


def test_read_text_returns_empty_string_on_failure():
    fake_impl = MagicMock(return_value=(False, "Unknown error!"))

    with patch.object(engine, "_build_impl", return_value=fake_impl):
        ocr_engine = engine.OcrEngine(Language.FRENCH)
        text = ocr_engine.read_text("frame_000000.jpg")

    assert text == ""


def test_read_text_passes_pil_images_through():
    from PIL import Image

    image = Image.new("RGB", (10, 10))
    fake_impl = MagicMock(return_value=(True, _fake_ocr_result("in memory")))

    with patch.object(engine, "_build_impl", return_value=fake_impl):
        text = engine.OcrEngine(Language.FRENCH).read_text(image)

    assert text == "in memory"
    fake_impl.assert_called_once_with(image)


def test_read_text_can_keep_narrow_lines():
    # A game dialog box: the short last line must not be dropped like a hardsubs credit.
    result = _fake_ocr_result(
        _fake_line("a long first line of dialogue", width=0.8, center_y=0.3),
        _fake_line("short.", width=0.1, center_y=0.6),
    )
    fake_impl = MagicMock(return_value=(True, result))

    with patch.object(engine, "_build_impl", return_value=fake_impl):
        text = engine.OcrEngine(Language.FRENCH).read_text("frame.jpg", drop_narrow_lines=False)

    assert text == "a long first line of dialogue\nshort."


# These tests cover OcrEngine on the Latin lines of Taigi.
def _boxed_line(text, left, top, width, height):
    box = SimpleNamespace(
        left=left, top=top, width=width, height=height, center_y=top + height / 2, center_x=left + width / 2
    )
    return SimpleNamespace(text=text, bounding_box=box)


def test_taigi_latin_lines_are_read_again_by_a_latin_model_and_repaired():
    from PIL import Image

    cjk = MagicMock(
        return_value=(
            True,
            SimpleNamespace(
                paragraphs=[
                    SimpleNamespace(
                        lines=[
                            _boxed_line("我欲食飯", 0.3, 0.1, 0.4, 0.3),
                            _boxed_line("Gua beh tsiah-png", 0.2, 0.6, 0.6, 0.3),
                        ]
                    )
                ]
            ),
        )
    )
    latin = MagicMock(return_value=(True, _fake_ocr_result("Guá beh tsiàh-pñg")))

    with patch.object(engine, "_build_impl", side_effect=[cjk, latin]) as build:
        text = engine.OcrEngine(Language.TAIGI).read_text(Image.new("RGB", (200, 100)))

    assert text == "我欲食飯\nGuá beh tsia̍h-pn̄g"
    assert build.call_args_list[1].args == ("vi-VT", "vi")
    assert build.call_args_list[1].kwargs == {"latin": True, "preferred": engine.AUTO}
    assert latin.call_count == 1  # Only the Latin line is read again, cropped.
    assert latin.call_args.args[0].size[1] < 100


def test_hanji_only_frames_build_no_latin_model():
    cjk = MagicMock(return_value=(True, _fake_ocr_result("我欲食飯")))
    with patch.object(engine, "_build_impl", return_value=cjk) as build:
        assert engine.OcrEngine(Language.TAIGI).read_text("frame.jpg") == "我欲食飯"
    build.assert_called_once()
