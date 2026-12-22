"""A book read aloud in the reader by a voice, sentence by sentence.

Each sentence is read once (when it's first heard, or ahead of time for a chapter or the whole book) and kept in the
book's folder, by voice: reading it again, at any speed, costs nothing.
The reader and the generation ahead of time cut the chapters into the same sentences (domain/text/sentences.py, and
static/components/sentences.js), so that the sentences generated ahead of time are the ones the reader asks for."""

import hashlib
import re
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path

from miningcat.application.library.books import book_folder, chapter_text, get_meta
from miningcat.application.mining import sentence_tts
from miningcat.application.mining.sentence_tts import TtsError
from miningcat.domain.subtitles.sentence_search import normalize
from miningcat.domain.text.sentences import sentence_spans, split_sentences
from miningcat.infrastructure.speech import elevenlabs_tts

SPEECH_DIR_NAME = "speech"
# A failed sentence is tried again this many times while generating ahead of time (edge-tts fails now and then).
RETRIES = 2
RETRY_PAUSE_S = 1


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _speech_dir(book_id: str) -> Path:
    return book_folder(book_id) / SPEECH_DIR_NAME


def _voice_dir(book_id: str, voice: str) -> Path:
    return _speech_dir(book_id) / re.sub(r"[^A-Za-z0-9_.-]", "_", voice)


def _path(book_id: str, voice: str, text: str) -> Path:
    return _voice_dir(book_id, voice) / f"{hashlib.sha1(text.encode('utf-8')).hexdigest()[:24]}.mp3"


def is_paid(voice: str) -> bool:
    """Whether reading with the voice uses credits (ElevenLabs)."""
    return elevenlabs_tts.is_voice(voice)


def voices(language: str) -> dict:
    """{voices: [{id, label, paid}], default}: the voices of the language. A book is long: the default is never a voice
    that uses credits, even the main one."""
    found = sentence_tts.voices(language)["voices"]
    chosen = sentence_tts.default_voice(language)
    free = [voice["id"] for voice in found if not is_paid(voice["id"])]
    default = chosen if chosen in free else (free[0] if free else "")
    return {"voices": [{**voice, "paid": is_paid(voice["id"])} for voice in found], "default": default}


def readable(sentence: str, language: str = "") -> bool:
    """Whether a sentence has anything to read (not only punctuation, like ＊＊＊ or ……)."""
    return bool(normalize(sentence, language))


def chapter_sentences(book_id: str, chapter: int, language: str = "") -> list[str]:
    """The sentences of a chapter the reader reads aloud, in order."""
    text = chapter_text(book_id, chapter)
    sentences = (_clean(text[start:end]) for start, end in sentence_spans(text))
    return [sentence for sentence in sentences if readable(sentence, language)]


