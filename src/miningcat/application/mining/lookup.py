import html
import json
import os
import re

from miningcat.application.mining import preferences, segmentation, sentence_readings, words
from miningcat.domain.dictionary import glossary, recommended
from miningcat.domain.dictionary.definitions import merge_definitions, move_other_readings, readable
from miningcat.domain.dictionary.deinflection import Deinflection, LanguageTransformer, transformer_for
from miningcat.domain.languages import CHINESE_LANGUAGES, is_no_space
from miningcat.domain.sentence_readings.card_sentence import display_pinyin
from miningcat.domain.text import pitch_accent, taigi
from miningcat.domain.text.chinese_script import chinese_counterpart, chinese_script
from miningcat.domain.text.japanese_reading import kana_reading
from miningcat.domain.text.readings import reading_key, reading_match
from miningcat.domain.text.scripts import HAN_CHARACTER
from miningcat.domain.text.taiwan_readings import taiwan_reading
from miningcat.domain.text.variants import text_variants
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_queries import DictionaryQueries

MAX_SCAN = 20  # characters tried from the cursor in languages without spaces
MAX_WORDS = 5  # words tried from the cursor in other languages
MAX_RESULTS = 12
STRICT_PART_OF_SPEECH = {"ja", "ko"}

_WORD_END = re.compile(r"[\w’'\-]+", re.UNICODE)
# Romanized Taigi: words with their tone marks (tsia̍h-pn̄g, POJ's o͘ and ⁿ).
_TAIGI_WORD_END = re.compile(r"[\w\u0300-\u036f’'\-]+", re.UNICODE)


