import time

import pytest

pytest.importorskip("flask")

from miningcat.application.library import book_audio, book_speech, books
from miningcat.application.mining import sentence_tts
from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web.jobs import AppState

HEADERS = {"X-MiningCat": "1"}
EDGE = "zh-TW-HsiaoChenNeural"
PAID = "zh-ElevenLabs"
BOOK = "第1章\n\n他說話很快，我們都聽不懂。今天天氣很好！\n＊＊＊\n第2章\n\n夜市很熱鬧。\n"


class FakeVoice:
    """The voices of the tests: an Edge voice and ElevenLabs' (the main one, chosen in the settings), never called."""

    def __init__(self, monkeypatch):
        self.read: list[tuple[str, str]] = []
        self.notice = ""
        self.fail = 0  # This many next calls fail.
        monkeypatch.setattr(
            sentence_tts,
            "voices",
            lambda language: {
                "voices": [{"id": EDGE, "label": "HsiaoChen"}, {"id": PAID, "label": "ElevenLabs"}],
                "default": PAID,
            },
        )
        monkeypatch.setattr(sentence_tts, "default_voice", lambda language: PAID)
        monkeypatch.setattr(sentence_tts, "synthesize", self.synthesize)

    def synthesize(self, language, text, voice, takeover=True):
        if voice == PAID:
            raise AssertionError("ElevenLabs must never be called by the tests")
        if self.fail:
            self.fail -= 1
            raise sentence_tts.TtsError("Edge is down")
        self.read.append((voice, text))
        return sentence_tts.Speech(f"MP3[{text}]".encode(), self.notice)


@pytest.fixture(autouse=True)
def _no_generation_left(monkeypatch):
    # A book imported again by another test has the same id.
    monkeypatch.setattr(book_speech, "_generations", {})
    monkeypatch.setattr(book_speech, "RETRY_PAUSE_S", 0)


@pytest.fixture
def voice(monkeypatch):
    return FakeVoice(monkeypatch)


@pytest.fixture
def book(tmp_path):
    return books.import_book("夜市.txt", BOOK.encode("utf-8"))["id"]


def test_the_default_voice_never_uses_credits(voice):
    found = book_speech.voices("zh")
    assert found["default"] == EDGE
    assert [listed_voice["paid"] for listed_voice in found["voices"]] == [False, True]


def test_chapter_sentences_are_those_the_reader_reads(book):
    assert book_speech.chapter_sentences(book, 0, "zh") == ["第1章", "他說話很快，我們都聽不懂。", "今天天氣很好！"]
    assert book_speech.readable("＊＊＊") is False and book_speech.readable("……") is False


def test_a_sentence_is_read_once_then_kept(book, voice):
    first = book_speech.sentence(book, "zh", EDGE, " 他說話很快，\n我們都聽不懂。 ")
    assert first.audio == "MP3[他說話很快， 我們都聽不懂。]".encode()
    again = book_speech.sentence(book, "zh", EDGE, "他說話很快， 我們都聽不懂。")
    assert again.audio == first.audio and len(voice.read) == 1
    assert book_speech.is_stored(book, EDGE, "他說話很快， 我們都聽不懂。")
    assert book_speech.stored(book)["sentences"] == 1
    with pytest.raises(sentence_tts.TtsError, match="no sentence"):
        book_speech.sentence(book, "zh", EDGE, "……")


def test_a_sentence_read_by_another_voice_is_not_kept(book, voice):
    voice.notice = "edge-tts isn't working right now: OmniVoice read it instead."
    assert book_speech.sentence(book, "zh", EDGE, "今天天氣很好！").notice
    assert not book_speech.is_stored(book, EDGE, "今天天氣很好！")


def test_a_long_sentence_is_read_in_pieces(book, voice):
    long = "，".join(["今天天氣很好"] * 200) + "。"
    audio = book_speech.sentence(book, "zh", EDGE, long).audio
    assert len(voice.read) > 1 and all(len(text) <= sentence_tts.MAX_CHARS for _, text in voice.read)
    assert audio.count(b"MP3[") == len(voice.read)


