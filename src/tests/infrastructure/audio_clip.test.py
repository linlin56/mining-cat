import json
import re
import shutil
import subprocess

import pytest

from miningcat.infrastructure.media import audio_clip

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def quiet_audio(path, layout):
    """4 s of a quiet tone, on every channel of `layout`."""
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=300:duration=4",
            "-af",
            f"volume=0.02,aformat=channel_layouts={layout}",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
    )
    return path


def loudness(path):
    result = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"], capture_output=True, check=True
    )
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", result.stderr.decode())[-1])


@pytest.mark.parametrize("layout", ["stereo", "5.1"])
def test_clips_have_the_loudness_of_speech(tmp_path, layout):
    source = quiet_audio(tmp_path / "film.mp4", layout)
    assert loudness(source) < -30
    clip = tmp_path / "clip.mp3"
    clip.write_bytes(audio_clip.cut_audio(source, 1, 3))
    assert loudness(clip) == pytest.approx(-16, abs=1.5)


def probe(path):
    """The codec, channels and duration of an audio file."""
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name,channels:format=duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        check=True,
    )
    info = json.loads(result.stdout)
    stream = info["streams"][0]
    return stream["codec_name"], stream["channels"], float(info["format"]["duration"])


@pytest.mark.parametrize(("fmt", "codec"), [("mp3", "mp3"), ("m4a", "aac"), ("opus", "opus")])
def test_clips_in_the_formats_of_the_settings(tmp_path, fmt, codec):
    source = quiet_audio(tmp_path / "film.mp4", "stereo")
    clip = tmp_path / f"clip.{fmt}"
    clip.write_bytes(audio_clip.cut_audio(source, 1, 3, before=0, after=0, encoding=audio_clip.Encoding(fmt, 128)))
    assert probe(clip)[:2] == (codec, 1)
    assert probe(clip)[2] == pytest.approx(2, abs=0.1)
    assert loudness(clip) == pytest.approx(-16, abs=1.5)


@pytest.mark.parametrize(("layout", "channels"), [("mono", 1), ("stereo", 2), ("5.1", 2)])
def test_without_the_voice_filter_the_sound_stays_as_it_is(tmp_path, layout, channels):
    source = quiet_audio(tmp_path / "film.mp4", layout)
    clip = tmp_path / "clip.m4a"
    clip.write_bytes(audio_clip.cut_audio(source, 1, 3, encoding=audio_clip.Encoding("m4a", voice_filter=False)))
    assert probe(clip)[1] == channels
    assert loudness(clip) < -30  # It is not brought to the loudness of speech.


def test_the_bitrate_of_the_settings(tmp_path):
    source = quiet_audio(tmp_path / "film.mp4", "stereo")
    low, high = (
        audio_clip.cut_audio(source, 0, 4, encoding=audio_clip.Encoding("mp3", bitrate)) for bitrate in (64, 192)
    )
    assert len(high) > 2.5 * len(low)


@pytest.mark.parametrize("fmt", ["mp3", "m4a", "wav"])
def test_recordings_have_the_loudness_of_speech_too(tmp_path, fmt):
    # The capture server's WAV: 16-bit mono PCM at 48 kHz.
    source = tmp_path / "game.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=300:duration=4",
            "-af",
            "volume=0.02",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(source),
        ],
        check=True,
    )
    assert loudness(source) < -30
    clip = tmp_path / f"clip.{fmt}"
    clip.write_bytes(audio_clip.encode(source.read_bytes(), audio_clip.Encoding(fmt)))
    assert loudness(clip) == pytest.approx(-16, abs=1.5)


def test_the_center_channel_comes_first(tmp_path):
    assert audio_clip._voice_filter(quiet_audio(tmp_path / "film.mp4", "5.1"), 0).startswith("pan=mono|c0<FC")
    assert audio_clip._voice_filter(quiet_audio(tmp_path / "show.mp4", "stereo"), 0).startswith("aformat")
