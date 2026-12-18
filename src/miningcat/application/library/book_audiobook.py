"""An audiobook added to a book from the reader: its files aligned on the book's text in the background, then attached
as the book's audio (book_audio.attach), as the audio of a conversion is.

The files can be split in any way: one per chapter, one per CD track, or the whole book in one .m4b (cut at its
chapter markers) or one long file (cut in pieces).
Their order is that of their names.
Each file's part of the book is found by itself, from a transcription of its first and last minutes
(domain/subtitles/audiobook_place.py): the files don't have to match the book's chapters.
The book's sentences from the first to the last one a file reads are then aligned on it, as the converter aligns a
chapter on its audio.
A file whose part of the book isn't found (credits, a narrator's introduction, a transcription too far from the book)
is transcribed instead: the reader still finds the book's sentences in it, roughly."""

import re
import shutil
import tempfile
import threading
import uuid
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

from miningcat.application.converter import options, speech_engines, transcription
from miningcat.application.converter.steps.script_conversion import normalize_whisper_script
from miningcat.application.library import book_audio
from miningcat.application.library.book_speech import chapter_sentences
from miningcat.application.library.books import book_folder, get_meta, get_prefs
from miningcat.domain.audiobook.chapter import Chapter
from miningcat.domain.languages import Language, SpeechEngine
from miningcat.domain.library.errors import AudioError
from miningcat.domain.subtitles.audiobook_place import BookText
from miningcat.domain.subtitles.sentence_search import normalize
from miningcat.infrastructure.files.srt_files import save_srt
from miningcat.infrastructure.media.audio_clip import Encoding, cut_audio
from miningcat.infrastructure.media.audio_files import AUDIO_EXTENSIONS
from miningcat.infrastructure.media.m4b import extract_chapter, probe_chapters
from miningcat.infrastructure.media.still_video import audio_duration
from miningcat.infrastructure.speech.whisper import Whisper
from miningcat.infrastructure.system import components

WORK_DIR_NAME = "audiobook.work"
# Seconds transcribed at the beginning and at the end of each file, to find what it reads.
EDGE_S = 90
# A longer file is cut in pieces of PIECE_S (Whisper aligns a whole file at once, in memory).
MAX_FILE_S = 2 * 3600
PIECE_S = 3600
# At most this many sentences between a file's last sentence found and the next file's first are read at the end of the file.
# The transcription of the file's end missed them.
GAP_SENTENCES = 3
_WAV = Encoding("wav", voice_filter=False)


def upload_dir(book_id: str) -> Path:
    """Where the files sent by the page are put: the book is taken by a new addition from now on (until start(), or
    abandon() when the upload fails). Its files are removed once the audiobook is added."""
    get_meta(book_id)
    with _additions_lock:
        busy = _additions.get(book_id)
        if busy and busy.state in BUSY:
            raise AudioError("An audiobook is already being added to this book: wait for it, or stop it.")
        # Each addition has its own folder, because the one before may still be removing its own.
        job = Addition(0, state="uploading", step="Receiving the files", work=_new_work_dir(book_id))
        _additions[book_id] = job
    folder = job.work / "upload"
    folder.mkdir(parents=True)
    return folder


def _new_work_dir(book_id: str) -> Path:
    for old in book_folder(book_id).glob(f"{WORK_DIR_NAME}*"):  # This is what a stopped MiningCat left behind.
        shutil.rmtree(old, ignore_errors=True)
    return book_folder(book_id) / f"{WORK_DIR_NAME}-{uuid.uuid4().hex[:12]}"


def abandon(book_id: str) -> None:
    """The upload failed: the book is free again."""
    with _additions_lock:
        job = _additions.get(book_id)
        if not job or job.state != "uploading":
            return
        del _additions[book_id]
    shutil.rmtree(job.work, ignore_errors=True)


def is_audio(name: str) -> bool:
    return Path(name).suffix.lower().lstrip(".") in AUDIO_EXTENSIONS


def book_language(book_id: str) -> Language | None:
    """The language variant of the book (its characters chosen in the reader, else the ones detected)."""
    return Language.for_tag(get_prefs(book_id).get("language") or get_meta(book_id).get("language"))


