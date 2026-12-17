from pathlib import Path

import yt_dlp

from miningcat.domain.languages import Language
from miningcat.domain.text.script_conversion import convert_srt
from miningcat.infrastructure.downloads.handler import VideoHandler, resolve_downloaded_path
from miningcat.infrastructure.media.video_file import find_platform_subtitles

SIMPLIFIED_CAPTIONS = "zh-Hans"
TRADITIONAL_CAPTIONS = "zh-Hant"


class YouTubeHandler(VideoHandler):
    """YouTube videos, with their captions in the language studied when there are some."""

    website = "YouTube"
    domains = ("youtube.com", "youtu.be", "m.youtube.com")
    url_hint = "https://www.youtube.com/watch?v=... or https://youtu.be/..."

    @staticmethod
    def subtitle_options(language: Language) -> dict:
        return {
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": list(language.profile.youtube_caption_codes),
            "subtitlesformat": "srt",
            # At yt-dlp's default subtitle rate (1 request/s), YouTube's timedtext endpoint often answers 429, so 2 s is safer.
            # The pipeline falls back to Whisper or OCR when no captions come through.
            "sleep_interval_subtitles": 2,
        }

    def download(self, url: str, output_dir: Path, language: Language | None = None, **_ignored) -> Path:
        output_dir.mkdir(parents=True, exist_ok=True)
        ydl_opts = self._options(output_dir)
        subtitle_opts = self.subtitle_options(language) if language is not None else {}
        try:
            with yt_dlp.YoutubeDL({**ydl_opts, **subtitle_opts}) as ydl:
                video = resolve_downloaded_path(ydl, ydl.extract_info(url, download=True))
        except yt_dlp.utils.DownloadError:
            # Without captions (rate limit, or none in that language), the video is still downloaded.
            if not subtitle_opts:
                raise
            print("Warning: couldn't fetch platform subtitles (YouTube rate limit?); continuing without them.")
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                return resolve_downloaded_path(ydl, ydl.extract_info(url, download=True))
        if language is not None:
            self._traditional_captions(video, language)
        return video

    @staticmethod
    def _traditional_captions(video: Path, language: Language) -> None:
        """Simplified captions, the last resort of a traditional variant, become traditional ones, or are dropped
        when traditional captions came too."""
        script = language.profile.script
        simplified = video.with_name(f"{video.stem}.{SIMPLIFIED_CAPTIONS}.srt")
        if script not in ("tw", "hk") or not simplified.exists():
            return
        if any(path != simplified for path in find_platform_subtitles(video.parent, video.stem)):
            # The traditional captions are kept, so the simplified ones would only repeat them.
            simplified.unlink()
            return
        text = convert_srt(simplified.read_text(encoding="utf-8"), "s", script)
        simplified.with_name(f"{video.stem}.{TRADITIONAL_CAPTIONS}.srt").write_text(text, encoding="utf-8")
        simplified.unlink()
