"""The steps of the converter, run one by one (the GUI runs them as subprocesses), or all at once."""

import argparse
from pathlib import Path

from miningcat.application.converter import source_files, video_subtitles
from miningcat.application.converter.earlier_output import start_conversion
from miningcat.application.converter.errors import ConverterError
from miningcat.application.converter.steps import (
    audio_preparation,
    ebook_extraction,
    mp4_export,
    script_conversion,
    speech_synthesis,
)
from miningcat.application.converter.steps.subtitles import Alignment, Transcription
from miningcat.application.converter.video_request import VideoRequestBuilder
from miningcat.config.paths import paths
from miningcat.domain.languages import Language
from miningcat.domain.ocr.regions import valid_region
from miningcat.domain.ocr.sampling import OCR_FPS_DEFAULT, OCR_FPS_MAX, OCR_FPS_MIN
from miningcat.infrastructure.speech import engine_install
from miningcat.infrastructure.system import components
from miningcat.interfaces.cli.command import CONVERT_TARGETS, Command


def parse_ocr_region(value: str) -> tuple[float, float, float, float]:
    parts = value.split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("--ocr-region must be 4 comma-separated fractions: x,y,w,h")
    try:
        numbers = [float(part) for part in parts]
    except ValueError:
        raise argparse.ArgumentTypeError("--ocr-region values must be numbers")
    try:
        return valid_region(numbers)
    except ValueError:
        raise argparse.ArgumentTypeError("--ocr-region values must be fractions between 0 and 1")


def _add_chapter_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--from", dest="from_ch", type=int, default=None, help="Start from chapter N")
    parser.add_argument("--only", dest="only_ch", type=int, default=None, help="Process only chapter N")


def _add_sources(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--sources",
        type=Path,
        default=paths.sources,
        metavar="DIR",
        help="Folder holding audiobook/ and ebook/ (default: my-data/sources/)",
    )