def precisions(book_id: str) -> dict:
    """The speech models offered to align the book: {values, default, missing} (missing: what to install first)."""
    lang = book_language(book_id)
    if lang is None:
        return {"values": [], "default": "", "missing": "MiningCat can't align a book in this language."}
    values = options.precision_values_for(lang, aligning=True)
    default = options.DEFAULT_PRECISION if options.DEFAULT_PRECISION in values else values[0]
    whisper = lang.profile.aligner is not SpeechEngine.MMS
    missing = speech_engines.MISSING_SPEECH if whisper and not components.installed(components.SPEECH) else ""
    if not missing and options.engines_to_install(lang):
        missing = f"The speech engines of {lang.profile.label} aren't installed: install them in Settings › Components first."
    return {"values": values, "default": default, "missing": missing}


# This section reads the book's text.


@dataclass
class _Book:
    sentences: list[str]
    starts: list[int]  # This is where each sentence begins in the text.
    text: BookText

    def sentence_at(self, pos: int) -> int:
        return max(0, bisect_right(self.starts, pos) - 1)


def _book(book_id: str, language: str) -> _Book:
    """The sentences of the whole book, as the reader reads them aloud (book_speech.chapter_sentences)."""
    sentences = [sentence for chapter in range(len(get_meta(book_id)["chapters"])) for sentence in chapter_sentences(book_id, chapter, language)]
    starts, parts, at = [], [], 0
    for sentence in sentences:
        starts.append(at)
        parts.append(normalize(sentence, language))
        at += len(parts[-1])
    return _Book(sentences, starts, BookText("".join(parts), language))


# This section cuts the files.


