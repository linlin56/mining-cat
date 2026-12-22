"""The converter's jobs as the GUIs run them: each step in its own process, its output in the job's log."""

from abc import ABC, abstractmethod
from pathlib import Path

from miningcat.application import activity
from miningcat.application.converter.audiobook_request import AudiobookRequest
from miningcat.application.converter.cli_command import CliCommand
from miningcat.application.converter.earlier_output import start_conversion
from miningcat.application.converter.errors import ConverterError
from miningcat.application.converter.modes import ConversionMode, Step
from miningcat.application.converter.progress import ProgressListener
from miningcat.application.converter.source_files import gather_sources
from miningcat.application.converter.steps.script_conversion import convert_srt_dir
from miningcat.application.converter.video_request import VideoRequest
from miningcat.config.paths import paths
from miningcat.infrastructure.system import components, processes


class Job(ABC):
    """A conversion run by a GUI."""

    kind: str
    # The page showing the job's log is the converter's, or Settings for the installs it offers.
    page: str = "converter"

    @abstractmethod
    def run(self, listener: ProgressListener):
        """Runs the job to its end, reporting to the listener. Raises when a step fails."""

    def record(self) -> None:  # noqa: B027 (optional: only conversions count)
        """Counts the finished job for the achievements (application/activity.py)."""

    @staticmethod
    def _run_command(command: list[str], name: str, listener: ProgressListener) -> None:
        returncode = processes.run(command, listener.log)
        if returncode != 0:
            raise ConverterError(f"Command '{name}' failed (code {returncode})")


def run_job(job: Job, listener: ProgressListener) -> tuple[bool, object]:
    """Runs a job, its failure written in the log. Returns whether it succeeded, and what it returned."""
    try:
        result = job.run(listener)
    except Exception as exc:
        listener.log(f"\n[ERROR] {exc}\n")
        listener.status("Error - check the log.", 0)
        return False, None
    job.record()
    return True, result


class AudiobookJob(Job):
    """An audiobook or ebook conversion: the steps of its mode, then the character conversion if asked."""

    kind = "audiobook"

    def __init__(self, request: AudiobookRequest):
        self.request = request

    def command(self, step: Step) -> list[str]:
        request = self.request
        command = CliCommand(step.command)
        # A mode without a book keeps the cover and the title of the one in sources/ebook.
        if step.command in ("audio", "epub") or (step.command == "export" and request.mode.needs_ebook):
            command.option("--sources", paths.job_sources)
        if step.command == "epub":
            command.option("--chapters", request.chapter_numbers)
        elif step.command in ("align", "transcribe"):
            command.option("--language", request.language.id).option("--model", request.model_name)
        elif step.command == "export":
            command.flag("--all").option("--language", request.language.id)
        elif step.command == "tts":
            command.option("--voice", request.voice_id).option("--language", request.language.id)
        return command.build()

    def record(self) -> None:
        mode = self.request.mode.name.lower()  # This is standard, generate_subtitles or generate_audio.
        activity.record("conversion", self.request.language.profile.key, mode)

    def run(self, listener: ProgressListener) -> None:
        request = self.request
        audio_files = request.audio_files if request.mode.needs_audio else []
        ebook_files = request.ebook_files if request.mode.needs_ebook else []
        by_voice = request.mode is ConversionMode.GENERATE_AUDIO
        options = {
            "mode": request.mode.name,
            "language": request.language.id,
            "engine": request.voice_id if by_voice else request.model_name,
            "chapters": request.chapter_numbers,
        }
        gather_sources(audio_files, ebook_files, listener.log)
        start_conversion(options, audio_files, ebook_files, request.convert_target, listener.log)
        for step in request.mode.steps:
            listener.status(step.label + "…", step.pct)
            listener.log(f"\n{step.label}\n")
            self._run_command(self.command(step), step.command, listener)
            if step.command in ("align", "transcribe", "tts") and request.convert_target is not None:
                listener.status("Step 3.5 - Character conversion…", 45)
                listener.log("\nStep 3.5 - Character conversion\n")
                convert_srt_dir(request.language.profile.script, request.convert_target)
                listener.log("  Done.\n")
        listener.status("Done", 100)
        listener.log("\nPipeline complete.\n")


