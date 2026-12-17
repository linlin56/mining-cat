from pathlib import Path
from unittest.mock import MagicMock, patch

from miningcat.infrastructure.downloads.youtube import YouTubeHandler

youtube = YouTubeHandler()
from miningcat.domain.languages import Language


def test_domains():
    assert "youtube.com" in youtube.domains
    assert "youtu.be" in youtube.domains


def test_every_language_has_caption_codes():
    for lang in Language:
        assert lang.profile.youtube_caption_codes


def test_download_uses_requested_downloads_filepath(tmp_path):
    fake_info = {"requested_downloads": [{"filepath": str(tmp_path / "abc123.mp4")}], "__real_download": True}
    mock_ydl = MagicMock()
    mock_ydl.extract_info.return_value = fake_info
    mock_ydl.__enter__.return_value = mock_ydl

    with patch("yt_dlp.YoutubeDL", return_value=mock_ydl) as mock_cls:
        result = youtube.download("https://www.youtube.com/watch?v=xxx", tmp_path)

    assert result == Path(tmp_path / "abc123.mp4")
    opts = mock_cls.call_args[0][0]
    assert "writesubtitles" not in opts


def test_download_requests_subtitles_for_language(tmp_path):
    fake_info = {"requested_downloads": [{"filepath": str(tmp_path / "abc123.mp4")}], "__real_download": True}
    mock_ydl = MagicMock()
    mock_ydl.extract_info.return_value = fake_info
    mock_ydl.__enter__.return_value = mock_ydl

    with patch("yt_dlp.YoutubeDL", return_value=mock_ydl) as mock_cls:
        youtube.download(
            "https://www.youtube.com/watch?v=xxx",
            tmp_path,
            language=Language.MANDARIN_TW,
        )

    opts = mock_cls.call_args[0][0]
    assert opts["writesubtitles"] is True
    assert opts["writeautomaticsub"] is True
    assert opts["subtitleslangs"] == ["zh-Hant", "zh-TW", "zh", "zh-Hans"]
    assert opts["subtitlesformat"] == "srt"


def test_simplified_captions_become_traditional(tmp_path):
    video = tmp_path / "clip.mp4"
    (tmp_path / "clip.zh-Hans.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\n这里说“台湾”\n", encoding="utf-8")

    YouTubeHandler._traditional_captions(video, Language.MANDARIN_TW)

    assert not (tmp_path / "clip.zh-Hans.srt").exists()
    assert "這裡說「臺灣」" in (tmp_path / "clip.zh-Hant.srt").read_text(encoding="utf-8")


def test_simplified_captions_are_dropped_next_to_traditional_ones(tmp_path):
    video = tmp_path / "clip.mp4"
    (tmp_path / "clip.zh-Hans.srt").write_text("simplified", encoding="utf-8")
    (tmp_path / "clip.zh-TW.srt").write_text("traditional", encoding="utf-8")

    YouTubeHandler._traditional_captions(video, Language.MANDARIN_TW)

    assert sorted(path.name for path in tmp_path.iterdir()) == ["clip.zh-TW.srt"]


def test_download_falls_back_to_prepare_filename(tmp_path):
    fake_info = {"id": "xyz", "ext": "mp4", "__real_download": True}
    mock_ydl = MagicMock()
    mock_ydl.extract_info.return_value = fake_info
    mock_ydl.prepare_filename.return_value = str(tmp_path / "xyz.mp4")
    mock_ydl.__enter__.return_value = mock_ydl

    with patch("yt_dlp.YoutubeDL", return_value=mock_ydl):
        result = youtube.download("https://youtu.be/xxx", tmp_path)

    assert result == Path(tmp_path / "xyz.mp4")


def test_download_creates_output_dir(tmp_path):
    output_dir = tmp_path / "downloads"
    fake_info = {"requested_downloads": [{"filepath": str(output_dir / "a.mp4")}], "__real_download": True}
    mock_ydl = MagicMock()
    mock_ydl.extract_info.return_value = fake_info
    mock_ydl.__enter__.return_value = mock_ydl

    with patch("yt_dlp.YoutubeDL", return_value=mock_ydl):
        youtube.download("https://www.youtube.com/shorts/xxx", output_dir)

    assert output_dir.exists()


def test_download_logs_skip_message_when_already_downloaded(tmp_path, capsys):
    fake_info = {
        "requested_downloads": [{"filepath": str(tmp_path / "abc123.mp4")}],
        "__real_download": False,
    }
    mock_ydl = MagicMock()
    mock_ydl.extract_info.return_value = fake_info
    mock_ydl.__enter__.return_value = mock_ydl

    with patch("yt_dlp.YoutubeDL", return_value=mock_ydl):
        result = youtube.download("https://www.youtube.com/watch?v=xxx", tmp_path)

    assert result == Path(tmp_path / "abc123.mp4")
    assert "Skipped download" in capsys.readouterr().out
