"""Audio and subtitle tracks of video files, with ffmpeg."""

import subprocess
from pathlib import Path

import ffmpeg

from miningcat.infrastructure.media.audio_files import AUDIO_BITRATE
from miningcat.infrastructure.media.ffmpeg_command import FfmpegCommand, link_or_copy
from miningcat.infrastructure.media.subtitle_files import TEXT_SUBTITLE_CODECS


# This skips the extraction when an earlier run on the same video left the mp3 in output_dir.
# Delete that mp3 before re-running with another audio_track, since nothing records which track produced it.
def extract_audio(video_file: Path, output_dir: Path, audio_track: int | None = None) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    audio_path = output_dir / f"{video_file.stem}.mp3"
    if audio_path.exists():
        print(f"Audio already extracted, reusing: {audio_path}")
        return audio_path
    track = audio_track if audio_track is not None else 0
    output_kwargs = dict(acodec="libmp3lame", audio_bitrate=AUDIO_BITRATE, vn=None, map=f"0:a:{track}")
    delay_ms = round(audio_delay(video_file, track) * 1000)
    if delay_ms > 0:
        output_kwargs["af"] = f"adelay={delay_ms}:all=1"
    (ffmpeg.input(str(video_file)).output(str(audio_path), **output_kwargs).overwrite_output().run(quiet=True))
    return audio_path


# This returns the seconds between the start of the video and the start of one of its audio tracks.
# A dub is often muxed with a delay, such as an mkv whose Mandarin track starts at 4.96 s.
# Without that delay put back as silence, the mp3 and every subtitle transcribed from it would start that much early.
def audio_delay(video_file: Path, audio_track: int) -> float:
    try:
        probe = ffmpeg.probe(str(video_file))
    except ffmpeg.Error:
        return 0.0
    audio = [stream for stream in probe.get("streams", []) if stream.get("codec_type") == "audio"]
    if not 0 <= audio_track < len(audio):
        return 0.0
    start = float(audio[audio_track].get("start_time") or 0)
    origin = float(probe.get("format", {}).get("start_time") or 0)
    return max(0.0, start - origin)


# This lists a video's audio streams so the user can pick which one to transcribe.
# It helps when a local video has several audio tracks (dubs) and the default isn't the wanted language.
def list_audio_tracks(video_file: Path) -> list[dict]:
    try:
        probe = ffmpeg.probe(str(video_file))
    except ffmpeg.Error:
        return []
    tracks = []
    for index, stream in enumerate(
        candidate for candidate in probe.get("streams", []) if candidate.get("codec_type") == "audio"
    ):
        tags = stream.get("tags", {})
        tracks.append(
            {
                "index": index,
                "language": tags.get("language", ""),
                "title": tags.get("title", ""),
                "channels": stream.get("channels"),
                "codec": stream.get("codec_name"),
            }
        )
    return tracks


# This finds the platform subtitle files written alongside the video, one per language.
# YouTube captions are such files, downloaded as a side effect of video_downloader.download_video.
def find_platform_subtitles(directory: Path, video_stem: str) -> list[Path]:
    return sorted(directory.glob(f"{video_stem}.*.srt"))


# Tag identifying a sidecar subtitle file, e.g. "video.zh-Hant.srt" with stem "video" -> "zh-Hant".
def sidecar_tag(srt_file: Path, video_stem: str) -> str:
    return srt_file.stem[len(video_stem) + 1 :]


# Extracts every text-based subtitle stream muxed into the video container itself, e.g. a local .mkv/.mp4 that carries one or more subtitle tracks.
# Streams that can't be converted to SRT are skipped.
# Returns (path, tag) pairs, tag being the stream's title/language tag if present (falls back to "Track N").
def extract_embedded_subtitles(video_file: Path, output_dir: Path) -> list[tuple[Path, str]]:
    try:
        probe = ffmpeg.probe(str(video_file))
    except ffmpeg.Error:
        return []
    subtitle_streams = [
        probed_stream for probed_stream in probe.get("streams", []) if probed_stream.get("codec_type") == "subtitle"
    ]
    if not subtitle_streams:
        return []

    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[tuple[Path, str]] = []
    for index, stream in enumerate(subtitle_streams):
        srt_path = output_dir / f"{video_file.stem}_embedded_{index}.srt"
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", str(video_file), "-map", f"0:s:{index}", str(srt_path)],
            capture_output=True,
            check=False,
        )
        if result.returncode != 0 or not srt_path.exists() or srt_path.stat().st_size == 0:
            continue
        tags = stream.get("tags", {})
        tag = tags.get("title") or tags.get("language") or f"Track {index}"
        results.append((srt_path, tag))
    return results


def source_subtitle_labels(video_file: Path) -> list[str]:
    """The tags of the subtitle tracks source_subtitles() finds, in the same order, without extracting them (image
    subtitles can't be extracted)."""
    sidecars = find_platform_subtitles(video_file.parent, video_file.stem)
    if sidecars:
        return [sidecar_tag(path, video_file.stem) for path in sidecars]
    try:
        probe = ffmpeg.probe(str(video_file))
    except ffmpeg.Error:
        return []
    streams = [stream for stream in probe.get("streams", []) if stream.get("codec_type") == "subtitle"]
    return [
        (stream.get("tags") or {}).get("title") or (stream.get("tags") or {}).get("language") or f"Track {index}"
        for index, stream in enumerate(streams)
        if stream.get("codec_name") in TEXT_SUBTITLE_CODECS
    ]


def source_subtitles(video_file: Path, scratch_dir: Path) -> list[tuple[Path, str]]:
    """Every subtitle track the video already comes with: its sidecar files, else the tracks of its container."""
    sidecars = find_platform_subtitles(video_file.parent, video_file.stem)
    if sidecars:
        return [(path, sidecar_tag(path, video_file.stem)) for path in sidecars]
    return extract_embedded_subtitles(video_file, scratch_dir)


# This muxes subtitle tracks into the original video, keeping its video and audio streams untouched.
# A track is (srt_file, title), where the title tells embedded tracks apart in players ("Source", "Whisper").
# A track in another language than `subtitle_lang`, such as a translation, is (srt_file, title, language).
def mux_subtitles(
    video_file: Path,
    subtitle_tracks: list[tuple[Path, str] | tuple[Path, str, str]],
    output_file: Path,
    scratch_dir: Path,
    subtitle_lang: str = "zho",
) -> bool:
    """Adds subtitle tracks (srt file, title) to a video, its video and audio streams copied as they are. The title
    tells the tracks apart in players ("Source", "Whisper"...). Returns whether ffmpeg succeeded."""
    if not subtitle_tracks:
        return False
    output_file.parent.mkdir(parents=True, exist_ok=True)
    links = [
        link_or_copy(track[0], scratch_dir / f"video_subs_{index}.srt") for index, track in enumerate(subtitle_tracks)
    ]

    command = FfmpegCommand().input(video_file)
    for link in links:
        command.input(link.absolute())
    command.map("0:v", "0:a", *(f"{index + 1}:0" for index in range(len(links))))
    command.codec("v", "copy").codec("a", "copy").codec("s", "mov_text")
    for index, (_srt_file, title, *language) in enumerate(subtitle_tracks):
        command.metadata(f"s:s:{index}", "language", language[0] if language else subtitle_lang)
        command.metadata(f"s:s:{index}", "title", title)
    result = subprocess.run(command.overwrite().build(output_file), check=False)

    for link in links:
        link.unlink(missing_ok=True)
    if result.returncode != 0:
        print(f"  FFmpeg error (code {result.returncode})")
        return False
    return True