class InstallJob(Job):
    """The install of a component (python -m miningcat install-component <id>, see components.py): Whisper, an OCR
    engine, the local speech engines (offered when a language needs them)... by Settings › Components or the page
    needing it. `pytorch`: PyTorch's build (pip.CPU, pip.CUDA) when it comes with it; `uninstall`: removes it."""

    kind = "install"

    def __init__(self, engines: str, page: str = "converter", pytorch: str | None = None, uninstall: bool = False):
        self.engines = engines  # This is the component's id, and engine_install's names are components too.
        self.page = page
        self.pytorch = pytorch
        self.uninstall = uninstall

    def run(self, listener: ProgressListener) -> None:
        label = components.COMPONENTS[self.engines].label if self.engines in components.COMPONENTS else self.engines
        if self.uninstall:
            listener.status(f"Uninstalling {label}…", 10)
            self._run_command(CliCommand("uninstall-component", self.engines).build(), "uninstall-component", listener)
        else:
            listener.status(f"Installing {label} (it can take a few minutes)…", 10)
            command = CliCommand("install-component", self.engines).option("--pytorch", self.pytorch).build()
            self._run_command(command, "install-component", listener)
        listener.status("Done", 100)
        listener.log("\nUninstalled.\n" if self.uninstall else "\nInstalled.\n")


def _latest_file(directory: Path, pattern: str, exclude: str | None = None) -> Path | None:
    if not directory.exists():
        return None
    files = sorted(
        (candidate for candidate in directory.glob(pattern) if not (exclude and candidate.match(exclude))),
        key=lambda path: path.stat().st_mtime,
    )
    return files[-1] if files else None


def find_video_srt(directory: Path) -> Path | None:
    """The subtitles of the last video, for its frequency lists: the transcribed (Whisper or Qwen3-ASR) or OCR ones
    (always made, most complete) rather than the ones the platform gave; never the translated ones (in another
    language)."""
    transcribed = [
        path for path in (_latest_file(directory, "*_whisper.srt"), _latest_file(directory, "*_qwen.srt")) if path
    ]
    return (
        max(transcribed, key=lambda path: path.stat().st_mtime, default=None)
        or _latest_file(directory, "*_ocr.srt")
        or _latest_file(directory, "*.srt", exclude="*_translated_*.srt")
    )


class VideoJob(Job):
    """A video conversion (python -m miningcat video). Returns the video's subtitles."""

    kind = "video"

    def __init__(self, request: VideoRequest):
        self.request = request

    def command(self) -> list[str]:
        request = self.request
        command = (
            CliCommand("video")
            .option("--model", request.model_name)
            .option("--language", request.language.id)
            .option("--file", request.video_path)
            .option("--url", request.url)
            .option("--convert-to", request.convert_target)
            .option("--audio-track", request.audio_track)
        )
        if request.second_subtitles:
            command.option("--second-subs", "main" if request.second_from is None else request.second_from)
        if request.use_ocr:
            command.flag("--ocr").option("--ocr-fps", request.ocr_fps)
            if request.ocr_region is not None:
                command.option("--ocr-region", ",".join(str(coordinate) for coordinate in request.ocr_region))
        return command.build()

    def record(self) -> None:
        activity.record("conversion", self.request.language.profile.key, "video")

    def run(self, listener: ProgressListener) -> Path | None:
        if self.request.video_path is not None:
            listener.status("Transcribing local video…", 10)
            listener.log("\nStep 1/1 - Local video subtitles\n")
        else:
            listener.status("Downloading & transcribing video…", 10)
            listener.log("\nStep 1/1 - Video download + subtitles\n")
        self._run_command(self.command(), "video", listener)
        listener.status("Done", 100)
        listener.log("\nPipeline complete.\n")
        return find_video_srt(paths.srt)
