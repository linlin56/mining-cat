"""An audiobook added from the reader, with a fake Whisper: each fake audio file holds the text it reads."""

import io
import random
from pathlib import Path

import pytest

pytest.importorskip("flask")

from miningcat.application.library import book_audio, book_audiobook, books
from miningcat.domain.subtitles.segment import Segment
from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web.jobs import AppState

random.seed(3)
POOL = "的一是不了人我在有他這中大來上國個到說們為子和你地出道也時年得就那要下以生會自著去之過家學對可她裡後小麼心多天而能好都然沒日於起還發成事只作當想看文無開手十用主行方又如前所本見經頭面公同三已老從動兩長知民樣現分將外但身些與高意進把法此實回二理美點月明其種聲全工己話兒者向情部正名定女問力機給等幾很業最間新什打便位因重被走電四第門相次東政海口使教西再平真聽世氣信北少關並內加化由卻代軍產入先山五太水萬市眼體別處總才場師書比住員九笑性通目華報立馬命張活難神數件安表原車白應路期叫死常提感金何更反合放做系計或司利受光王果親界及今京務制解各任至清物台象記邊共風戰干接它許八特覺望直服毛林題建南度統色字請交愛讓"
CHAPTERS = [["".join(random.choice(POOL) for _ in range(14)) + "。" for _ in range(20)] for _ in range(3)]
EDGE = 4  # This many sentences are heard at each end of a file.


class FakeSpeech:
    """Whisper: an excerpt is "<file>|<start>|<end>"; a file's text is what it reads."""

    name = "Whisper"

    def __init__(self, monkeypatch):
        self.aligned: list[tuple[str, str]] = []
        self.transcribed: list[str] = []
        monkeypatch.setattr(book_audiobook, "_models", lambda lang, precision: (self, self))
        monkeypatch.setattr(book_audiobook, "audio_duration", lambda file: 600.0)
        monkeypatch.setattr(book_audiobook, "cut_audio", lambda file, start, end, **kw: f"{file}|{start}|{end}".encode())

    def transcribe(self, audio, lang):
        content = audio.read_text(encoding="utf-8")
        if "|" in content:
            path, start, _ = content.split("|")
            sentences = Path(path).read_text(encoding="utf-8").split("。")
            heard = sentences[:EDGE] if float(start) == 0 else sentences[-EDGE - 1 :]
            return [Segment(0, 0.0, 1.0, "。".join(heard))]
        self.transcribed.append(audio.name)
        return [Segment(0, 0.0, 1.0, content)]

    def align(self, audio, text, lang):
        self.aligned.append((audio.name, text))
        return [Segment(0, 0.0, 1.0, line) for line in text.split("\n")]


@pytest.fixture(autouse=True)
def _no_addition_left(monkeypatch):
    monkeypatch.setattr(book_audiobook, "_additions", {})


@pytest.fixture
def book(tmp_path):
    text = "\n＊＊＊\n".join("\n".join(chapter) for chapter in CHAPTERS)
    return books.import_book("書.txt", text.encode("utf-8"))["id"]


def audio_files(book_id, *texts):
    folder = book_audiobook.upload_dir(book_id)
    paths = []
    for index, text in enumerate(texts):
        path = folder / f"{index + 1:02d}.mp3"
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    return paths


def test_the_files_are_found_in_the_book_and_aligned_on_it(book, monkeypatch):
    speech = FakeSpeech(monkeypatch)
    first = "這是有聲書。" + "".join(CHAPTERS[0] + CHAPTERS[1][:12])
    second = "".join(CHAPTERS[1][12:] + CHAPTERS[2])
    credits = "".join("謝謝收聽" for _ in range(20))
    # The names are in the wrong order, with 10 after 2.
    files = audio_files(book, first, second, credits)
    files[2] = files[2].rename(files[2].with_name("10.mp3"))
    done = book_audiobook.start(book, files, wait=True)
    assert done["state"] == "done", done["error"]
    assert done["transcribed"] == 1 and speech.transcribed == ["10.mp3"]
    aligned = dict(speech.aligned)
    assert aligned["01.mp3"].split("\n") == CHAPTERS[0] + CHAPTERS[1][:12]
    assert aligned["02.mp3"].split("\n") == CHAPTERS[1][12:] + CHAPTERS[2]
    assert book_audio.info(book)["tracks"] == 3
    assert not (books.book_folder(book) / book_audiobook.WORK_DIR_NAME).exists()


def test_a_few_sentences_the_end_of_a_file_missed_go_with_it(book, monkeypatch):
    speech = FakeSpeech(monkeypatch)
    # The last 2 sentences of chapter 1 are misheard at the end of the first file, but that file still reads them.
    first = "".join(CHAPTERS[0][:18]) + "嗯嗯嗯嗯嗯。" * 2
    files = audio_files(book, first, "".join(CHAPTERS[1]))
    assert book_audiobook.start(book, files, wait=True)["state"] == "done"
    assert dict(speech.aligned)["01.mp3"].split("\n") == CHAPTERS[0]


