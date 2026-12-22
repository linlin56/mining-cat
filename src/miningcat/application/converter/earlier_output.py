"""The files of output/ made by an earlier conversion: the steps skip the chapters already done, which is only right when
the same conversion starts again."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from miningcat.application.converter.steps.ebook_extraction import MANIFEST_NAME
from miningcat.config.paths import paths
from miningcat.infrastructure.files.fingerprint import fingerprint
from miningcat.infrastructure.files.json_files import read_json, write_json
from miningcat.infrastructure.media.audio_files import glob_audio_files


def start_conversion(
    options: dict,
    audio_files: list[Path],
    ebook_files: list[Path],
    convert_target: str | None = None,
    log: Callable[[str], None] = print,
) -> None:
    """Keeps the chapters already done when the last conversion had the same options and files, so that it goes on where
    it stopped. Else they are set aside, with their subtitles and videos."""
    conversion = {
        **options,
        "audio": [[file.name, fingerprint(file)] for file in audio_files],
        "ebook": [[file.name, fingerprint(file)] for file in ebook_files],
    }
    last = read_json(paths.conversion, {})
    # Subtitles not converted yet can still be, but the ones already converted to another script can't be used again.
    same_script = last.get("convert_target") in (None, convert_target)
    if last.get("conversion") != conversion or not same_script:
        folder = set_aside(_chapter_files({file.stem for file in audio_files}))
        if folder:
            log(f"The files of the earlier conversion were moved to {folder}\n")
        # These come from the earlier book: its titles, and the pictures of its videos.
        for file in [*paths.temp.glob("video_frame_*.png"), paths.temp / MANIFEST_NAME]:
            file.unlink(missing_ok=True)
    write_json(paths.conversion, {"conversion": conversion, "convert_target": convert_target})


def _chapter_files(stems: set[str]) -> list[Path]:
    """The chapters' audio, subtitles and videos. The other subtitles and videos are the ones of the Subtitles page.
    `stems`: the names of the chapters to come, whose subtitles may be left without their audio."""
    audio = glob_audio_files(paths.chapters_audio) if paths.chapters_audio.exists() else []
    stems = stems | {file.stem for file in audio}
    subtitles = [file for file in paths.srt.glob("*.srt") if file.stem in stems or file.match("chapter_*.srt")]
    return [*audio, *subtitles, *paths.final.glob("chapter_*.mp4")]


def set_aside(files: list[Path]) -> Path | None:
    """Moves files to a folder of their own in output/earlier. They are kept, because a voice that uses credits may have
    read them. Returns the folder, or None without files."""
    if not files:
        return None
    # The microseconds give each call its own folder, so no file replaces another of the same name.
    folder = paths.earlier / f"{datetime.now():%Y-%m-%d_%H%M%S_%f}"
    folder.mkdir(parents=True)
    for file in files:
        file.rename(folder / file.name)
    return folder