def _pieces(text: str) -> list[str]:
    """The text cut into pieces a voice reads at once (a sentence of the reader can be a whole paragraph)."""
    if len(text) <= sentence_tts.MAX_CHARS:
        return [text]
    pieces = []
    for part in split_sentences(text, sentence_tts.MAX_CHARS // 2):
        pieces += [part[start : start + sentence_tts.MAX_CHARS] for start in range(0, len(part), sentence_tts.MAX_CHARS)]
    return pieces


@dataclass
class Speech:
    audio: bytes  # The audio is MP3.
    notice: str = ""  # This says why another voice read it, and then it is not kept.


# A sentence is read once even when the reader and the generation ahead of time ask for it together.
_locks = [threading.Lock() for _ in range(32)]


def _lock_of(path: Path) -> threading.Lock:
    return _locks[hash(path) % len(_locks)]


def sentence(book_id: str, language: str, voice: str, text: str, takeover: bool = True) -> Speech:
    """The sentence read by the voice: read once, then kept. `takeover`: another voice may read it when this one fails."""
    get_meta(book_id)
    text = _clean(text)
    if not readable(text, language):
        raise TtsError("There's no sentence to read.")
    path = _path(book_id, voice, text)
    with _lock_of(path):
        if path.is_file():
            return Speech(path.read_bytes())
        audio, notice = b"", ""
        for piece in _pieces(text):
            speech = sentence_tts.synthesize(language, piece, voice, takeover)
            audio += speech.audio
            notice = notice or speech.notice
        if notice:  # Another voice read it, so it is not kept as this voice's.
            return Speech(audio, notice)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(audio)
        tmp.replace(path)
        return Speech(audio)


def is_stored(book_id: str, voice: str, text: str) -> bool:
    return _path(book_id, voice, _clean(text)).is_file()


def stored(book_id: str) -> dict:
    """What the voices read of the book so far: {"sentences", "bytes"}."""
    files = list(_speech_dir(book_id).glob("*/*.mp3"))
    return {"sentences": len(files), "bytes": sum(file.stat().st_size for file in files)}


def remove(book_id: str) -> None:
    cancel(book_id)
    shutil.rmtree(_speech_dir(book_id), ignore_errors=True)


# This section reads the book ahead of time.


@dataclass
class Generation:
    """Chapters read ahead of time by a voice, in the background (one generation per book at a time)."""

    voice: str
    chapters: list[int]
    total: int = 0  # This counts the sentences.
    done: int = 0
    state: str = "running"  # The state is running, done, cancelled or error.
    error: str = ""
    stop: threading.Event = field(default_factory=threading.Event)

    def snapshot(self) -> dict:
        return {
            "voice": self.voice,
            "chapters": len(self.chapters),
            "total": self.total,
            "done": self.done,
            "state": self.state,
            "error": self.error,
        }


_generations: dict[str, Generation] = {}
_generations_lock = threading.Lock()


def generation(book_id: str) -> dict | None:
    with _generations_lock:
        job = _generations.get(book_id)
        return job.snapshot() if job else None


def generate(book_id: str, language: str, voice: str, chapters: list[int] | None = None, wait: bool = False) -> dict:
    """Reads the chapters (all of them: None) ahead of time, in the background (wait: here)."""
    meta = get_meta(book_id)
    count = len(meta["chapters"])
    chapters = list(range(count)) if chapters is None else sorted({chapter for chapter in chapters if 0 <= chapter < count})
    if not chapters:
        raise TtsError("No chapter to read.")
    if voice not in {known_voice["id"] for known_voice in sentence_tts.voices(language)["voices"]}:
        raise TtsError(f"Unknown voice: {voice!r}")
    with _generations_lock:
        running = _generations.get(book_id)
        if running and running.state == "running":
            raise TtsError("This book is already being read ahead of time: wait for it, or stop it.")
        job = Generation(voice, chapters)
        _generations[book_id] = job
    thread = threading.Thread(target=_run, args=(book_id, language, job), daemon=True, name="book-speech")
    thread.start()
    if wait:
        thread.join()
    return job.snapshot()


def cancel(book_id: str) -> None:
    with _generations_lock:
        job = _generations.get(book_id)
    if job and job.state == "running":
        job.stop.set()


def _run(book_id: str, language: str, job: Generation) -> None:
    try:
        todo = [todo_sentence for chapter in job.chapters for todo_sentence in chapter_sentences(book_id, chapter, language)]
        job.total = len(todo)
        for text in todo:
            for attempt in range(RETRIES + 1):
                if job.stop.is_set():
                    job.state = "cancelled"
                    return
                try:
                    # What another voice reads isn't kept, so only this voice is of use here.
                    sentence(book_id, language, job.voice, text, takeover=False)
                    break
                except TtsError:
                    if attempt == RETRIES:
                        raise
                    job.stop.wait(RETRY_PAUSE_S)
            job.done += 1
        job.state = "done"
    except Exception as exc:  # The voice may fail, or the book may be removed meanwhile.
        job.error = str(exc)
        job.state = "error"