def test_errors(book, monkeypatch):
    FakeSpeech(monkeypatch)
    with pytest.raises(book_audiobook.AudioError, match="No audio file"):
        book_audiobook.start(book, [], wait=True)

    def broken(lang, precision):
        raise RuntimeError("Whisper isn't installed")

    monkeypatch.setattr(book_audiobook, "_models", broken)
    failed = book_audiobook.start(book, audio_files(book, "".join(CHAPTERS[0])), wait=True)
    assert failed["state"] == "error" and "Whisper" in failed["error"]
    assert book_audio.info(book) is None


def test_it_can_be_stopped(book, monkeypatch):
    speech = FakeSpeech(monkeypatch)
    transcribe = speech.transcribe

    def stop_at_once(audio, lang):
        book_audiobook.cancel(book)
        return transcribe(audio, lang)

    monkeypatch.setattr(speech, "transcribe", stop_at_once)
    files = audio_files(book, "".join(CHAPTERS[0]), "".join(CHAPTERS[1]))
    assert book_audiobook.start(book, files, wait=True)["state"] == "cancelled"
    assert book_audio.info(book) is None


def test_http_an_audiobook_sent_by_the_page(book, monkeypatch, tmp_path):

    speech = FakeSpeech(monkeypatch)
    monkeypatch.setattr(
        book_audiobook,
        "start",
        lambda book, files, precision, wait=False: {"files": [file.name for file in files], "precision": precision},
    )
    client = web_app.create_app(AppState()).test_client()
    info = client.get(f"/reader/api/books/{book}/audiobook").get_json()
    assert info["addition"] is None and info["precision"]["default"] in info["precision"]["values"]
    res = client.post(
        f"/reader/api/books/{book}/audiobook",
        data={"files": [(io.BytesIO(b"a"), "01.mp3"), (io.BytesIO(b"b"), "notes.txt")], "precision": "Base (default)"},
        headers={"X-MiningCat": "1"},
        content_type="multipart/form-data",
    )
    data = res.get_json()
    assert data["addition"] == {"files": ["01.mp3"], "precision": "Base (default)"}
    assert data["rejected"] == ["notes.txt"]
    assert speech.aligned == []


def test_the_book_is_taken_from_the_upload_on(book, monkeypatch):
    FakeSpeech(monkeypatch)
    book_audiobook.upload_dir(book)
    with pytest.raises(book_audiobook.AudioError, match="already being added"):
        book_audiobook.upload_dir(book)
    assert book_audiobook.addition(book)["state"] == "uploading"
    book_audiobook.abandon(book)
    assert book_audiobook.addition(book) is None
    # Each addition has its own folder.
    first = book_audiobook.upload_dir(book)
    book_audiobook.abandon(book)
    assert book_audiobook.upload_dir(book) != first and not first.exists()


def test_a_long_chapter_of_an_m4b_is_cut_in_pieces(book, monkeypatch, tmp_path):
    cut = []
    monkeypatch.setattr(
        book_audiobook,
        "probe_chapters",
        lambda file: [book_audiobook.Chapter(1, "a", 0.0, 600.0), book_audiobook.Chapter(2, "b", 600.0, 600.0 + 3 * 3600)],
    )
    monkeypatch.setattr(
        book_audiobook, "extract_chapter", lambda file, chapter, folder: cut.append((chapter.start_time, chapter.end_time)) or folder / "x"
    )
    book_audiobook._pieces([tmp_path / "book.m4b"], tmp_path)
    assert cut[0] == (0.0, 600.0) and len(cut) == 5
    assert all(end - start <= book_audiobook.MAX_FILE_S for start, end in cut) and cut[-1][1] == 600.0 + 3 * 3600


def test_the_engines_a_language_needs(book, monkeypatch):
    monkeypatch.setattr(book_audiobook, "book_language", lambda book: book_audiobook.Language.TAIGI)
    monkeypatch.setattr(book_audiobook.options, "engines_to_install", lambda lang: "taigi")
    assert "aren't installed" in book_audiobook.precisions(book)["missing"]


def test_http_the_files_in_the_order_of_their_paths(book, monkeypatch):
    received = []

    def start(book, files, precision, wait=False):
        received.extend(file.read_bytes() for file in files)
        return {}

    monkeypatch.setattr(book_audiobook, "start", start)
    client = web_app.create_app(AppState()).test_client()
    names = ["CD2/01.mp3", "CD1/10.mp3", "CD1/2.mp3"]
    res = client.post(
        f"/reader/api/books/{book}/audiobook",
        data={"files": [(io.BytesIO(name.encode()), name) for name in names]},
        headers={"X-MiningCat": "1"},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200 and received == [b"CD1/2.mp3", b"CD1/10.mp3", b"CD2/01.mp3"]


def test_http_nothing_but_files_that_arent_audio(book, monkeypatch):
    client = web_app.create_app(AppState()).test_client()
    res = client.post(
        f"/reader/api/books/{book}/audiobook",
        data={"files": [(io.BytesIO(b"x"), "book.aax")]},
        headers={"X-MiningCat": "1"},
        content_type="multipart/form-data",
    )
    assert res.status_code == 400 and "book.aax" in res.get_json()["error"]
    assert book_audiobook.addition(book) is None  # The book is free again.
    assert not list(books.book_folder(book).glob(f"{book_audiobook.WORK_DIR_NAME}*"))
