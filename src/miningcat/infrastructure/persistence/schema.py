"""The tables of the library database."""

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Imported Yomitan dictionaries. `priority`: lower comes first in lookup results.
CREATE TABLE IF NOT EXISTS dictionaries (
    id              INTEGER PRIMARY KEY,
    title           TEXT NOT NULL,
    revision        TEXT,
    language        TEXT NOT NULL,        -- language of the headwords: ja, zh, yue, ko, fr...
    target_language TEXT,
    author          TEXT,
    url             TEXT,
    description     TEXT,
    attribution     TEXT,
    enabled         INTEGER NOT NULL DEFAULT 1,
    priority        INTEGER NOT NULL DEFAULT 0,
    term_count      INTEGER NOT NULL DEFAULT 0,
    meta_count      INTEGER NOT NULL DEFAULT 0,
    kanji_count     INTEGER NOT NULL DEFAULT 0,
    stroke_count    INTEGER NOT NULL DEFAULT 0,
    stroke_standard TEXT NOT NULL DEFAULT '',  -- a stroke order's standard (taiwan, japan...); '' otherwise
    imported        REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS terms (
    id         INTEGER PRIMARY KEY,
    dict_id    INTEGER NOT NULL REFERENCES dictionaries(id) ON DELETE CASCADE,
    expression TEXT NOT NULL,
    reading    TEXT NOT NULL,
    def_tags   TEXT NOT NULL DEFAULT '',
    rules      TEXT NOT NULL DEFAULT '',  -- parts of speech used by deinflection (v5, v1, adj-i...)
    score      INTEGER NOT NULL DEFAULT 0,
    glossary   TEXT NOT NULL,             -- JSON, as in the dictionary (strings or structured content)
    sequence   INTEGER,
    term_tags  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS terms_expression ON terms(expression);
CREATE INDEX IF NOT EXISTS terms_reading ON terms(reading);
CREATE INDEX IF NOT EXISTS terms_dict ON terms(dict_id);

-- Frequency / pitch / IPA data (term_meta_bank).
CREATE TABLE IF NOT EXISTS term_meta (
    dict_id    INTEGER NOT NULL REFERENCES dictionaries(id) ON DELETE CASCADE,
    expression TEXT NOT NULL,
    mode       TEXT NOT NULL,
    data       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS term_meta_expression ON term_meta(expression);
CREATE INDEX IF NOT EXISTS term_meta_dict ON term_meta(dict_id);

-- Single characters (kanji_bank): readings and meanings of 字 / 漢字. For Chinese dictionaries,
-- `onyomi` holds the pinyin (or jyutping) and `kunyomi` is empty.
CREATE TABLE IF NOT EXISTS kanji (
    dict_id   INTEGER NOT NULL REFERENCES dictionaries(id) ON DELETE CASCADE,
    character TEXT NOT NULL,
    onyomi    TEXT NOT NULL DEFAULT '',
    kunyomi   TEXT NOT NULL DEFAULT '',
    tags      TEXT NOT NULL DEFAULT '',
    meanings  TEXT NOT NULL,              -- JSON list of strings
    stats     TEXT NOT NULL DEFAULT '{}'  -- JSON: stroke count, grade, JLPT level...
);
CREATE INDEX IF NOT EXISTS kanji_character ON kanji(character);
CREATE INDEX IF NOT EXISTS kanji_dict ON kanji(dict_id);

-- The stroke order of characters, installed in one click (infrastructure/dictionaries/strokes.py); its standard is
-- its dictionary's (domain/dictionary/stroke_orders.py). `data`: JSON, Hanzi Writer's {"strokes", "medians"} or KanjiVG's {"paths"}.
CREATE TABLE IF NOT EXISTS strokes (
    dict_id   INTEGER NOT NULL REFERENCES dictionaries(id) ON DELETE CASCADE,
    character TEXT NOT NULL,
    data      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS strokes_character ON strokes(character, dict_id);
CREATE INDEX IF NOT EXISTS strokes_dict ON strokes(dict_id);

-- Character frequencies (kanji_meta_bank).
CREATE TABLE IF NOT EXISTS kanji_meta (
    dict_id   INTEGER NOT NULL REFERENCES dictionaries(id) ON DELETE CASCADE,
    character TEXT NOT NULL,
    mode      TEXT NOT NULL,
    data      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS kanji_meta_character ON kanji_meta(character);

CREATE TABLE IF NOT EXISTS tags (
    dict_id  INTEGER NOT NULL REFERENCES dictionaries(id) ON DELETE CASCADE,
    name     TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    ord      INTEGER NOT NULL DEFAULT 0,
    notes    TEXT NOT NULL DEFAULT '',
    score    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS tags_dict ON tags(dict_id, name);

-- The user's words. A word belongs to one language: knowing 説 in Mandarin says nothing about
-- Cantonese. Status: learning, known or ignored (a word that isn't here is new).
CREATE TABLE IF NOT EXISTS words (
    id            INTEGER PRIMARY KEY,
    language      TEXT NOT NULL,
    expression    TEXT NOT NULL,
    reading       TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL CHECK (status IN ('learning', 'known', 'ignored')),
    source        TEXT NOT NULL DEFAULT 'manual',   -- manual, card, anki
    anki_note_id  INTEGER,
    anki_interval INTEGER,
    created       REAL NOT NULL,
    updated       REAL NOT NULL,
    UNIQUE (language, expression, reading)
);
CREATE INDEX IF NOT EXISTS words_lookup ON words(language, expression);
CREATE INDEX IF NOT EXISTS words_note ON words(anki_note_id);

-- Cards made in the card creator. pending: waiting for Anki; sent: in Anki; failed: Anki refused it;
-- exported: written to an .apkg file.
CREATE TABLE IF NOT EXISTS cards (
    id           INTEGER PRIMARY KEY,
    language     TEXT NOT NULL,
    expression   TEXT NOT NULL,
    reading      TEXT NOT NULL DEFAULT '',
    fields       TEXT NOT NULL,           -- JSON: MiningCat fields (word, reading, definition, sentence...)
    media        TEXT NOT NULL DEFAULT '{}',  -- JSON: {"image": {...}, "audio": {...}}
    tags         TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'pending',
    error        TEXT,
    anki_note_id INTEGER,
    send_uid     TEXT NOT NULL DEFAULT '',  -- random id tagged on its note, set before the first try to add it
    created      REAL NOT NULL,
    updated      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS cards_status ON cards(status);

-- Words sent from an e-reader (the KOReader plugin), with their sentence: they wait until the user makes a card of
-- them in the card creator. `uid`: the plugin's id of the word, so that a word sent again isn't added twice.
CREATE TABLE IF NOT EXISTS inbox (
    id       INTEGER PRIMARY KEY,
    uid      TEXT UNIQUE,
    language TEXT NOT NULL,
    word     TEXT NOT NULL,
    sentence TEXT NOT NULL,
    book     TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',   -- where in the book: a page, a chapter...
    sent     REAL NOT NULL,              -- when the word was looked up on the e-reader
    received REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS inbox_language ON inbox(language);

-- The number of known words of a language at the end of a day (an Anki day), recorded when MiningCat syncs with Anki
-- or shows the vocabulary goal: the exact history of the words known, which `words` doesn't keep.
CREATE TABLE IF NOT EXISTS known_history (
    language TEXT NOT NULL,
    day      TEXT NOT NULL,           -- ISO date
    known    INTEGER NOT NULL,
    PRIMARY KEY (language, day)
);

-- The Anki notes the sync read, kept while Anki doesn't change them (their mod time, in seconds): the next syncs read
-- again only the notes changed since.
CREATE TABLE IF NOT EXISTS anki_notes (
    note_id INTEGER PRIMARY KEY,
    mod     INTEGER NOT NULL,
    fields  TEXT NOT NULL,            -- JSON {field name: value}
    cards   TEXT NOT NULL             -- JSON [card id]
);

-- What the user did that no other table keeps, for the achievements (application/achievements.py), recorded only
-- while they're on: a card made (kept when the card is deleted), a word looked up, a line of a game, a conversion...
-- `detail`: what tells them apart (the card's origin, the voice, the OCR engine...).
CREATE TABLE IF NOT EXISTS activity (
    id       INTEGER PRIMARY KEY,
    kind     TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT '',
    detail   TEXT NOT NULL DEFAULT '',
    created  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS activity_kind ON activity(kind, detail);

-- The tiers of achievements unlocked (domain/achievements), from 1. `seen`: the user saw its popup.
CREATE TABLE IF NOT EXISTS achievements (
    key      TEXT NOT NULL,
    tier     INTEGER NOT NULL,
    unlocked REAL NOT NULL,
    seen     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (key, tier)
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Columns added after a database was created (CREATE TABLE IF NOT EXISTS doesn't add them).
ADDED_COLUMNS = [
    ("dictionaries", "kanji_count", "INTEGER NOT NULL DEFAULT 0"),
    # This is Yomitan's frequencyMode, "rank-based" (1 is the most frequent, as in JSON and text lists) or "occurrence-based" (a count).
    ("dictionaries", "freq_mode", "TEXT NOT NULL DEFAULT ''"),
    ("dictionaries", "stroke_count", "INTEGER NOT NULL DEFAULT 0"),
    ("dictionaries", "stroke_standard", "TEXT NOT NULL DEFAULT ''"),
    ("cards", "send_uid", "TEXT NOT NULL DEFAULT ''"),
]

# Statements run each time a database is opened, which change nothing the second time.
DATA_MIGRATIONS = [
    # KanjiVG is no longer offered, and its strokes only have a format of their own, which the writing cards can't draw.
    "UPDATE dictionaries SET stroke_standard = 'kanjivg' WHERE stroke_standard = 'japan' AND author = 'KanjiVG'",
]
