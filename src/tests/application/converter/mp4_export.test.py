import json
import wave
from unittest.mock import patch

import ffmpeg
import pytest
from PIL import Image
from shared import redirect_path

from miningcat.application.converter.errors import ConverterError
from miningcat.application.converter.steps import mp4_export as export
from miningcat.config.paths import paths
from miningcat.infrastructure.media import fonts, still_video
from miningcat.infrastructure.media.still_video import export_still_video
from miningcat.infrastructure.media.title_card import TitleCardRenderer


def test_run_exits_if_no_audio_dir(tmp_path, monkeypatch):
    redirect_path(monkeypatch, "chapters_audio", tmp_path / "nonexistent")
    with pytest.raises(ConverterError):
        export.run()


def test_run_raises_if_audio_dir_empty(tmp_path, monkeypatch):
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    redirect_path(monkeypatch, "chapters_audio", audio_dir)
    redirect_path(monkeypatch, "final", tmp_path / "final")
    redirect_path(monkeypatch, "temp", tmp_path / "temp")
    with pytest.raises(FileNotFoundError):
        export.run()


# These tests cover _load_font and _fit_font.


def test_load_font_returns_font():
    font = fonts.load_font(20)
    assert font is not None


def test_fit_font_returns_font():
    from PIL import ImageDraw

    img = Image.new("RGB", (200, 200))
    draw = ImageDraw.Draw(img)
    font = fonts.fit_font(draw, "Hello", 20, 180)
    assert font is not None


# These tests cover _draw_text_overlay.


def test_draw_text_overlay_with_titles():
    frame = Image.new("RGB", (200, 200), "black")
    result = TitleCardRenderer(200, 200).draw_titles(frame, "My Book", "Chapter 1")
    assert result is not None
    assert result.size == (200, 200)


def test_draw_text_overlay_no_titles():
    frame = Image.new("RGB", (100, 100), "black")
    result = TitleCardRenderer(100, 100).draw_titles(frame, None, None)
    assert result is frame


def test_draw_text_overlay_book_only():
    frame = Image.new("RGB", (200, 100), "black")
    result = TitleCardRenderer(200, 100).draw_titles(frame, "Only Title", None)
    assert result.size == (200, 100)


# These tests cover _load_chapter_titles.


def test_load_chapter_titles_no_file(tmp_path, monkeypatch):
    redirect_path(monkeypatch, "temp", tmp_path)
    assert export.chapter_titles() == {}


def test_load_chapter_titles_with_file(tmp_path, monkeypatch):
    manifest = tmp_path / "ebook_chapters.json"
    manifest.write_text(
        json.dumps(
            [
                {"index": 1, "title": "Intro"},
                {"index": 2, "title": "Ch 1"},
            ]
        ),
        encoding="utf-8",
    )
    redirect_path(monkeypatch, "temp", tmp_path)
    result = export.chapter_titles()
    assert result == {1: "Intro", 2: "Ch 1"}


def test_load_chapter_titles_invalid_json(tmp_path, monkeypatch):
    (tmp_path / "ebook_chapters.json").write_text("not json")
    redirect_path(monkeypatch, "temp", tmp_path)
    assert export.chapter_titles() == {}


def test_load_chapter_titles_skips_entries_without_index(tmp_path, monkeypatch):
    manifest = tmp_path / "ebook_chapters.json"
    manifest.write_text(json.dumps([{"title": "No index"}, {"index": 1, "title": "OK"}]))
    redirect_path(monkeypatch, "temp", tmp_path)
    result = export.chapter_titles()
    assert result == {1: "OK"}


# These tests cover get_chapter_audio_files.


def test_get_chapter_audio_files_returns_files(tmp_path, monkeypatch):
    (tmp_path / "ch1.mp3").touch()
    (tmp_path / "ch2.mp3").touch()
    redirect_path(monkeypatch, "chapters_audio", tmp_path)
    files = export.chapter_audio_files()
    assert len(files) == 2


# These tests cover get_audio_duration.


def test_get_audio_duration(tmp_path):
    audio_file = tmp_path / "ch.mp3"
    audio_file.touch()
    with patch("ffmpeg.probe", return_value={"format": {"duration": "123.456"}}):
        dur = still_video.audio_duration(audio_file)
    assert abs(dur - 123.456) < 0.001


# These tests cover create_video_frame.


def test_create_video_frame_no_cover(tmp_path, monkeypatch):
    redirect_path(monkeypatch, "temp", tmp_path)
    with patch.object(export, "epub_cover", return_value=None):
        path = export.video_frame(width=100, height=100, book_title="Test", chapter_stem="ch001")
    assert path.exists()
    assert path.suffix == ".png"