class AudioCommand(Command):
    name, help = "audio", "Prepare audio chapters"

    def configure(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show detected chapters without extracting")
        _add_sources(parser)

    def run(self, args):
        audio_preparation.run(dry_run=args.dry_run, folder=args.sources / "audiobook")


class EpubCommand(Command):
    name, help = "epub", "Extract epub text split by chapter"

    def configure(self, parser):
        parser.add_argument("--list", action="store_true", help="List chapters without extracting")
        parser.add_argument("--range", dest="range_str", metavar="A-B", help="Extract only chapters A to B (e.g. 4-9)")
        parser.add_argument("--chapters", dest="chapters_str", metavar="N,M,...", help="Manual selection (e.g. 3,4,5)")
        parser.add_argument("--preview", action="store_true", help="Print a text excerpt for each chapter")
        _add_sources(parser)

    def run(self, args):
        ebook_extraction.run(
            list_only=args.list,
            range_str=args.range_str,
            chapters_str=args.chapters_str,
            preview=args.preview,
            folder=args.sources / "ebook",
        )


class AlignCommand(Command):
    name, help = "align", "Forced alignment of chapter text to audio"

    def configure(self, parser):
        self.add_model(parser)
        self.add_language(parser)
        _add_chapter_options(parser)

    def run(self, args):
        Alignment(args.model, Language.from_id(args.language), args.from_ch, args.only_ch).run()


class TranscribeCommand(Command):
    """Subtitles from the audio alone, without the book: less accurate, but needs no ebook."""

    name, help = "transcribe", "Whisper or Qwen3-ASR transcription (no epub alignment)"

    def configure(self, parser):
        self.add_model(parser)
        self.add_language(parser)
        _add_chapter_options(parser)

    def run(self, args):
        Transcription(args.model, Language.from_id(args.language), args.from_ch, args.only_ch).run()


class TtsCommand(Command):
    name, help = (
        "tts",
        "Generate audio from EPUB text using OmniVoice (local), edge-tts, ElevenLabs or a local Taigi voice",
    )

    def configure(self, parser):
        parser.add_argument(
            "--voice",
            required=True,
            help="OmniVoice's voice of the language (e.g. zh-OmniVoice, local), an Edge-TTS voice name "
            "(e.g. zh-TW-HsiaoChenNeural), the ElevenLabs voice of Settings › Voice (e.g. "
            "zh-ElevenLabs, uses credits), or nan-TW-MmsTaigi for Taigi (local)",
        )
        self.add_language(parser)

    def run(self, args):
        speech_synthesis.run(voice=args.voice, lang=Language.from_id(args.language))


class ExportCommand(Command):
    name, help = "export", "Render final MP4 files"

    def configure(self, parser):
        parser.add_argument("--chapter", type=int, default=None)
        parser.add_argument("--all", action="store_true")
        self.add_language(parser)
        parser.add_argument(
            "--preset", default="ultrafast", choices=["ultrafast", "superfast", "veryfast", "faster", "fast", "medium"]
        )
        _add_sources(parser)

    def run(self, args):
        mp4_export.run(
            chapter_num=args.chapter,
            all_chapters=args.all,
            preset=args.preset,
            subtitle_lang=Language.from_id(args.language).profile.iso639_2,
            ebook_folder=args.sources / "ebook",
        )


class ConvertCommand(Command):
    name, help = "convert", "Convert SRT character script with OpenCC, or Taigi's writing system"

    def configure(self, parser):
        parser.add_argument(
            "--source",
            required=True,
            choices=["s", "tw", "hk", "nan"],
            help="Source script (s=Simplified, tw=Traditional Taiwan, hk=Hong Kong, nan=any Taigi text)",
        )
        parser.add_argument(
            "--target", required=True, choices=CONVERT_TARGETS, help="Target script (Taigi: hanji, tailo or poj)"
        )

    def run(self, args):
        script_conversion.convert_srt_dir(args.source, args.target)


class CleanCommand(Command):
    name, help = "clean", "Delete everything the converter made (my-data/output/)"

    def run(self, args):
        source_files.clear_output()
        print("Cleared the converter's output.")


class RunCommand(Command):
    name, help = "run", "Run all steps in sequence"

    def configure(self, parser):
        parser.add_argument("--range", dest="range_str", metavar="A-B", help="Epub chapter range (e.g. 4-9)")

    def run(self, args):
        found = source_files.sources()
        start_conversion({"mode": "run", "range": args.range_str}, found["audio"], found["ebook"])
        print("=== Step 1: audio ===")
        audio_preparation.run()
        print("\n=== Step 2: ebook ===")
        ebook_extraction.run(range_str=args.range_str)
        print("\n=== Step 3: align ===")
        Alignment().run()
        print("\n=== Step 4: export ===")
        mp4_export.run(all_chapters=True)


class VideoCommand(Command):
    name, help = "video", "Download an online video or use a local video file, and generate subtitles"

    def configure(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--url", help="Video URL (e.g. Instagram reel)")
        source.add_argument("--file", dest="video_path", help="Path to a local video file")
        self.add_model(parser)
        self.add_language(parser)
        parser.add_argument(
            "--app-id", dest="app_id", default="web", help="Instagram X-IG-App-ID (numeric id, 'ios', or 'web')"
        )
        parser.add_argument(
            "--convert-to",
            dest="convert_to",
            default=None,
            choices=CONVERT_TARGETS,
            help="Convert the generated SRT to this script (e.g. s=Simplified)",
        )
        parser.add_argument(
            "--audio-track",
            dest="audio_track",
            type=int,
            default=None,
            help="Index of the audio track to transcribe, if the video has several (0-based)",
        )
        parser.add_argument(
            "--ocr",
            action="store_true",
            help="Use OCR on burned-in subtitles instead of Whisper (skips audio extraction/transcription)",
        )
        parser.add_argument(
            "--ocr-region",
            dest="ocr_region",
            type=parse_ocr_region,
            default=None,
            metavar="X,Y,W,H",
            help="Normalized subtitle region as fractions 0-1 (default: bottom third)",
        )
        parser.add_argument(
            "--ocr-fps",
            dest="ocr_fps",
            type=int,
            default=OCR_FPS_DEFAULT,
            choices=range(OCR_FPS_MIN, OCR_FPS_MAX + 1),
            metavar=f"[{OCR_FPS_MIN}-{OCR_FPS_MAX}]",
            help=f"OCR frame sampling rate in frames/second (default: {OCR_FPS_DEFAULT})",
        )
        parser.add_argument(
            "--second-subs",
            dest="second_subs",
            default=None,
            metavar="TRACK",
            help="Also add second subtitles, translated to the language of the settings, from 'main' "
            "(the generated subtitles) or the index of a subtitle track of the video (0-based)",
        )

    @staticmethod
    def request(args):
        builder = VideoRequestBuilder(Language.from_id(args.language)).whisper(args.model).convert_to(args.convert_to)
        if args.video_path is not None:
            builder.local_file(args.video_path, args.audio_track)
        else:
            builder.url(args.url, app_id=args.app_id)
        if args.ocr:
            builder.ocr(args.ocr_region, args.ocr_fps)
        if args.second_subs is not None:
            builder.second_subtitles(args.second_subs)
        return builder.build()

    def run(self, args):
        video_subtitles.run(self.request(args))


class InstallCommand(Command):
    """Installs local speech engines (optional, large): Qwen3-ASR, Taigi's (Qwen3-ASR and Meta's MMS), or OmniVoice."""

    def __init__(self, engines: str, help: str):
        self.engines, self.name, self.help = engines, f"install-{engines}", help

    def run(self, args):
        # Engines install through components, since Qwen3-ASR and Taigi's need the speech component (PyTorch, faster-whisper) first.
        if components.install(self.engines) != 0:
            raise ConverterError("The install failed: see pip's output above.")


CONVERTER_COMMANDS: list[Command] = [
    AudioCommand(),
    EpubCommand(),
    AlignCommand(),
    TranscribeCommand(),
    TtsCommand(),
    ExportCommand(),
    ConvertCommand(),
    RunCommand(),
    CleanCommand(),
    VideoCommand(),
    InstallCommand(engine_install.QWEN, "Install Qwen3-ASR (optional instead of Whisper)"),
    InstallCommand(engine_install.TAIGI, "Install Taigi's local speech engines (Qwen3-ASR and Meta's MMS)"),
    InstallCommand(
        engine_install.OMNIVOICE, "Install OmniVoice, the local voice of every language (in .venv-omnivoice)"
    ),
]