def test_the_whole_book_read_ahead_of_time(book, voice):
    done = book_speech.generate(book, "zh", EDGE, wait=True)
    assert done["state"] == "done" and done["total"] == done["done"] == 5
    assert all(book_speech.is_stored(book, EDGE, sentence) for chapter in (0, 1) for sentence in book_speech.chapter_sentences(book, chapter))
    # A chapter read again has nothing new to read.
    count = len(voice.read)
    assert book_speech.generate(book, "zh", EDGE, [1], wait=True)["done"] == 2
    assert len(voice.read) == count
    book_speech.remove(book)
    assert book_speech.stored(book) == {"sentences": 0, "bytes": 0}


def test_reading_ahead_of_time_tries_again_then_stops(book, voice):
    voice.fail = 1
    assert book_speech.generate(book, "zh", EDGE, [0], wait=True)["state"] == "done"
    book_speech.remove(book)
    voice.fail = 10
    failed = book_speech.generate(book, "zh", EDGE, [0], wait=True)
    assert failed["state"] == "error" and "Edge is down" in failed["error"]
    assert voice.fail == 7


@pytest.fixture
def failing_edge(monkeypatch):
    """Edge, whose next calls fail (as many as the list's first number), with OmniVoice installed (its readings)."""
    failures, taken_over = [0], []

    def edge(text, voice):
        if failures[0]:
            failures[0] -= 1
            raise RuntimeError("No audio was received")
        return b"edge"

    def omnivoice(text, language, steps):
        taken_over.append(text)
        return b"omnivoice"

    monkeypatch.setattr(sentence_tts, "voices", lambda language: {"voices": [{"id": EDGE, "label": "HsiaoChen"}]})
    monkeypatch.setattr(sentence_tts.tts, "synthesize", edge)
    monkeypatch.setattr(sentence_tts.omnivoice_tts, "installed", lambda: True)
    monkeypatch.setattr(sentence_tts.omnivoice_tts, "synthesize_mp3", omnivoice)
    return failures, taken_over


@pytest.mark.parametrize("count,state", [(2, "done"), (3, "error")])
def test_reading_ahead_of_time_tries_edge_again_even_with_omnivoice(book, failing_edge, count, state):
    failures, taken_over = failing_edge
    failures[0] = count
    job = book_speech.generate(book, "zh", EDGE, [1], wait=True)
    assert job["state"] == state and taken_over == []
    assert book_speech.is_stored(book, EDGE, "夜市很熱鬧。") == (state == "done")
    assert ("No audio was received" in job["error"]) == (state == "error")


def test_omnivoice_takes_over_at_once_for_a_sentence_heard_now(book, failing_edge):
    failures, taken_over = failing_edge
    failures[0] = 1
    speech = book_speech.sentence(book, "zh", EDGE, "夜市很熱鬧。")
    assert speech.audio == b"omnivoice" and speech.notice and taken_over == ["夜市很熱鬧。"]


def test_reading_ahead_of_time_can_be_stopped_between_two_tries(book, voice, monkeypatch):
    def stop_then_fail(language, text, voice, takeover):
        book_speech.cancel(book)
        raise sentence_tts.TtsError("Edge is down")

    monkeypatch.setattr(sentence_tts, "synthesize", stop_then_fail)
    assert book_speech.generate(book, "zh", EDGE, wait=True)["state"] == "cancelled"


def test_reading_ahead_of_time_needs_a_voice_and_chapters(book, voice):
    with pytest.raises(sentence_tts.TtsError, match="Unknown voice"):
        book_speech.generate(book, "zh", "nobody", wait=True)
    with pytest.raises(sentence_tts.TtsError, match="No chapter"):
        book_speech.generate(book, "zh", EDGE, [7], wait=True)


