"""Step 1 of an audiobook: its audio files become chapters in output/chapters_audio."""

import json
import shutil
from pathlib import Path

from tqdm import tqdm

from miningcat.application.converter.earlier_output import set_aside
from miningcat.application.converter.errors import ConverterError
from miningcat.config.paths import paths
from miningcat.domain.audiobook.chapter import Chapter, format_timestamp
from miningcat.domain.audiobook.source_mode import AudioSourceMode
from miningcat.infrastructure.media.audio_files import glob_audio_files
from miningcat.infrastructure.media.m4b import extract_chapter, probe_chapters


def detect_audio_mode(folder: Path | None = None) -> tuple[AudioSourceMode, list[Path]]:
    """How the files of a folder (sources/audiobook by default) are split into chapters."""
    folder = folder or paths.audiobook
    files = glob_audio_files(folder)
    if not files:
        raise ConverterError(f"No audio file found in {folder}")
    return AudioSourceMode.of(files), files


def print_chapters(chapters: list[Chapter], m4b_path: Path) -> None:
    total = sum(chapter.duration for chapter in chapters)
    print(f"\nFile     : {m4b_path.name}")
    print(f"Chapters : {len(chapters)}")
    print(f"Total    : {format_timestamp(total)}\n")
    print(f"  {'#':>4}  {'Start':>10}  {'End':>10}  {'Duration':>10}  Title")
    print("  " + "-" * 70)
    for chapter in chapters:
        print(
            f"  {chapter.index:>4}  {chapter.start_str:>10}  {chapter.end_str:>10}  {format_timestamp(chapter.duration):>10}  {chapter.title}"
        )
    print()


def save_chapters_json(chapters: list[Chapter], output_dir: Path) -> Path:
    data = [
        {
            "index": chapter.index,
            "title": chapter.title,
            "start_time": chapter.start_time,
            "end_time": chapter.end_time,
            "slug": chapter.slug,
        }
        for chapter in chapters
    ]
    out = output_dir / "chapters.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Chapters saved: {out}")
    return out


def extract_all_chapters(m4b_path: Path, chapters: list[Chapter], output_dir: Path) -> list[Path]:
    """Cuts the chapters of an .m4b file into separate audio files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Extracting {len(chapters)} chapters to {output_dir}/\n")
    return [extract_chapter(m4b_path, chapter, output_dir) for chapter in tqdm(chapters, unit="chapter")]


def copy_audio_chapters(audio_files: list[Path], output_dir: Path) -> list[Path]:
    """Several audio files are one chapter each: they're copied as they are."""
    output_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    print(f"{len(audio_files)} audio files found - multi-chapter mode\n")
    for src in audio_files:
        dst = output_dir / src.name
        if not dst.exists():
            # A copy cut short must not pass for a chapter already done.
            partial = dst.with_name(dst.name + ".part")
            shutil.copy2(src, partial)
            partial.replace(dst)
            print(f"  Copied: {src.name}")
        else:
            print(f"  Already present: {src.name}")
        copied.append(dst)
    return copied


def _set_aside_other_chapters(chapters: list[Path]) -> None:
    """Moves the chapters of an earlier run out of output/chapters_audio, where the next steps take every file."""
    names = {chapter.name for chapter in chapters}
    others = [file for file in glob_audio_files(paths.chapters_audio) if file.name not in names]
    folder = set_aside(others)
    if folder:
        print(f"  {len(others)} audio file(s) of an earlier run moved to {folder}")


def _copy_files(mode: AudioSourceMode, audio_files: list[Path], dry_run: bool) -> None:
    if mode is AudioSourceMode.MULTI_AUDIO:
        print(f"Mode: multi-audio ({len(audio_files)} files = {len(audio_files)} chapters)")
    else:
        print("Mode: single-audio (treated as one chapter)")
    for audio_file in audio_files:
        print(f"  {audio_file.name}")
    print()
    if dry_run:
        print("Dry-run: no files copied.")
        return
    copied = copy_audio_chapters(audio_files, paths.chapters_audio)
    _set_aside_other_chapters(copied)
    print(
        f"\n{len(copied)} {'chapters' if mode is AudioSourceMode.MULTI_AUDIO else 'chapter'} ready in {paths.chapters_audio}/"
    )


def _split_m4b(m4b_path: Path, dry_run: bool) -> None:
    print(f"Analysing {m4b_path.name} ...")
    chapters = probe_chapters(m4b_path)
    if not chapters:
        raise ConverterError("No chapters found in the .m4b file.")
    print_chapters(chapters, m4b_path)
    if dry_run:
        print("Dry-run: no files extracted.")
        return
    # The chapters' metadata is kept for later steps.
    paths.temp.mkdir(parents=True, exist_ok=True)
    save_chapters_json(chapters, paths.temp)
    extracted = extract_all_chapters(m4b_path, chapters, paths.chapters_audio)
    _set_aside_other_chapters(extracted)
    print(f"\n{len(extracted)} chapters extracted to {paths.chapters_audio}/")


def run(dry_run: bool = False, folder: Path | None = None) -> None:
    """Copies the audio files of a folder (sources/audiobook by default), or cuts its .m4b file by chapter, into
    output/chapters_audio."""
    mode, audio_files = detect_audio_mode(folder)
    if mode is AudioSourceMode.SINGLE_M4B:
        _split_m4b(audio_files[0], dry_run)
    else:
        _copy_files(mode, audio_files, dry_run)
