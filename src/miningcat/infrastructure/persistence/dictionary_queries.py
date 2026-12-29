import json
import sqlite3
from collections.abc import Iterable

from miningcat.domain.dictionary.recommended import bare_title
from miningcat.domain.text.scripts import HAN_CHARACTER

# These character details are kept for the popup, since a kanji dictionary's other stats are reference numbers.
# They come from KANJIDIC, whose jlpt is the pre-2010 levels with 4 the easiest, and from Unihan (dictionaries/unihan.py).
_KANJI_STATS = ("strokes", "grade", "jlpt", "freq", "traditional", "simplified", "hanja")


class DictionaryQueries:
    """What lookups, segmentation, frequency lists and sentence readings read from the enabled dictionaries."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def enabled_dictionaries(self, language: str) -> dict[int, dict]:
        rows = self._conn.execute(
            "SELECT id, title, priority, author FROM dictionaries WHERE enabled = 1 AND language = ?"
            " ORDER BY priority, id",
            (language,),
        ).fetchall()
        return {row["id"]: dict(row) for row in rows}

    def terms(self, dict_ids: list[int], texts: list[str]):
        dict_marks = ",".join("?" * len(dict_ids))
        for start in range(0, len(texts), 400):
            chunk = texts[start : start + 400]
            marks = ",".join("?" * len(chunk))
            yield from self._conn.execute(
                f"SELECT * FROM terms WHERE dict_id IN ({dict_marks}) AND (expression IN ({marks}) OR reading IN ({marks}))",
                [*dict_ids, *chunk, *chunk],
            )

    def frequencies(self, dict_ids: dict[int, dict], expressions: list[str]) -> dict[str, list]:
        if not expressions or not dict_ids:
            return {}
        ids = list(dict_ids)
        marks = ",".join("?" * len(expressions))
        result: dict[str, list] = {}
        for row in self._conn.execute(
            f"SELECT dict_id, expression, data FROM term_meta WHERE mode = 'freq' AND dict_id IN ({','.join('?' * len(ids))})"
            f" AND expression IN ({marks})",
            [*ids, *expressions],
        ):
            data = json.loads(row["data"])
            reading = None
            if isinstance(data, dict) and "frequency" in data:
                reading = data.get("reading")
                data = data["frequency"]
            if isinstance(data, dict):
                value, display = data.get("value"), data.get("displayValue")
            else:
                value, display = data, None
            result.setdefault(row["expression"], []).append(
                {
                    "dictionary": dict_ids[row["dict_id"]]["title"],
                    "priority": dict_ids[row["dict_id"]]["priority"],
                    "reading": reading,
                    "value": value,
                    "display": str(display if display is not None else value),
                }
            )
        return result

    # Pitch accents and IPA transcriptions (term_meta "pitch" / "ipa"): {expression: [{dictionary, reading, ...}]}.
    def pronunciations(self, dict_ids: dict[int, dict], expressions: list[str]) -> dict[str, list]:
        if not expressions or not dict_ids:
            return {}
        ids = list(dict_ids)
        result: dict[str, list] = {}
        for row in self._conn.execute(
            f"SELECT dict_id, expression, mode, data FROM term_meta WHERE mode IN ('pitch', 'ipa')"
            f" AND dict_id IN ({','.join('?' * len(ids))}) AND expression IN ({','.join('?' * len(expressions))})",
            [*ids, *expressions],
        ):
            data = json.loads(row["data"])
            if not isinstance(data, dict):
                continue
            item = {
                "dictionary": dict_ids[row["dict_id"]]["title"],
                "priority": dict_ids[row["dict_id"]]["priority"],
                "reading": str(data.get("reading") or ""),
            }
            if row["mode"] == "pitch":
                positions = [
                    position.get("position") for position in data.get("pitches") or [] if isinstance(position, dict)
                ]
                # A pattern written as "HLL" instead of a downstep position is kept as text.
                item["pitches"] = [position for position in positions if isinstance(position, (int, str))]
            else:
                item["ipa"] = [
                    transcription.get("ipa")
                    for transcription in data.get("transcriptions") or []
                    if isinstance(transcription, dict) and transcription.get("ipa")
                ]
            result.setdefault(row["expression"], []).append(item)
        return result

    def tag_notes(self, dict_id: int, names: set[str]) -> dict[str, dict]:
        if not names:
            return {}
        marks = ",".join("?" * len(names))
        return {
            row["name"]: {"category": row["category"], "notes": row["notes"]}
            for row in self._conn.execute(
                f"SELECT name, category, notes FROM tags WHERE dict_id = ? AND name IN ({marks})", [dict_id, *names]
            )
        }

    # Character dictionary entries of the Chinese characters / kanji of `expressions`: {character: [entries]}.
    def characters(self, dict_ids: dict[int, dict], expressions: list[str]) -> dict[str, list[dict]]:
        chars = list(
            dict.fromkeys(character for expression in expressions for character in HAN_CHARACTER.findall(expression))
        )
        if not chars or not dict_ids:
            return {}
        ids = list(dict_ids)
        id_marks, char_marks = ",".join("?" * len(ids)), ",".join("?" * len(chars))
        freqs: dict[str, list] = {}
        for row_data in self._conn.execute(
            f"SELECT dict_id, character, data FROM kanji_meta WHERE mode = 'freq' AND dict_id IN ({id_marks})"
            f" AND character IN ({char_marks})",
            [*ids, *chars],
        ):
            data = json.loads(row_data["data"])
            value = data.get("displayValue", data.get("value")) if isinstance(data, dict) else data
            freqs.setdefault(row_data["character"], []).append(
                f"{bare_title(dict_ids[row_data['dict_id']]['title'])} {value}"
            )
        result: dict[str, list[dict]] = {}
        rows = self._conn.execute(
            f"SELECT * FROM kanji WHERE dict_id IN ({id_marks}) AND character IN ({char_marks})",
            [*ids, *chars],
        ).fetchall()
        for row_data in sorted(rows, key=lambda row: dict_ids[row["dict_id"]]["priority"]):
            stats = json.loads(row_data["stats"])
            result.setdefault(row_data["character"], []).append(
                {
                    "tags": row_data["tags"].split(),
                    "onyomi": row_data["onyomi"].split(),
                    "kunyomi": row_data["kunyomi"].split(),
                    "meanings": json.loads(row_data["meanings"]),
                    "stats": {stat_key: stats[stat_key] for stat_key in _KANJI_STATS if stat_key in stats},
                    "frequencies": freqs.get(row_data["character"], []),
                }
            )
        return result

    def stroke_dictionaries(self, standards: Iterable[str]) -> dict[int, dict]:
        """The enabled stroke orders of some standards, those of the first standard first. A stroke order installed for
        one language draws the characters of the others too, so that its download is made once."""
        order = {standard: position for position, standard in enumerate(standards)}
        rows = self._conn.execute(
            "SELECT id, author, imported, stroke_standard FROM dictionaries WHERE enabled = 1"
            f" AND stroke_standard IN ({','.join('?' * len(order))}) ORDER BY priority, id",
            list(order),
        ).fetchall()
        return {row["id"]: dict(row) for row in sorted(rows, key=lambda row: order[row["stroke_standard"]])}

    def stroked_characters(self, stroke_orders: dict[int, dict], characters: list[str]) -> dict[str, str]:
        """{character: the standard of the first stroke order that draws it}, for those that one draws."""
        if not characters or not stroke_orders:
            return {}
        id_marks, char_marks = ",".join("?" * len(stroke_orders)), ",".join("?" * len(characters))
        drawn: dict[str, set[int]] = {}
        for row in self._conn.execute(
            f"SELECT character, dict_id FROM strokes WHERE character IN ({char_marks}) AND dict_id IN ({id_marks})",
            [*characters, *stroke_orders],
        ):
            drawn.setdefault(row["character"], set()).add(row["dict_id"])
        return {
            character: next(order["stroke_standard"] for dict_id, order in stroke_orders.items() if dict_id in found)
            for character, found in drawn.items()
        }

    def stroke_order(self, stroke_orders: dict[int, dict], character: str) -> dict | None:
        """{"data", "credit", "standard"}: the strokes of a character in the first of the stroke orders that has it, with
        the name of their makers."""
        rows = {
            row["dict_id"]: row["data"]
            for row in self._conn.execute(
                f"SELECT dict_id, data FROM strokes WHERE character = ? AND dict_id IN ({','.join('?' * len(stroke_orders))})",
                [character, *stroke_orders],
            )
        }
        first = next((dict_id for dict_id in stroke_orders if dict_id in rows), None)
        if first is None:
            return None
        found = stroke_orders[first]
        return {"data": json.loads(rows[first]), "credit": found["author"] or "", "standard": found["stroke_standard"]}

    def drawing_signature(self, language: str, standards: Iterable[str]) -> tuple:
        """Changes with the stroke orders of some standards, and with the dictionaries of the language that tell the
        variants of a character. A frequency list tells neither."""
        rows = self._conn.execute(
            "SELECT id, imported FROM dictionaries WHERE enabled = 1 AND language = ? AND (term_count OR kanji_count)"
            " ORDER BY id",
            (language,),
        ).fetchall()
        orders = self.stroke_dictionaries(standards)
        return tuple(tuple(row) for row in rows), tuple(
            (dict_id, order["imported"]) for dict_id, order in orders.items()
        )

    def signature(self, language: str) -> tuple:
        """Changes whenever a dictionary of the language is imported, removed, enabled or disabled."""
        rows = self._conn.execute(
            "SELECT id, enabled, imported, term_count FROM dictionaries WHERE language = ? ORDER BY id",
            (language,),
        ).fetchall()
        return tuple(tuple(row) for row in rows)

    def headwords(self, language: str):
        """(expression, reading, rules, def_tags, score) of every term of the enabled dictionaries of a language."""
        return self._conn.execute(
            "SELECT t.expression, t.reading, t.rules, t.def_tags, t.score FROM terms t JOIN dictionaries d ON d.id = t.dict_id"
            " WHERE d.enabled = 1 AND d.language = ?",
            (language,),
        )

    def frequency_lists(self, language: str) -> list[dict]:
        """The dictionaries of a language that have word frequencies, in the dictionary order."""
        rows = self._conn.execute(
            "SELECT d.id, d.title, d.enabled, d.imported, d.term_count, d.meta_count FROM dictionaries d WHERE d.language = ? AND d.meta_count > 0"
            " AND EXISTS (SELECT 1 FROM term_meta m WHERE m.dict_id = d.id AND m.mode = 'freq') ORDER BY d.priority, d.id",
            (language,),
        ).fetchall()
        # The has_terms flag marks a dictionary with definitions, not only a frequency list.
        # The meta_count value counts its frequency and pitch entries.
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "enabled": bool(row["enabled"]),
                "imported": row["imported"],
                "has_terms": bool(row["term_count"]),
                "meta_count": row["meta_count"],
            }
            for row in rows
        ]

    def counts_occurrences(self, dict_id: int) -> bool:
        """Whether a frequency list gives counts ("occurrence-based") instead of ranks."""
        row = self._conn.execute("SELECT freq_mode FROM dictionaries WHERE id = ?", (dict_id,)).fetchone()
        return bool(row) and row["freq_mode"] == "occurrence-based"

    def frequencies_of_list(self, dict_id: int) -> list[tuple[str, str]]:
        """(expression, JSON data) of every word of a frequency list."""
        return [
            tuple(row)
            for row in self._conn.execute(
                "SELECT expression, data FROM term_meta WHERE dict_id = ? AND mode = 'freq'", (dict_id,)
            )
        ]

    def readings(self, language: str, headwords: list[str]):
        """(expression, reading, glossary) of the entries of some headwords, the first dictionary first."""
        unique = list(dict.fromkeys(headword for headword in headwords if headword))
        for start in range(0, len(unique), 400):
            chunk = unique[start : start + 400]
            yield from self._conn.execute(
                "SELECT t.expression, t.reading, t.glossary FROM terms t JOIN dictionaries d ON d.id = t.dict_id"
                f" WHERE d.enabled = 1 AND d.language = ? AND t.expression IN ({','.join('?' * len(chunk))})"
                " ORDER BY d.priority, t.id",
                [language, *chunk],
            ).fetchall()