def test_reading_ahead_of_time_can_be_stopped(book, voice, monkeypatch):
    def stop_after_first(language, text, voice, takeover):
        book_speech.cancel(book)
        return sentence_tts.Speech(b"MP3")

    monkeypatch.setattr(sentence_tts, "synthesize", stop_after_first)
    assert book_speech.generate(book, "zh", EDGE, wait=True)["state"] == "cancelled"
    assert book_speech.generation(book)["done"] == 1


def test_reader_settings_of_reading_aloud(tmp_path):
    saved = books.save_settings({"read_rate": 3, "read_source": "voice", "read_voices": {"zh": EDGE, "x": 1}})
    assert saved["read_rate"] == 2.0 and saved["read_source"] == "voice" and saved["read_voices"] == {"zh": EDGE}
    assert books.save_settings({"read_rate": 0.1, "read_source": "nobody"})["read_rate"] == 0.5
    assert books.get_settings()["read_source"] == "voice" and books.get_settings()["read_pause"] is True


# These tests cover HTTP.


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(book_audio, "_index", book_audio._SubtitleIndex())
    app = web_app.create_app(AppState())
    app.testing = True
    return app.test_client()


def test_http_a_voice_reading_the_book(client, book, voice, monkeypatch):
    base = f"/reader/api/books/{book}/speech"
    info = client.get(base).get_json()
    assert info["default"] == EDGE and info["stored"]["sentences"] == 0 and info["generation"] is None

    res = client.post(f"{base}/sentence", json={"voice": EDGE, "text": "夜市很熱鬧。"}, headers=HEADERS)
    assert res.status_code == 200 and res.mimetype == "audio/mpeg" and res.data == "MP3[夜市很熱鬧。]".encode()
    assert "X-MiningCat-Notice" not in res.headers
    bad = client.post(f"{base}/sentence", json={"voice": EDGE, "text": "……"}, headers=HEADERS)
    assert bad.status_code == 400 and bad.get_json()["title"] == "Text-to-speech"

    voice.notice = "OmniVoice read it instead."
    res = client.post(f"{base}/sentence", json={"voice": EDGE, "text": "今天天氣很好！"}, headers=HEADERS)
    assert res.headers["X-MiningCat-Notice"] == "OmniVoice read it instead."
    voice.notice = ""

    started = client.post(f"{base}/generate", json={"voice": EDGE, "chapters": [1]}, headers=HEADERS).get_json()
    assert started["generation"]["chapters"] == 1
    for _ in range(250):  # The background thread is quick.
        state = client.get(f"{base}/generate").get_json()
        if state["generation"]["state"] != "running":
            break
        time.sleep(0.02)
    assert state["generation"]["state"] == "done"
    assert client.post(f"{base}/generate/cancel", json={}, headers=HEADERS).get_json()["generation"]["state"] == "done"
    assert client.post(f"{base}/delete", json={}, headers=HEADERS).get_json()["stored"]["sentences"] == 0


def test_http_a_chapter_read_along_with_the_book_audio(client, book, tmp_path):
    audio, srt = tmp_path / "a.mp3", tmp_path / "a.srt"
    audio.write_bytes(b"ID3 fake")
    srt.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\n第1章\n\n"
        "2\n00:00:01,000 --> 00:00:04,000\n他說話很快，我們都聽不懂。\n\n"
        "3\n00:00:04,000 --> 00:00:06,000\n今天天氣很好！\n",
        encoding="utf-8",
    )
    book_audio.attach(book, [(audio, srt)])
    sentences = book_speech.chapter_sentences(book, 0, "zh")
    res = client.post(
        f"/reader/api/books/{book}/audio/sync", json={"chapter": 0, "sentences": sentences}, headers=HEADERS
    )
    assert res.get_json()["spans"] == [
        {"track": 0, "start": 0.0, "end": 1.0},
        {"track": 0, "start": 1.0, "end": 4.0},
        {"track": 0, "start": 4.0, "end": 6.0},
    ]
    # The next chapter isn't in the audio.
    other = client.post(
        f"/reader/api/books/{book}/audio/sync", json={"chapter": 1, "sentences": ["夜市很熱鬧。"]}, headers=HEADERS
    )
    assert other.get_json()["spans"] == [None]
