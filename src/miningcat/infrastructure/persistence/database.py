import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from miningcat.config.paths import paths
from miningcat.infrastructure.persistence.schema import ADDED_COLUMNS, DATA_MIGRATIONS, SCHEMA, SCHEMA_VERSION


class Database:
    """The SQLite database of the library. Each session gets its own connection; the schema is created (and
    migrated) the first time a database file is opened."""

    def __init__(self, path: Callable[[], Path]):
        self._path = path
        self._init_lock = threading.Lock()
        self._initialized: set[str] = set()

    @property
    def path(self) -> Path:
        return self._path()

    def connect(self) -> sqlite3.Connection:
        path = self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=_BUSY_TIMEOUT_MS / 1000, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        self._initialize(conn, path)
        return conn

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        """A connection committed on success, rolled back on error, always closed."""
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def reset_cache(self) -> None:
        """Forgets which database files were initialized (tests use a new one each time)."""
        with self._init_lock:
            self._initialized.clear()

    def _initialize(self, conn: sqlite3.Connection, path: Path) -> None:
        with self._init_lock:
            if str(path) in self._initialized:
                return
            conn.executescript(SCHEMA)
            self._migrate(conn)
            conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
            conn.commit()
            stale = dictionary_statistics_stale(conn)
            self._initialized.add(str(path))
        # Out of the lock: the other sessions opening meanwhile don't wait for it.
        if stale:
            refresh_dictionary_statistics(conn)

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        for table, column, definition in ADDED_COLUMNS:
            columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            if column not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        for statement in DATA_MIGRATIONS:
            conn.execute(statement)


# How long a session waits for another one writing to the database.
_BUSY_TIMEOUT_MS = 30_000
# The tables a lookup searches by dictionary and by word.
_DICTIONARY_TABLES = ("terms", "term_meta", "kanji", "kanji_meta", "tags", "strokes")
# Rows ANALYZE reads in each index: enough to choose the right index, and 10 ms whatever the size of the library.
_ANALYSIS_LIMIT = 1000
# How long refreshing the statistics waits for another session writing: the next start refreshes them when it gave up.
_REFRESH_BUSY_TIMEOUT_MS = 200


def dictionary_statistics_stale(conn: sqlite3.Connection) -> bool:
    """Whether the statistics don't count the rows of the dictionaries imported now.
    It is so in libraries imported before imports refreshed them, and when a refresh failed after an import or a deletion."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'sqlite_stat1'").fetchone():
        return True
    stat = conn.execute("SELECT stat FROM sqlite_stat1 WHERE tbl = 'terms' AND idx = 'terms_dict'").fetchone()
    counted = (
        int(stat[0].split()[0]) if stat else 0
    )  # The first number is the row count, exact even with analysis_limit.
    return counted != conn.execute("SELECT coalesce(sum(term_count), 0) FROM dictionaries").fetchone()[0]


def refresh_dictionary_statistics(conn: sqlite3.Connection) -> None:
    """Counts the rows of the dictionary indexes, so that SQLite finds a word through the expression and reading indexes.
    Without these statistics it goes through terms_dict and reads every row of the enabled dictionaries (85 ms a lookup instead of 4).
    Committed at once, and never raises: lookups only get slower when it fails (a locked database), nothing else does."""
    try:
        conn.execute(f"PRAGMA busy_timeout = {_REFRESH_BUSY_TIMEOUT_MS}")
        conn.execute(f"PRAGMA analysis_limit = {_ANALYSIS_LIMIT}")
        for table in _DICTIONARY_TABLES:
            conn.execute(f"ANALYZE {table}")
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
    finally:
        conn.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")


def as_dict(row: sqlite3.Row) -> dict:
    return dict(row)


database = Database(lambda: paths.database)
