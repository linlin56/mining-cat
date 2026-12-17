import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

from miningcat.domain.library.errors import AudioError

# A little silence around a cut sentence, so that its first and last sounds aren't clipped.
CLIP_PADDING_S = 0.15


class Codec(NamedTuple):
    extension: str
    mime: str
    args: tuple[str, ...]  # These are ffmpeg's output arguments, without the bitrate.
    bitrates: tuple[int, ...] = ()  # These are the bitrates to choose from in kb/s, with none for WAV.
    default_bitrate: int = 0
    # MP4 writes its index once the audio is written, going back to the start of the file: it can't go to a pipe.
    to_file: bool = False


# The cards' audio is MP3 (by default), AAC or Opus, chosen in the settings.
# WAV (16 kHz, 16 bits) is for the card creator's waveform: decoded exactly, with no encoder delay.
CODECS = {
    "mp3": Codec(
        "mp3", "audio/mpeg", ("-ar", "44100", "-c:a", "libmp3lame", "-f", "mp3"), (64, 96, 128, 192, 256, 320), 96
    ),
    "m4a": Codec("m4a", "audio/mp4", ("-ar", "44100", "-c:a", "aac", "-f", "ipod"), (64, 96, 128, 192, 256), 128, True),
    "opus": Codec("opus", "audio/ogg", ("-ar", "48000", "-c:a", "libopus", "-f", "ogg"), (32, 48, 64, 96, 128), 64),
    "wav": Codec("wav", "audio/wav", ("-ar", "16000", "-c:a", "pcm_s16le", "-f", "wav")),
}
CARD_FORMATS = ("mp3", "m4a", "opus")


class Encoding(NamedTuple):
    """How a clip is written: its format (see CODECS), its bitrate (kb/s, the format's default when None), and whether its voices are brought forward."""

    fmt: str = "mp3"
    bitrate: int | None = None
    # Mono, the voices first, at the loudness of speech (see _voice_filter).
    # Without it, the sound stays as it is, only brought down to stereo when it has more channels (MP3 can't hold them).
    voice_filter: bool = True

    def codec_args(self) -> list[str]:
        codec = CODECS[self.fmt]
        if not codec.bitrates:
            return list(codec.args)
        return ["-b:a", f"{self.bitrate or codec.default_bitrate}k", *codec.args]


DEFAULT_ENCODING = Encoding()  # The default is MP3 at 96 kb/s, with the voice filter.


# The channel layouts with a front center channel, where films and series put the voices.
# fmt: off
_CENTER_LAYOUTS = {"3.0", "3.0(back)", "4.0", "4.1", "5.0", "5.0(side)", "5.1", "5.1(side)", "6.0", "6.1",
                   "6.1(back)", "7.0", "7.0(front)", "7.1", "7.1(wide)", "7.1(wide-side)", "hexagonal", "octagonal"}
# fmt: on

# Films are mixed quietly to leave room for loud scenes, so clips are brought to the loudness of speech, as loud as the TTS.
# The rumble under the voices is removed.
_LEVEL = "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11"
# Without a center channel: all channels evenly, then levelled.
_DOWNMIX = f"aformat=channel_layouts=mono,{_LEVEL}"
# Without the voice filter: the channels as they are, at most two.
_AS_IS = "aformat=channel_layouts=mono|stereo"


def _channel_layout(source: Path, audio_stream: int) -> str:
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                f"a:{audio_stream}",
                "-show_entries",
                "stream=channel_layout",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(source),
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
    except OSError, subprocess.SubprocessError:
        return ""
    return result.stdout.decode(errors="replace").strip()


def _voice_filter(source: Path, audio_stream: int) -> str:
    """The voices first: with a center channel, mostly it (a plain downmix makes them a fraction of the sound), the
    front ones a little for the context, without the surround ones and the bass. Otherwise all channels evenly."""
    if _channel_layout(source, audio_stream) in _CENTER_LAYOUTS:
        return f"pan=mono|c0<FC+0.3*FL+0.3*FR,{_LEVEL}"
    return _DOWNMIX


def cut_audio(
    source: Path,
    start: float,
    end: float,
    audio_stream: int = 0,
    before: float = CLIP_PADDING_S,
    after: float = CLIP_PADDING_S,
    encoding: Encoding = DEFAULT_ENCODING,
) -> bytes:
    """The span of an audio (or video) file, cut with ffmpeg and written as `encoding` says.
    MP3 at a constant bitrate: written to a pipe, a variable bitrate MP3 has no header giving its length, and players would show a wrong duration."""
    start = max(0.0, float(start) - before)
    end = float(end) + after
    if end <= start:
        raise AudioError("Invalid time span.")
    return _ffmpeg(
        [
            "-ss",
            f"{start:.3f}",
            "-to",
            f"{end:.3f}",
            "-i",
            str(source),
            "-map",
            f"0:a:{audio_stream}",
            "-vn",
            "-af",
            _voice_filter(source, audio_stream) if encoding.voice_filter else _AS_IS,
            *encoding.codec_args(),
        ],
        encoding.fmt,
    )


def encode(wav: bytes, encoding: Encoding = DEFAULT_ENCODING) -> bytes:
    """A WAV recording (a game's or a screen share's sound) written as `encoding` says.
    With the voice filter, it's mono and brought to the loudness of speech like the films' clips."""
    audio_filter = _DOWNMIX if encoding.voice_filter else _AS_IS
    return _ffmpeg(["-f", "wav", "-i", "pipe:0", "-vn", "-af", audio_filter, *encoding.codec_args()], encoding.fmt, wav)


def _ffmpeg(args: list[str], fmt: str, data: bytes | None = None) -> bytes:
    """ffmpeg's output in `fmt`, through a pipe, or a temporary file for the formats that can't be piped."""
    if CODECS[fmt].to_file:
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / f"clip.{CODECS[fmt].extension}"
            _run([*args, str(output)], data)
            return output.read_bytes()
    return _run([*args, "pipe:1"], data)


def _run(args: list[str], data: bytes | None) -> bytes:
    try:
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", *args],
            input=data,
            capture_output=True,
            check=True,
            timeout=60,
        )
    except FileNotFoundError:
        raise AudioError("ffmpeg isn't installed: it's needed to cut the sentence's audio.")
    except subprocess.CalledProcessError as exc:
        raise AudioError(f"ffmpeg couldn't cut the audio: {exc.stderr.decode(errors='replace').strip()[:300]}")
    except subprocess.TimeoutExpired:
        raise AudioError("ffmpeg took too long to cut the audio.")
    return result.stdout
