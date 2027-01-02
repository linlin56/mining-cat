import time

import pytest

from miningcat.application.mining import word_file, words
from miningcat.domain.words.status import WordError
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.word_repository import WordRepository

HEADER = "language,expression,reading,status,source,added,updated\n"


def saved(language: str = "zh") -> dict[str, tuple[str, str]]:
    return {word["expression"]: (word["status"], word["source"]) for word in words.list_words(language)}


def test_the_words_exported_come_back_on_another_computer():
    words.set_status("zh", "烏拉", "ㄨˋ ˙ㄌㄚ", "ignored")
    words.set_status("zh", "例子", "ㄌㄧˋ ˙ㄗ", "known", source="anki", anki_note_id=1779825867100)
    before = words.list_words()
    text = word_file.export_csv("zh")
    for word in before:
        words.set_status(word["language"], word["expression"], word["reading"], None, normalized=True)
    assert words.list_words() == []

    assert word_file.import_csv(text) == {"added": 2, "updated": 0, "kept": 0, "skipped": 0}
    identity = ("language", "expression", "reading", "status", "source")
    after = words.list_words()
    assert {tuple(word[key] for key in identity) for word in after} == {
        tuple(word[key] for key in identity) for word in before
    }
    added = {word["expression"]: word["added"] for word in after}
    assert added["例子"] == pytest.approx(1779825867, abs=1)
    assert word_file.import_csv(text) == {"added": 0, "updated": 0, "kept": 2, "skipped": 0}


def test_only_the_words_of_the_language_are_exported_and_a_taigi_reading_stays_the_same():
    words.set_status("zh", "例子", "", "known")
    words.set_status("nan", "予我", "hó--ah", "learning")
    reading = words.list_words("nan")[0]["reading"]
    text = word_file.export_csv("nan")
    assert "例子" not in text
    words.set_status("nan", "予我", reading, None, normalized=True)
    assert word_file.import_csv(text)["added"] == 1
    assert words.list_words("nan")[0]["reading"] == reading


def test_a_word_marked_by_hand_replaces_the_status_of_anki_only():
    words.set_status("zh", "健康", "", "learning", source="anki", anki_note_id=1)
    words.set_status("zh", "光線", "", "ignored")
    words.set_status("zh", "航班", "", "known", source="anki", anki_note_id=2)
    text = HEADER + "zh,健康,,known,manual,,\nzh,光線,,known,anki,,\nzh,航班,,learning,anki,,\n"
    assert word_file.import_csv(text) == {"added": 0, "updated": 1, "kept": 2, "skipped": 0}
    assert saved() == {"健康": ("known", "manual"), "光線": ("ignored", "manual"), "航班": ("known", "anki")}


def test_a_mark_with_the_same_status_as_anki_is_imported_too():
    words.set_status("zh", "健康", "", "known", source="anki", anki_note_id=1)
    assert word_file.import_csv(HEADER + "zh,健康,,known,manual,,\n")["updated"] == 1
    assert saved() == {"健康": ("known", "manual")}


@pytest.mark.parametrize(("date", "status"), [("2001-01-01T00:00:00+00:00", "ignored"), ("2099-01-01", "known")])
def test_the_last_mark_wins(date, status):
    words.set_status("zh", "空", "", "ignored")
    word_file.import_csv(HEADER + f"zh,空,,known,manual,{date},{date}\n")
    assert saved() == {"空": (status, "manual")}


def test_a_file_saved_by_a_spreadsheet_and_its_unreadable_lines():
    text = "language;expression;status\r\nzh;張;known\r\nxx;張;known\r\nzh;;known\r\nzh;空;new\r\nzh\r\n"
    assert word_file.import_csv(text) == {"added": 1, "updated": 0, "kept": 0, "skipped": 4}
    assert saved() == {"張": ("known", "manual")}


@pytest.mark.parametrize("text", ["", "hello", "word,reading\n張,\n"])
def test_another_file_is_refused(text):
    with pytest.raises(WordError, match="exported from MiningCat"):
        word_file.import_csv(text)


def test_an_imported_word_is_linked_to_its_note_at_the_next_sync():
    word_file.import_csv(HEADER + "zh,例子,ㄌㄧˋ˙ㄗ,learning,anki,,\n")
    words.apply_anki_state("zh", "例子", "ㄌㄧˋ ˙ㄗ", 42, 30)
    with database.session() as conn:
        rows = conn.execute("SELECT status, anki_note_id FROM words").fetchall()
    assert [tuple(row) for row in rows] == [("known", 42)]


def marked(status: str, day: str) -> str:
    return HEADER + f"zh,空,,{status},manual,{day},{day}\n"


def test_an_old_file_imported_late_does_not_bring_an_old_mark_back():
    # The other computer imports an old file, and exports its words.
    word_file.import_csv(marked("known", "2025-01-01"))
    text = word_file.export_csv("zh")
    # Here, the word was marked again after the old file, but before the other computer imported it.
    with database.session() as conn:
        last_month = time.time() - 30 * 24 * 3600
        conn.execute("UPDATE words SET status = 'ignored', updated = ?", (last_month,))
    assert word_file.import_csv(text)["kept"] == 1
    assert saved() == {"空": ("ignored", "manual")}