def natural_key(name: str) -> list:
    """The order of the files: CD1/01.mp3, CD1/2.mp3, CD1/10.mp3, CD2/01.mp3."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def _spans(start: float, end: float) -> list[tuple[float, float]]:
    """A span of a file, cut in pieces of PIECE_S when it's longer than MAX_FILE_S."""
    if end - start <= MAX_FILE_S:
        return [(start, end)]
    count = int((end - start) // PIECE_S) + 1
    step = (end - start) / count
    return [(start + index * step, start + (index + 1) * step) for index in range(count)]


def _pieces(files: list[Path], work: Path) -> list[Path]:
    """The files in their order: an .m4b cut at its chapter markers, a long file (or chapter) cut in pieces."""
    out = []
    for index, audio_file in enumerate(files):
        markers = probe_chapters(audio_file) if audio_file.suffix.lower() == ".m4b" else []
        spans = [span for marker in markers for span in _spans(marker.start_time, marker.end_time)]
        if not markers:
            spans = _spans(0.0, audio_duration(audio_file))
            if len(spans) == 1:
                out.append(audio_file)
                continue
        folder = work / f"pieces{index:03d}"
        folder.mkdir(parents=True, exist_ok=True)
        out += [
            extract_chapter(audio_file, Chapter(piece_index + 1, f"{audio_file.stem} {piece_index + 1}", start, end), folder) for piece_index, (start, end) in enumerate(spans)
        ]
    return out


def _heard(transcriber, audio: Path, start: float, end: float, lang: Language, language: str) -> str:
    """What's heard in a span of the file, normalized."""
    with tempfile.TemporaryDirectory() as folder:
        wav = Path(folder) / "edge.wav"
        wav.write_bytes(cut_audio(audio, start, end, before=0, after=0, encoding=_WAV))
        segments = transcription.transcribe(transcriber, wav, lang)
    return normalize(" ".join(segment.text for segment in segments), language)


@dataclass
class _Place:
    first: int  # These are the sentences of the book.
    last: int


def _place(book: _Book, transcriber, audio: Path, lang: Language, language: str, after: int) -> _Place | None:
    """The sentences of the book the file reads: from the one its beginning is in to the one its end is in."""
    duration = audio_duration(audio)
    if duration <= 2 * EDGE_S + 30:
        heard = _heard(transcriber, audio, 0, duration, lang, language)
        found = book.text.locate(heard, after) or book.text.locate(heard)
        return _Place(book.sentence_at(found[0]), book.sentence_at(found[1] - 1)) if found else None
    head_heard = _heard(transcriber, audio, 0, EDGE_S, lang, language)
    head = book.text.locate(head_heard, after) or book.text.locate(head_heard)
    if head is None:
        return None
    tail = book.text.locate(_heard(transcriber, audio, duration - EDGE_S, duration, lang, language), head[0])
    if tail is None:
        return None
    first, last = book.sentence_at(head[0]), book.sentence_at(tail[1] - 1)
    return _Place(first, last) if last >= first else None


# This section runs the work in the background.


@dataclass
class Addition:
    """An audiobook being added to a book (one at a time per book)."""

    files: int
    step: str = "Getting the files ready"
    done: int = 0  # This counts the files done in the step.
    total: int = 0
    state: str = "running"  # The state is uploading, running, done, cancelled or error.
    error: str = ""
    transcribed: int = 0  # These files were not found in the book and were transcribed instead.
    work: Path = Path()  # This is the addition's own folder in the book's folder.
    stop: threading.Event = field(default_factory=threading.Event)

    def snapshot(self) -> dict:
        return {
            "files": self.files,
            "step": self.step,
            "done": self.done,
            "total": self.total,
            "state": self.state,
            "error": self.error,
            "transcribed": self.transcribed,
        }


# The states of an addition that hold the book: its files being received, or aligned.
BUSY = ("uploading", "running")
_additions: dict[str, Addition] = {}
_additions_lock = threading.Lock()


def addition(book_id: str) -> dict | None:
    with _additions_lock:
        job = _additions.get(book_id)
        return job.snapshot() if job else None


def start(book_id: str, files: list[Path], precision: str | None = None, wait: bool = False) -> dict:
    """Aligns the audio files on the book, then makes them its audio, in the background (wait: here)."""
    """`files`: in their order, in the folder of upload_dir()."""
    files = [file for file in files if is_audio(file.name)]
    lang = book_language(book_id)
    if not files or lang is None:
        abandon(book_id)
        if not files:
            raise AudioError("No audio file: add the audiobook's MP3, M4A, M4B... files.")
        raise AudioError("MiningCat can't align a book in this language.")
    with _additions_lock:
        job = _additions.get(book_id)
        if not job or job.state != "uploading":
            raise AudioError("The files of the audiobook weren't received: add them again.")
        job.files, job.state, job.step = len(files), "running", "Getting the files ready"
    thread = threading.Thread(
        target=_run, args=(book_id, files, lang, precision, job), daemon=True, name="book-audiobook"
    )
    thread.start()
    if wait:
        thread.join()
    return job.snapshot()


def cancel(book_id: str) -> None:
    with _additions_lock:
        job = _additions.get(book_id)
    if job and job.state == "running":
        job.stop.set()


def _models(lang: Language, precision: str | None):
    """The aligner and the transcriber of the language: the same Whisper model when both are Whisper."""
    aligner = speech_engines.load_aligner(options.model_for(precision, lang, aligning=True), lang)
    model = options.model_for(precision, lang)
    if isinstance(aligner, Whisper) and speech_engines.transcriber_engine(model, lang) is SpeechEngine.WHISPER:
        return aligner, aligner
    return aligner, speech_engines.load_transcriber(model, lang)


def _run(book_id: str, files: list[Path], lang: Language, precision: str | None, job: Addition) -> None:
    work = job.work
    language = lang.profile.key
    state, error = "cancelled", ""

    try:
        audio = _pieces(files, work)
        book = _book(book_id, language)
        if not book.sentences:
            raise AudioError("This book has no text to align.")
        job.step, job.total = "Loading the speech model", 0
        aligner, transcriber = _models(lang, precision)

        job.step, job.done, job.total = "Finding what each file reads", 0, len(audio)
        places: list[_Place | None] = []
        after = 0
        for audio_file in audio:
            if job.stop.is_set():
                return
            place = _place(book, transcriber, audio_file, lang, language, after)
            places.append(place)
            if place:
                after = book.starts[place.first]
            job.done += 1
        # A file's end was too short to find these sentences before the next file's first one.
        for index in range(len(places) - 1):
            here, nxt = places[index], places[index + 1]
            if here and nxt and 0 < nxt.first - here.last - 1 <= GAP_SENTENCES:
                here.last = nxt.first - 1

        job.step, job.done = "Aligning the book on the audio", 0
        pairs = []
        for index, (audio_file, place) in enumerate(zip(audio, places)):
            if job.stop.is_set():
                return
            srt = work / "srt" / f"{index:03d}.srt"
            if place:
                text = "\n".join(book.sentences[place.first : place.last + 1])
                segments, _ = transcription.align_text(aligner, audio_file, text, lang)
                save_srt(segments, srt)
            else:
                save_srt(transcription.transcribe(transcriber, audio_file, lang), srt)
                normalize_whisper_script(srt, lang)
                job.transcribed += 1
            pairs.append((audio_file, srt))
            job.done += 1
        if job.stop.is_set():
            return
        book_audio.attach(book_id, pairs)
        state = "done"
    except Exception as exc:  # Whisper missing, a file ffmpeg can't read, the book removed meanwhile...
        state, error = "error", str(exc) or exc.__class__.__name__
    finally:
        # The addition is over once its folder is removed.
        shutil.rmtree(work, ignore_errors=True)
        job.error, job.state = error, state
