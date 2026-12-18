from pathlib import Path

from miningcat.application import activity
from miningcat.domain.languages import Language
from miningcat.domain.subtitles.punctuation import (
    fix_leading_punct,
    fix_trailing_opening_punct,
    prepare_text,
    restore_opening_punct,
)
from miningcat.domain.subtitles.segment import Segment


def _fix_punctuation(segs: list[Segment], lang: Language) -> list[Segment]:
    return fix_trailing_opening_punct(fix_leading_punct(segs, lang), lang)


def align_chapter(aligner, audio_file: Path, text_file: Path, lang: Language) -> tuple[list[Segment], int]:
    """The subtitles of a chapter: its text aligned on its audio (by speech_engines.load_aligner's model). Also
    returns the length of the text."""
    return align_text(aligner, audio_file, text_file.read_text(encoding="utf-8"), lang)


def align_text(aligner, audio_file: Path, text: str, lang: Language) -> tuple[list[Segment], int]:
    """The subtitles of an audio file: the text it reads aligned on it. Also returns the length of the text."""
    chapter_text = prepare_text(text.strip(), lang)
    segs = _fix_punctuation(aligner.align(audio_file, chapter_text, lang), lang)
    return restore_opening_punct(segs, chapter_text, lang), len(chapter_text)


def transcribe(transcriber, audio_file: Path, lang: Language) -> list[Segment]:
    """The subtitles of an audio file transcribed by speech_engines.load_transcriber's model."""
    segments = _fix_punctuation(transcriber.transcribe(audio_file, lang), lang)
    activity.record("transcription", lang.profile.key, transcriber.name)
    return segments