def _sources(text: str, language: str) -> list[str]:
    """Candidate texts starting at the cursor, longest first."""
    text = text.strip("\n")
    romanized = language == "nan" and bool(re.match(r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]", text))
    if is_no_space(language) and not romanized:
        text = text[:MAX_SCAN]
        return [text[:n] for n in range(len(text), 0, -1) if text[:n].strip()]
    ends = []
    for m in (_TAIGI_WORD_END if romanized else _WORD_END).finditer(text):
        ends.append(m.end())
        if len(ends) >= MAX_WORDS:
            break
    candidates = [text[:end].rstrip("-’'") for end in reversed(ends)]
    # Korean words carry their particles and endings (친구와): the start of the word is a word too.
    if language == "ko" and ends:
        candidates += [text[:end] for end in range(ends[0] - 1, 0, -1)]
    return [c for c in dict.fromkeys(candidates) if c]


def _convert_senses(entries: list[dict], language: str) -> None:
    """The split senses and their examples in the script the user learns (DrEye's examples are in Simplified)."""
    preference = preferences.chinese_script_preference(language)

    def convert(sense: dict) -> None:
        if "text" in sense:
            sense["text"] = words.preferred_form(language, sense["text"], preference)
        for example in sense.get("examples", ()):
            example["text"] = words.preferred_form(language, example["text"], preference)
        for sub in sense.get("subs", ()):
            convert(sub)

    for g in entries:
        for definition in g["definitions"]:
            for item in definition["glossary"]:
                if isinstance(item, dict) and item.get("type") == "senses":
                    for sense in item["senses"]:
                        convert(sense)
                    for example in item["examples"]:
                        convert(example)


def _taiwan_targets(groups: dict[tuple, dict]) -> list[tuple[dict, str, bool]]:
    """(entry, Taiwan reading, whether a dictionary reads it that way) of the words of MiningCat's list of Taiwan
    readings: the entries read the Taiwan way, else the one with the closest reading (CC-CEDICT's 時候 shí hou): the
    same syllables first, else the dictionaries' first and best entry of the word (its main reading: 和 hé "and", not
    huò "to mix")."""
    by_expression: dict[str, list[dict]] = {}
    for g in groups.values():
        by_expression.setdefault(g["expression"], []).append(g)
    targets = []
    for expression, found in by_expression.items():
        pinyin = taiwan_reading(expression)
        if not pinyin:
            continue
        key = reading_key(pinyin, "zh")
        matching = [g for g in found if reading_key(g["reading"], "zh") == key]
        if matching:
            targets += [(g, pinyin, True) for g in matching]
        else:
            closest = max(
                found,
                key=lambda g: (
                    reading_match(g["reading"], pinyin, "zh"),
                    g["rank"],
                    -min(d["priority"] for d in g["definitions"]),
                    g["score"],
                    -min(d["row"] for d in g["definitions"]),
                ),
            )
            targets.append((closest, pinyin, False))
    return targets


def _accented(pinyin: str) -> str:
    return display_pinyin(pinyin, "pinyin").replace(" ", "")


def _prefer_taiwan_readings(groups: dict[tuple, dict]) -> None:
    """With "Force Taiwanese pronunciation": the entries of _taiwan_targets() read the Taiwan way and come first.
    They get "taiwan_reading": {"replaced": the dictionaries' reading the Taiwan one took the place of, or ""}."""
    for g, pinyin, matched in _taiwan_targets(groups):
        g["taiwan_reading"] = {"replaced": "" if matched else g["reading"]}
        if not matched:
            g["reading"] = _accented(pinyin)


def _mark_taiwan_aliases(groups: dict[tuple, dict]) -> None:
    """Without it: the Taiwan reading a word of the list may have been saved under while it was on."""
    for g, pinyin, matched in _taiwan_targets(groups):
        if not matched:
            g["_taiwan_alias"] = _accented(pinyin)


def _taigi_readings(entries: list[dict]) -> None:
    """Taigi dictionaries in Hanji only (no reading): taibun's Tâi-lô reading."""
    for g in entries:
        if not g["reading"] or g["reading"] == g["expression"]:
            g["reading"] = taigi.reading(g["expression"]) or g["reading"]


def _links(g: dict) -> set[str] | None:
    """The words an entry only links to ("→ たべる", Wiktionary's "non-lemma"), or None when it defines the word."""
    targets: set[str] = set()
    for d in g["definitions"]:
        if glossary.has_definition(d["glossary"]):
            return None
        targets |= {item[0] for item in d["glossary"] if isinstance(item, list) and item and isinstance(item[0], str)}
    return targets


def _without_shown_links(groups: dict[tuple, dict]) -> dict[tuple, dict]:
    """The entries without those that only link to words the results already show (食べる → たべる when たべる,
    found by its reading, is there). A link to a word that isn't shown stays: it's the way to it (parlo → parlare)."""
    shown = {g["expression"] for g in groups.values() if _links(g) is None}
    return {key: g for key, g in groups.items() if (targets := _links(g)) is None or not targets <= shown}


class DictionaryLookup:
    """The entries of the enabled dictionaries for the text at the cursor, longest match first: every spelling
    and deinflection of the candidate texts is looked up, then the rows are grouped by headword and pronunciation,
    ranked, and completed with frequencies, pronunciations, characters and the word's status."""

    def __init__(self, language: str, text: str):
        self.language = language
        self.text = text
        self.transformer: LanguageTransformer | None = transformer_for(language)
        self.by_reading: set[str] = set()  # the candidates that are the kana reading of another one (_candidates)

    def run(self) -> dict:
        sources = _sources(self.text, self.language)
        if not sources:
            return self._result([], 0)
        candidates = self._candidates(sources)
        with database.session() as conn:
            queries = DictionaryQueries(conn)
            dicts = queries.enabled_dictionaries(self.language)
            if not dicts:
                return self._result([], 0)
            groups = self._group(self._best_matches(queries, dicts, candidates), dicts)
            groups = _without_shown_links(groups)
            if self.language in CHINESE_LANGUAGES:
                move_other_readings(groups, self.language)
            # frequencies and pronunciations first: they go with the dictionaries' readings
            self._add_frequencies_and_pronunciations(queries, dicts, groups)
            if preferences.taiwan_readings_apply(self.language):
                _prefer_taiwan_readings(groups)
            elif self.language == "zh":
                _mark_taiwan_aliases(groups)
            ordered = self._order(groups)
            self._finish_definitions(queries, ordered)
            self._add_characters(queries, dicts, ordered, self.language)
        if self.language in CHINESE_LANGUAGES:
            _convert_senses(ordered, self.language)
        if self.language == "nan":
            _taigi_readings(ordered)
        self._add_statuses(ordered)
        return self._result(ordered, len(dicts))

    def _result(self, entries: list[dict], dictionaries: int) -> dict:
        return {"entries": entries, "dictionaries": dictionaries, "language": self.language}

    def _candidates(self, sources: list[str]) -> dict[str, list[tuple[str, Deinflection]]]:
        """deinflected text -> [(source text, deinflection)]"""
        candidates: dict[str, list[tuple[str, Deinflection]]] = {}
        for source in sources:
            for variant in text_variants(source, self.language):
                deinflections = (
                    self.transformer.transform(variant) if self.transformer else [Deinflection(variant, 0, ())]
                )
                for d in deinflections:
                    candidates.setdefault(d.text, []).append((source, d))
        if self.language == "ja":
            # its kana reading too: a dictionary may define 食べる under たべる only (the Japanese Wiktionary). Not
            # for a single character, whose readings are many (日: ひ, にち, か…) and whose kana entries are other words'
            for text, found in list(candidates.items()):
                reading = kana_reading(text) if len(text) > 1 and HAN_CHARACTER.search(text) else ""
                if reading and reading not in candidates:
                    candidates[reading] = found
                    self.by_reading.add(reading)
        return candidates

    def _best_matches(self, queries: DictionaryQueries, dicts: dict[int, dict], candidates: dict) -> dict[int, tuple]:
        """The best match of each dictionary row: {row id: (rank, source, deinflection, row)}."""
        transformer = self.transformer
        matches: dict[int, tuple] = {}
        # Japanese and Korean dictionaries always give parts of speech, so a deinflected form must fit
        # them (like Yomitan). Other dictionaries often don't: an entry without any is accepted.
        strict = self.language in STRICT_PART_OF_SPEECH
        for row in queries.terms(list(dicts), list(candidates)):
            pos_flags = transformer.flags_for_parts_of_speech(row["rules"].split()) if transformer else 0
            for key in (row["expression"], row["reading"]):
                # a reading found the entries written in kana (たべる), not every word read the same (書く: 掻く, 欠く)
                if key in self.by_reading and key != row["expression"]:
                    continue
                for source, d in candidates.get(key, ()):
                    if (
                        transformer
                        and not transformer.conditions_match(d.conditions, pos_flags)
                        and (strict or row["rules"].strip())
                    ):
                        continue
                    rank = (len(source), key not in self.by_reading, -len(d.trace), key == row["expression"])
                    best = matches.get(row["id"])
                    if best is None or rank > best[0]:
                        matches[row["id"]] = (rank, source, d, row)
        return matches

    def _group(self, matches: dict[int, tuple], dicts: dict[int, dict]) -> dict[tuple, dict]:
        """The rows of every dictionary grouped by headword and pronunciation: 行 xíng and 行 háng are two entries,
        行 xíng from two dictionaries (or two rows of one) is one, whether written xíng or xing2."""
        transformer = self.transformer
        groups: dict[tuple, dict] = {}
        for rank, source, d, row in matches.values():
            raw = json.loads(row["glossary"])
            structured = glossary.structure(raw, row["expression"])
            if not glossary.has_content(structured):  # nothing left but its source ("たべるの漢字表記"): not shown
                continue
            reading = (row["reading"] or row["expression"]).replace("\u0261", "g")  # 兩岸詞典 writes xínɡ
            key = (row["expression"], reading_key(reading, self.language))
            group = groups.get(key)
            if group is None or rank > group["rank"]:
                kept = group["definitions"] if group else []
                if group and readable(group["reading"], reading):
                    reading = group["reading"]
                group = {
                    "rank": rank,
                    "expression": row["expression"],
                    "reading": reading,
                    "source": source,
                    "length": len(source),
                    "inflections": transformer.describe(tuple(reversed(d.trace))) if transformer and d.trace else [],
                    "definitions": kept,
                    "score": row["score"],
                    # found by the kana reading of the text: how it's written there (食べる for たべる), else None
                    "written": None if rank[1] else d.text,
                    # a verb or an i-adjective, whose pitch accent moves as it conjugates (kifuku)
                    "conjugated": bool(group and group["conjugated"]),
                    "hanja": group["hanja"] if group else "",
                }
                groups[key] = group
            elif readable(reading, group["reading"]):
                group["reading"] = reading
            dictionary = dicts[row["dict_id"]]
            group["definitions"].append(
                {
                    "dictionary": dictionary["title"],
                    "dict_id": dictionary["id"],
                    "priority": dictionary["priority"],
                    "tags": [t for t in row["def_tags"].split() if t],
                    "term_tags": [t for t in row["term_tags"].split() if t],
                    "glossary": structured,
                    "score": row["score"],
                    "sequence": row["sequence"],
                    "row": row["id"],
                }
            )
            group["score"] = max(group["score"], row["score"])
            # a Korean word's hanja (學校 for 학교), shown next to it: KRDICT gives it in its headword, not shown
            if self.language == "ko" and not group["hanja"]:
                origin = glossary.origin(raw)
                # (not for KRDICT's words written in hanja, 學校 read 학교)
                if HAN_CHARACTER.search(origin) and origin != row["expression"]:
                    group["hanja"] = origin
            if self.language == "ja" and pitch_accent.conjugated(row["rules"].split()):
                group["conjugated"] = True
        return groups

    def _same_reading(self, item: dict, group: dict) -> bool:
        return not item["reading"] or reading_key(item["reading"], self.language) == reading_key(
            group["reading"], self.language
        )

    def _add_frequencies_and_pronunciations(
        self, queries: DictionaryQueries, dicts: dict[int, dict], groups: dict[tuple, dict]
    ) -> None:
        expressions = list({g["expression"] for g in groups.values()})
        freqs = queries.frequencies(dicts, expressions)
        sounds = queries.pronunciations(dicts, expressions)
        for g in groups.values():
            g["frequencies"] = [
                f
                for f in sorted(freqs.get(g["expression"], []), key=lambda f: f["priority"])
                if self._same_reading(f, g)
            ]
            g["pronunciations"] = [
                {k: v for k, v in p.items() if k != "priority"}
                for p in sorted(sounds.get(g["expression"], []), key=lambda p: p["priority"])
                if self._same_reading(p, g)
            ]
            if self.language == "ja":
                self._add_pitch_patterns(g)
            # rank in the first frequency list that has the word (smaller = more frequent)
            g["frequency_rank"] = next(
                (f["value"] for f in g["frequencies"] if isinstance(f["value"], (int, float))), float("inf")
            )

    @staticmethod
    def _add_pitch_patterns(group: dict) -> None:
        """The pattern of each pitch accent (heiban, kifuku...), and the card's: its first dictionary's first."""
        group["pitch"] = ""
        for p in group["pronunciations"]:
            if "pitches" not in p:
                continue
            reading = p["reading"] or group["reading"]
            p["patterns"] = [
                pitch_accent.pattern(reading, position, group.get("conjugated", False))
                if isinstance(position, int)
                else ""
                for position in p["pitches"]
            ]
            if not group["pitch"]:  # one that fits the reading
                position = next((x for x, pattern in zip(p["pitches"], p["patterns"]) if pattern), None)
                if position is not None:
                    group["pitch"] = pitch_accent.marker(position, group.get("conjugated", False))

    @staticmethod
    def _order(groups: dict[tuple, dict]) -> list[dict]:
        """Longest match first, then the word as written over its kana reading (食べる before たべる), the least
        inflected, the headword over the reading, the Taiwan reading (when Taiwanese pronunciation is forced), the most
        frequent, the first dictionary, the best score."""
        return sorted(
            groups.values(),
            key=lambda g: (
                -g["rank"][0],
                -g["rank"][1],
                -g["rank"][2],
                not g["rank"][3],
                "taiwan_reading" not in g,
                g["frequency_rank"],
                min(x["priority"] for x in g["definitions"]),
                -g["score"],
            ),
        )[:MAX_RESULTS]

    @staticmethod
    def _finish_definitions(queries: DictionaryQueries, ordered: list[dict]) -> None:
        """Definitions in the dictionaries' order, without repeats, with the notes of their tags."""
        tag_cache: dict[int, dict] = {}
        for g in ordered:
            g["definitions"].sort(key=lambda x: (x["priority"], x["row"]))  # senses keep the dictionary's order
            g["definitions"] = merge_definitions(g["definitions"])
            for definition in g["definitions"]:
                names = set(definition["tags"]) | set(definition["term_tags"])
                notes = queries.tag_notes(definition["dict_id"], names - set(tag_cache.get(definition["dict_id"], {})))
                tag_cache.setdefault(definition["dict_id"], {}).update(notes)
                definition["tag_info"] = {n: tag_cache[definition["dict_id"]].get(n, {}) for n in names}
            del g["rank"]
            del g["frequency_rank"]

    @staticmethod
    def _add_characters(queries: DictionaryQueries, dicts: dict[int, dict], ordered: list[dict], language: str) -> None:
        """The sheets of the characters of each word (of its hanja in Korean), which the popup opens on a click: from
        the character dictionaries, or only the strokes of a stroke order. A sheet says whether the stroke order of the
        standard chosen draws its character: the strokes themselves are only sent when it opens (stroke_order())."""
        written = {id(g): g["expression"] + g.get("hanja", "") for g in ordered}
        found = queries.characters(dicts, list(written.values()))
        sheets = {c: _character_sheet(c, entries, language) for c, entries in found.items()}
        if any(d["stroke_standard"] for d in dicts.values()):
            standard = preferences.stroke_order(language)
            characters = list(dict.fromkeys(c for text in written.values() for c in HAN_CHARACTER.findall(text)))
            for c in queries.stroked_characters(dicts, characters, standard):
                sheets.setdefault(c, _character_sheet(c, [], language))["strokes"] = True
        for g in ordered:
            g["characters"] = [sheets[c] for c in dict.fromkeys(HAN_CHARACTER.findall(written[id(g)])) if c in sheets]

    @staticmethod
    def _other_saved_readings(g: dict, ordered: list[dict]) -> list[str]:
        """The other readings a word of the list of Taiwan readings may have been saved under: with the Taiwan reading
        forced, the dictionaries' (the one it replaced, and for a word of several characters the other entries': 垃圾
        lājī for lèsè); without it, the Taiwan one it would get."""
        taiwan = g.get("taiwan_reading")
        if taiwan:
            readings = [taiwan["replaced"]] if taiwan["replaced"] else []
            if len(g["expression"]) > 1:
                readings += [o["reading"] for o in ordered if o is not g and o["expression"] == g["expression"]]
            return readings
        alias = g.pop("_taiwan_alias", None)
        return [alias] if alias else []

    def _add_statuses(self, ordered: list[dict]) -> None:
        """The form the word is saved under, its status, and for Chinese its script and its other form."""
        language = self.language
        for g in ordered:
            # found by its kana reading (たべる for 食べる): saved as written in the text, たべる its reading
            form = g.get("written") or words.preferred_form(language, g["expression"])
            g["form"] = form
            g["status"] = words.status_of(language, form, g["reading"])
            # a word of the list of Taiwan readings saved under another reading of it, before "Force Taiwanese
            # pronunciation" was turned on or off: it keeps its status, under that reading (status_reading)
            others = self._other_saved_readings(g, ordered)  # always: it takes the private _taiwan_alias out
            for reading in others if g["status"]["status"] == "new" else ():
                saved = words.status_of(language, form, reading)
                if saved["status"] != "new":
                    g["status"], g["status_reading"] = saved, reading
                    break
            if language in CHINESE_LANGUAGES:
                g["script"] = chinese_script(g["expression"])
                other = chinese_counterpart(g["expression"], language)
                g["counterpart"] = {"script": other[0], "expression": other[1]} if other else None


def lookup(language: str, text: str) -> dict:
    """Entries for `text` (the text from the cursor onwards), longest match first."""
    return DictionaryLookup(language, text).run()


def lookup_selection(language: str, text: str) -> dict:
    """Entries for exactly `text` (words selected in the page): the dictionaries' when they have it, else one entry
    without definitions ("free": True), so that a card can still be made of it (好嗎, a set phrase)."""
    text = text.strip()
    result = lookup(language, text)
    result["entries"] = [e for e in result["entries"] if e["length"] == len(text)]
    if text and not result["entries"]:
        result["entries"] = [_free_entry(language, text)]
    return result


def _free_entry(language: str, text: str) -> dict:
    """An entry for a text no dictionary has, read word by word when possible, with the characters of the
    character dictionaries."""
    form = words.preferred_form(language, text)
    entry = {
        "expression": text,
        "reading": _free_reading(language, text),
        "source": text,
        "length": len(text),
        "inflections": [],
        "definitions": [],
        "score": 0,
        "frequencies": [],
        "pronunciations": [],
        "characters": [],
        "free": True,
        "form": form,
        "status": words.status_of(language, form),
    }
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        dicts = queries.enabled_dictionaries(language)
        if dicts:
            DictionaryLookup._add_characters(queries, dicts, [entry], language)
    return entry


def _character_sheet(character: str, entries: list[dict], language: str) -> dict:
    """A character's sheet from its character dictionaries: its readings, each with its meanings merged without
    repeats, like a word's (CC-CEDICT Hanzi's two 你 nǐ are one), Unihan's only when no other dictionary has the
    character; and their figures, the first dictionary's when several give one."""
    shown = [e for e in entries if recommended.UNIHAN_TAG not in e["tags"]] or entries
    readings: dict[tuple, dict] = {}
    for e in shown:
        # Mandarin in pinyin or zhuyin, as the user reads it
        onyomi = [words.display_reading(language, character, r) for r in e["onyomi"]]
        reading = readings.setdefault(
            (tuple(onyomi), tuple(e["kunyomi"])), {"onyomi": onyomi, "kunyomi": e["kunyomi"], "meanings": []}
        )
        reading["meanings"] += [m for m in e["meanings"] if m not in reading["meanings"]]
    stats: dict = {}
    for e in entries:
        for key, value in e["stats"].items():
            stats.setdefault(key, value)
    return {
        "character": character,
        "entries": [r for r in readings.values() if r["onyomi"] or r["kunyomi"] or r["meanings"]],
        "stats": stats,
        "frequencies": entries[0]["frequencies"] if entries else [],
    }


def stroke_order(language: str, character: str) -> dict | None:
    """{"data", "credit"}: how a character's sheet draws it, in the stroke order of the standard chosen (None: none
    installed has it)."""
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        return queries.stroke_order(
            queries.enabled_dictionaries(language), character, preferences.stroke_order(language)
        )


def _free_reading(language: str, text: str) -> str:
    """The reading of a text made of several words, from the readings of its words; "" when one is missing."""
    if language in sentence_readings.LANGUAGES:
        return _chinese_reading(language, text)
    if language == "nan":
        return taigi.reading(text)
    if language == "ja":
        return _japanese_reading(text)
    return ""


def _chinese_reading(language: str, text: str) -> str:
    """The pinyin of the words of `text`, chosen by the context like the readings of a card's sentence: 好嗎 hǎo ma."""
    tokens = sentence_readings.annotate(language, html.escape(text, quote=False))["tokens"]
    if not tokens or any(HAN_CHARACTER.search(t["text"]) and not t["pinyin"] for t in tokens):
        return ""
    return " ".join(display_pinyin(t["pinyin"], "pinyin").replace(" ", "") for t in tokens if t["pinyin"])


def _japanese_reading(text: str) -> str:
    """The kana of the words of `text`, their conjugated endings included: 食べたい店 たべたいみせ."""
    tokens = segmentation.segment("ja", text)
    found: dict[str, str] = {}
    with database.session() as conn:
        for expression, reading, _ in DictionaryQueries(conn).readings("ja", [t[2] for t in tokens if t[2]]):
            found.setdefault(expression, reading or expression)
    parts, pos = [], 0
    for start, length, headword in tokens:
        surface = text[start : start + length]
        parts += [
            text[pos:start],
            _inflected_reading(surface, headword, found.get(headword)) if headword in found else surface,
        ]
        pos = start + length
    reading = "".join([*parts, text[pos:]])
    return "" if HAN_CHARACTER.search(reading) else reading


def _inflected_reading(surface: str, headword: str, reading: str) -> str:
    """The reading of a conjugated word from its dictionary form's: 食べた from 食べる たべる gives たべた."""
    stem = os.path.commonprefix([surface, headword])  # noqa: RUF071 (strings, not paths: character by character is meant)
    ending = headword[len(stem) :]
    if not stem or HAN_CHARACTER.search(ending) or not reading.endswith(ending):
        return surface
    return reading[: len(reading) - len(ending)] + surface[len(stem) :]