def test_a_later_mark_with_the_same_status_keeps_its_date():
    word_file.import_csv(marked("known", "2025-01-01"))
    assert word_file.import_csv(marked("known", "2025-03-01"))["kept"] == 1
    assert word_file.import_csv(marked("ignored", "2025-02-01"))["kept"] == 1
    assert saved() == {"空": ("known", "manual")}


def test_a_date_to_come_counts_as_now():
    word_file.import_csv(marked("known", "2099-01-01"))
    assert words.list_words("zh")[0]["updated"] <= time.time()


def test_the_caches_see_an_old_mark_imported():
    words.set_status("zh", "例子", "", "known")
    words.set_status("zh", "空", "", "known", source="anki", anki_note_id=1)
    words.set_status("zh", "張", "", "known")

    def signatures() -> tuple:
        with database.session() as conn:
            repository = WordRepository(conn)
            return repository.known_signature("zh"), repository.tracked_signature("zh")

    before = signatures()
    word_file.import_csv(marked("known", "2025-01-01"))
    after = signatures()
    assert before[0] != after[0] and before[1] != after[1]


def forget_all() -> None:
    with database.session() as conn:
        conn.execute("DELETE FROM words")


def readings() -> dict[str, tuple[str, str]]:
    return {word["reading"]: (word["status"], word["source"]) for word in words.list_words("zh")}


@pytest.mark.parametrize("backwards", [False, True])
def test_two_words_written_the_same_stay_two_words(backwards):
    lines = ["zh,長,,known,manual,,\n", "zh,長,ㄓㄤˇ,learning,anki,,\n"]
    text = HEADER + "".join(reversed(lines) if backwards else lines)
    both = {"": ("known", "manual"), "ㄓㄤˇ": ("learning", "anki")}
    assert word_file.import_csv(text)["added"] == 2
    assert readings() == both
    assert word_file.import_csv(text)["kept"] == 2
    assert readings() == both


def test_a_word_without_a_reading_matches_the_only_one_saved():
    words.set_status("zh", "健康", "ㄐㄧㄢˋㄎㄤ", "learning", source="anki", anki_note_id=5)
    assert word_file.import_csv(HEADER + "zh,健康,,known,manual,,\n")["updated"] == 1
    assert readings() == {"ㄐㄧㄢˋㄎㄤ": ("known", "manual")}


def test_a_mark_is_found_in_pinyin_or_zhuyin():
    words.set_status("zh", "健康", "ㄐㄧㄢˋㄎㄤ", "learning", source="anki", anki_note_id=5)
    assert word_file.import_csv(HEADER + "zh,健康,jiànkāng,known,manual,,\n")["updated"] == 1
    assert readings() == {"ㄐㄧㄢˋㄎㄤ": ("known", "manual")}


def test_a_word_listed_twice_is_imported_once():
    report = word_file.import_csv(HEADER + "zh,張,,known,,,\nzh,張,,known,,,\n")
    assert report == {"added": 1, "updated": 0, "kept": 1, "skipped": 0}


def test_a_line_repeated_never_reaches_another_word_written_the_same():
    words.set_status("zh", "長", "ㄓㄤˇ", "learning", source="anki", anki_note_id=2)
    with database.session() as conn:
        WordRepository(conn).insert("zh", "長", "", "learning", "anki", 1, None, 1.0)
    word_file.import_csv(HEADER + "zh,長,,known,manual,,\nzh,長,,known,manual,,\n")
    assert readings() == {"": ("known", "manual"), "ㄓㄤˇ": ("learning", "anki")}


@pytest.mark.parametrize("damaged", ["?", "??", "\ufffd\ufffd"])
def test_the_words_damaged_by_an_encoding_are_skipped(damaged):
    assert word_file.import_csv(HEADER + f"zh,{damaged},,known,manual,,\n")["skipped"] == 1
    assert words.list_words() == []


@pytest.mark.parametrize("date", ["", "02/01/2026 10:00"])
def test_a_mark_without_a_readable_date_never_replaces_another(date):
    words.set_status("zh", "空", "", "ignored")
    assert word_file.import_csv(HEADER + f"zh,空,,known,manual,{date},{date}\n")["kept"] == 1
    assert saved() == {"空": ("ignored", "manual")}


def test_a_word_imported_keeps_its_note_so_that_the_sync_can_forget_it():
    words.set_status("zh", "舊詞", "", "known", source="anki", anki_note_id=42)
    words.set_status("zh", "張", "", "known")
    text = word_file.export_csv("zh")
    forget_all()
    word_file.import_csv(text)
    with database.session() as conn:
        linked = WordRepository(conn).anki_linked_words()
    assert [(word["expression"], word["anki_note_id"]) for word in linked] == [("舊詞", 42)]