def test_create_video_frame_cached(tmp_path, monkeypatch):
    redirect_path(monkeypatch, "temp", tmp_path)
    cached = tmp_path / "video_frame_ch001.png"
    cached.write_bytes(b"fake")
    path = export.video_frame(chapter_stem="ch001")
    assert path == cached


def test_create_video_frame_with_cover(tmp_path, monkeypatch):
    redirect_path(monkeypatch, "temp", tmp_path)
    cover = tmp_path / "cover.jpg"
    Image.new("RGB", (50, 80), "blue").save(cover)
    with patch.object(export, "epub_cover", return_value=cover):
        path = export.video_frame(width=100, height=100, chapter_stem="with_cover")
    assert path.exists()


# These tests cover export_chapter_to_mp4.


def test_export_chapter_to_mp4_no_srt(tmp_path, monkeypatch):
    redirect_path(monkeypatch, "srt", tmp_path / "srt")
    result = export.export_chapter(
        tmp_path / "ch001.mp3",
        tmp_path / "frame.png",
        tmp_path / "out.mp4",
    )
    assert result is False


# These tests cover run with a chapter number.


def test_run_single_chapter_invalid_num(tmp_path, monkeypatch):
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    (audio_dir / "ch001.mp3").touch()
    redirect_path(monkeypatch, "chapters_audio", audio_dir)
    redirect_path(monkeypatch, "final", tmp_path / "final")
    redirect_path(monkeypatch, "temp", tmp_path)
    with patch.object(export, "epub_title", return_value=None):
        with pytest.raises(ConverterError):
            export.run(chapter_num=99)


def test_run_single_chapter_no_srt(tmp_path, monkeypatch):
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    (audio_dir / "ch001.mp3").touch()
    redirect_path(monkeypatch, "chapters_audio", audio_dir)
    redirect_path(monkeypatch, "final", tmp_path / "final")
    redirect_path(monkeypatch, "temp", tmp_path)
    frame = tmp_path / "frame.png"
    Image.new("RGB", (10, 10)).save(frame)

    with (
        patch.object(export, "video_frame", return_value=frame),
        patch.object(export, "export_chapter", return_value=False),
        patch.object(export, "epub_title", return_value=None),
    ):
        with pytest.raises(ConverterError, match="Chapter 1"):
            export.run(chapter_num=1)


@pytest.fixture
def two_chapters(monkeypatch):
    """Two chapters, only the first one having subtitles, and the names of the ones exported."""
    paths.chapters_audio.mkdir(parents=True)
    paths.srt.mkdir(parents=True)
    for name in ("ch001", "ch002"):
        (paths.chapters_audio / f"{name}.mp3").touch()
    (paths.srt / "ch001.srt").write_text("1\n", encoding="utf-8")
    exported = []
    monkeypatch.setattr(export, "video_frame", lambda **_options: None)
    monkeypatch.setattr(export, "export_chapter", lambda audio, *_options: exported.append(audio.stem) or True)
    return exported


def test_run_all_skips_the_chapters_without_subtitles(two_chapters):
    export.run(all_chapters=True)
    assert two_chapters == ["ch001"]


def test_run_all_exports_the_others_then_fails_when_a_chapter_fails(two_chapters, monkeypatch):
    (paths.srt / "ch002.srt").write_text("1\n", encoding="utf-8")
    tried = []
    monkeypatch.setattr(
        export, "export_chapter", lambda audio, *_options: tried.append(audio.stem) or audio.stem != "ch001"
    )
    with pytest.raises(ConverterError, match=r"ch001\.mp3.* 1 exported"):
        export.run(all_chapters=True)
    assert tried == ["ch001", "ch002"]


def test_run_all_fails_without_any_subtitles(two_chapters):
    (paths.srt / "ch001.srt").unlink()
    with pytest.raises(ConverterError, match="No chapter has subtitles"):
        export.run(all_chapters=True)


@pytest.mark.parametrize(("subtitles", "tracks"), [("", 0), ("1\n00:00:00,000 --> 00:00:01,000\nHi\n", 1)])
def test_a_chapter_without_speech_is_exported_without_subtitles(tmp_path, subtitles, tracks):
    image, audio, srt, video = (tmp_path / name for name in ("frame.png", "a.wav", "a.srt", "a.mp4"))
    Image.new("RGB", (64, 64)).save(image)
    with wave.open(str(audio), "wb") as sound:
        sound.setparams((1, 2, 8000, 8000, "NONE", ""))
        sound.writeframes(bytes(16000))
    srt.write_text(subtitles, encoding="utf-8")
    assert export_still_video(image, audio, srt, video, tmp_path)
    streams = [stream["codec_type"] for stream in ffmpeg.probe(str(video))["streams"]]
    assert streams.count("subtitle") == tracks and {"video", "audio"} <= set(streams)
