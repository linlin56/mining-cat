import json
import sqlite3
import zipfile

from miningcat.application.mining import dictionaries
from miningcat.infrastructure.persistence.database import database

TERMS_QUERY = "SELECT * FROM terms WHERE dict_id IN (?) AND (expression IN (?, ?) OR reading IN (?, ?))"


def import_dictionary(path, title):
    terms = [[f"詞{index}", f"ㄘˊ{index}", "", "", 0, [f"word {index}"], 0, ""] for index in range(50)]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("index.json", json.dumps({"title": title, "revision": "1", "format": 3}))
        archive.writestr("term_bank_1.json", json.dumps(terms, ensure_ascii=False))
    return dictionaries.import_dictionary(path, "zh")


def terms_plan() -> str:
    with database.session() as conn:
        rows = conn.execute(f"EXPLAIN QUERY PLAN {TERMS_QUERY}", (1, "詞1", "詞", "詞1", "詞")).fetchall()
    return " | ".join(row["detail"] for row in rows)


def test_a_lookup_goes_through_the_expression_index_after_an_import(tmp_path):
    import_dictionary(tmp_path / "a.zip", "Dict A")

    plan = terms_plan()
    assert "terms_expression" in plan
    assert "terms_dict" not in plan


def test_deleting_a_dictionary_refreshes_the_statistics(tmp_path):
    import_dictionary(tmp_path / "a.zip", "Dict A")
    second = import_dictionary(tmp_path / "b.zip", "Dict B")

    dictionaries.delete_dictionary(second["id"])

    with database.session() as conn:
        stat = conn.execute("SELECT stat FROM sqlite_stat1 WHERE idx = 'terms_expression'").fetchone()["stat"]
    assert stat.split()[0] == "50"  # These are the rows of Dict A alone.


class RefusedAnalyze:
    """Every connection opened meanwhile refuses ANALYZE, as when another process holds the database."""

    def __init__(self, monkeypatch):
        self.refused = True
        connect = sqlite3.connect

        def refusing_connect(*args, **kwargs):
            conn = connect(*args, **kwargs)
            conn.set_authorizer(self._authorize)
            return conn

        monkeypatch.setattr(sqlite3, "connect", refusing_connect)

    def _authorize(self, action, *_args):
        return sqlite3.SQLITE_DENY if self.refused and action == sqlite3.SQLITE_ANALYZE else sqlite3.SQLITE_OK


def terms_counted() -> int:
    with database.session() as conn:
        return int(conn.execute("SELECT stat FROM sqlite_stat1 WHERE idx = 'terms_dict'").fetchone()["stat"].split()[0])


def test_a_failed_statistics_refresh_keeps_the_import(tmp_path, monkeypatch):
    import_dictionary(tmp_path / "a.zip", "Dict A")
    RefusedAnalyze(monkeypatch)

    imported = import_dictionary(tmp_path / "b.zip", "Dict B")

    assert imported["title"] in [dictionary["title"] for dictionary in dictionaries.list_dictionaries()]


def test_a_failed_statistics_refresh_keeps_the_deletion(tmp_path, monkeypatch):
    imported = import_dictionary(tmp_path / "a.zip", "Dict A")
    RefusedAnalyze(monkeypatch)

    dictionaries.delete_dictionary(imported["id"])

    assert dictionaries.list_dictionaries() == []


def test_a_failed_statistics_refresh_is_done_again_at_the_next_start(tmp_path, monkeypatch):
    import_dictionary(tmp_path / "a.zip", "Dict A")
    refusal = RefusedAnalyze(monkeypatch)
    import_dictionary(tmp_path / "b.zip", "Dict B")
    assert terms_counted() == 50  # Dict A is counted alone, since the refresh after Dict B failed.

    refusal.refused = False
    database.reset_cache()  # This is as when MiningCat starts again.

    assert terms_counted() == 100


def test_a_library_without_statistics_gets_them_when_opened(tmp_path):
    import_dictionary(tmp_path / "a.zip", "Dict A")
    with database.session() as conn:
        conn.execute("DROP TABLE sqlite_stat1")
    database.reset_cache()  # This is as when MiningCat starts again.

    plan = terms_plan()
    assert "terms_expression" in plan
    assert "terms_dict" not in plan
