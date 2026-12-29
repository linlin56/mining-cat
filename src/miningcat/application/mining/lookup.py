import html
import json
import re

from miningcat.application.mining import preferences, segmentation, sentence_readings, words
from miningcat.domain.cards.hanja import written_form
from miningcat.domain.dictionary import glossary, recommended
from miningcat.domain.dictionary.definitions import merge_definitions, move_other_readings, readable
from miningcat.domain.dictionary.deinflection import Deinflection, LanguageTransformer, transformer_for
from miningcat.domain.languages import CHINESE_LANGUAGES, is_no_space
from miningcat.domain.sentence_readings.card_sentence import display_pinyin
from miningcat.domain.text import pitch_accent, taigi
from miningcat.domain.text.chinese_script import chinese_counterpart, chinese_script
from miningcat.domain.text.japanese_reading import inflected_reading, kana_reading
from miningcat.domain.text.readings import reading_key, reading_match
from miningcat.domain.text.scripts import HAN_CHARACTER
from miningcat.domain.text.taiwan_readings import taiwan_reading
from miningcat.domain.text.variants import text_variants
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_queries import DictionaryQueries

MAX_SCAN = 20  # This many characters are tried from the cursor in languages without spaces.
MAX_WORDS = 5  # This many words are tried from the cursor in other languages.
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
        return [text[:length] for length in range(len(text), 0, -1) if text[:length].strip()]
    ends = []
    for match in (_TAIGI_WORD_END if romanized else _WORD_END).finditer(text):
        ends.append(match.end())
        if len(ends) >= MAX_WORDS:
            break
    candidates = [text[:end].rstrip("-’'") for end in reversed(ends)]
    # Korean words carry their particles and endings (친구와): the start of the word is a word too.
    if language == "ko" and ends:
        candidates += [text[:end] for end in range(ends[0] - 1, 0, -1)]
    return [candidate for candidate in dict.fromkeys(candidates) if candidate]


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

    for group in entries:
        for definition in group["definitions"]:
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
    for group in groups.values():
        by_expression.setdefault(group["expression"], []).append(group)
    targets = []
    for expression, found in by_expression.items():
        pinyin = taiwan_reading(expression)
        if not pinyin:
            continue
        key = reading_key(pinyin, "zh")
        matching = [group for group in found if reading_key(group["reading"], "zh") == key]
        if matching:
            targets += [(group, pinyin, True) for group in matching]
        else:
            closest = max(
                found,
                key=lambda group: (
                    reading_match(group["reading"], pinyin, "zh"),
                    group["rank"],
                    -min(definition["priority"] for definition in group["definitions"]),
                    group["score"],
                    -min(definition["row"] for definition in group["definitions"]),
                ),
            )
            targets.append((closest, pinyin, False))
    return targets


def _accented(pinyin: str) -> str:
    return display_pinyin(pinyin, "pinyin").replace(" ", "")


def _prefer_taiwan_readings(groups: dict[tuple, dict]) -> None:
    """With "Force Taiwanese pronunciation": the entries of _taiwan_targets() read the Taiwan way and come first.
    They get "taiwan_reading": {"replaced": the dictionaries' reading the Taiwan one took the place of, or ""}."""
    for group, pinyin, matched in _taiwan_targets(groups):
        group["taiwan_reading"] = {"replaced": "" if matched else group["reading"]}
        if not matched:
            group["reading"] = _accented(pinyin)


def _mark_taiwan_aliases(groups: dict[tuple, dict]) -> None:
    """Without it: the Taiwan reading a word of the list may have been saved under while it was on."""
    for group, pinyin, matched in _taiwan_targets(groups):
        if not matched:
            group["_taiwan_alias"] = _accented(pinyin)


def _taigi_readings(entries: list[dict]) -> None:
    """Taigi dictionaries in Hanji only (no reading): taibun's Tâi-lô reading."""
    for group in entries:
        if not group["reading"] or group["reading"] == group["expression"]:
            group["reading"] = taigi.reading(group["expression"]) or group["reading"]


def _add_hanja(group: dict) -> None:
    """The hanja of a Korean word ("hanja"), shown next to it: 學校 for 학교. Homonyms share one entry (사과 is 沙果,
    apple, or 謝過, apology), so "hanja_choices" gives each form with its meaning, and an empty one for a word without hanja."""
    origins = sorted(group.pop("origins"))
    # A dictionary without any hanja, such as Wiktionary, doesn't tell that a word has none.
    telling = {dict_id for _, dict_id, hanja, _ in origins if hanja}
    choices: dict[str, dict] = {}
    for _, dict_id, hanja, structured in origins:
        if dict_id not in telling:
            continue
        meaning = glossary.short_meaning(structured)
        choice = choices.setdefault(written_form(hanja), {"hanja": hanja, "meanings": []})
        if meaning and meaning not in choice["meanings"]:
            choice["meanings"].append(meaning)
    group["hanja_choices"] = list(choices.values())
    group["hanja"] = ", ".join(choice["hanja"] for choice in choices.values() if choice["hanja"])


def _link_targets(group: dict) -> dict[str, list[str]] | None:
    """The words an entry only links to, with the labels their links carry (wiktionary-to-yomitan's
    "first-person singular present"), or None when the entry defines the word."""
    targets: dict[str, list[str]] = {}
    for definition in group["definitions"]:
        if glossary.has_definition(definition["glossary"]):
            return None
        for item in definition["glossary"]:
            if not (isinstance(item, list) and item and isinstance(item[0], str)):
                continue
            labels = item[1] if len(item) > 1 and isinstance(item[1], list) else []
            found = targets.setdefault(item[0], [])
            found.extend(label for label in labels if isinstance(label, str) and label not in found)
    return targets


def _links(group: dict) -> set[str] | None:
    """The words an entry only links to, or None when it defines the word."""
    targets = _link_targets(group)
    return None if targets is None else set(targets)


def _without_shown_links(
    groups: dict[tuple, dict], resolved: dict[str, list[tuple]] | None = None
) -> dict[tuple, dict]:
    """The entries without those that only link to words the results already show (食べる → たべる when たべる,
    found by its reading, is there), whether directly or through _resolve_linked_lemmas. A link to a word that
    isn't shown stays: it's the way to it (parlo → parlare). A hidden link leaves its labels on the word it points
    to, as the form that word was clicked under (manger keeps "mangeais: first/second-person singular imperfect
    indicative"). `resolved` maps a link's target to the groups it was looked up as."""
    resolved = resolved or {}
    kept = {}
    for key, group in groups.items():
        targets = _link_targets(group)
        if targets is None:
            kept[key] = group
            continue
        destinations: dict[str, list[dict]] = {}
        for target in targets:
            found = [other for other in groups.values() if other["expression"] == target and _links(other) is None]
            for other_key in resolved.get(target, ()):
                other = groups.get(other_key)
                if other is not None and _links(other) is None and all(other is not seen for seen in found):
                    found.append(other)
            if found:
                destinations[target] = found
        if len(destinations) < len(targets):
            kept[key] = group
            continue
        for target, others in destinations.items():
            for other in others:
                forms = other.setdefault("linked_forms", [])
                form = next((form for form in forms if form["expression"] == group["expression"]), None)
                if form is None:
                    forms.append(
                        {
                            "expression": group["expression"],
                            "reading": group["reading"],
                            "labels": list(targets[target]),
                        }
                    )
                else:
                    form["labels"].extend(label for label in targets[target] if label not in form["labels"])
    return kept


class DictionaryLookup:
    """The entries of the enabled dictionaries for the text at the cursor, longest match first: every spelling
    and deinflection of the candidate texts is looked up, then the rows are grouped by headword and pronunciation,
    ranked, and completed with frequencies, pronunciations, characters and the word's status."""

    def __init__(self, language: str, text: str):
        self.language = language
        self.text = text
        self.transformer: LanguageTransformer | None = transformer_for(language)
        self.by_reading: set[str] = set()  # These candidates are the kana reading of another one (_candidates).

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
            resolved = self._resolve_linked_lemmas(queries, dicts, groups)
            groups = _without_shown_links(groups, resolved)
            if self.language in CHINESE_LANGUAGES:
                move_other_readings(groups, self.language)
            # Frequencies and pronunciations come first, because they go with the dictionaries' readings.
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
                for deinflection in deinflections:
                    candidates.setdefault(deinflection.text, []).append((source, deinflection))
        if self.language == "ja":
            # Its kana reading is tried too, since a dictionary may define 食べる under たべる only, like the Japanese Wiktionary.
            # A single character is left out, because its readings are many (日: ひ, にち, か…) and its kana entries are other words'.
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
        # Japanese and Korean dictionaries always give parts of speech, so a deinflected form must fit them, like in Yomitan.
        # Other dictionaries often do not, so an entry without any is accepted.
        strict = self.language in STRICT_PART_OF_SPEECH
        for row in queries.terms(list(dicts), list(candidates)):
            pos_flags = transformer.flags_for_parts_of_speech(row["rules"].split()) if transformer else 0
            for key in (row["expression"], row["reading"]):
                # A reading only finds the entries written in kana (たべる), not every word read the same (書く: 掻く, 欠く).
                if key in self.by_reading and key != row["expression"]:
                    continue
                for source, deinflection in candidates.get(key, ()):
                    if (
                        transformer
                        and not transformer.conditions_match(deinflection.conditions, pos_flags)
                        and (strict or row["rules"].strip())
                    ):
                        continue
                    rank = (len(source), key not in self.by_reading, -len(deinflection.trace), key == row["expression"])
                    best = matches.get(row["id"])
                    if best is None or rank > best[0]:
                        matches[row["id"]] = (rank, source, deinflection, row)
        return matches

    def _group(self, matches: dict[int, tuple], dicts: dict[int, dict]) -> dict[tuple, dict]:
        """The rows of every dictionary grouped by headword and pronunciation: 行 xíng and 行 háng are two entries,
        行 xíng from two dictionaries (or two rows of one) is one, whether written xíng or xing2."""
        transformer = self.transformer
        groups: dict[tuple, dict] = {}
        for rank, source, deinflection, row in matches.values():
            raw = json.loads(row["glossary"])
            structured = glossary.structure(raw, row["expression"])
            if not glossary.has_content(
                structured
            ):  # An entry with nothing left but its source ("たべるの漢字表記") is not shown.
                continue
            reading = (row["reading"] or row["expression"]).replace(
                "\u0261", "g"
            )  # The 兩岸詞典 writes xínɡ with a special g.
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
                    "inflections": transformer.describe(tuple(reversed(deinflection.trace)))
                    if transformer and deinflection.trace
                    else [],
                    "definitions": kept,
                    "score": row["score"],
                    # An entry found by the kana reading of the text keeps how the text writes it (食べる for たべる), or else None.
                    "written": None if rank[1] else deinflection.text,
                    # The pitch accent of a verb or an i-adjective moves as it conjugates (kifuku).
                    "conjugated": bool(group and group["conjugated"]),
                    "origins": group["origins"] if group else [],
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
                    "tags": [tag for tag in row["def_tags"].split() if tag],
                    "term_tags": [tag for tag in row["term_tags"].split() if tag],
                    "glossary": structured,
                    "score": row["score"],
                    "sequence": row["sequence"],
                    "row": row["id"],
                }
            )
            group["score"] = max(group["score"], row["score"])
            # KRDICT's words written in hanja, like 學校 read 학교, need no other form.
            if self.language == "ko" and not HAN_CHARACTER.search(row["expression"]):
                origin = glossary.origin(raw)
                hanja = origin if written_form(origin) else ""
                place = (dictionary["priority"], row["id"])
                group["origins"].append((place, dictionary["id"], hanja, structured))
            if self.language == "ja" and pitch_accent.conjugated(row["rules"].split()):
                group["conjugated"] = True
        return groups

    def _resolve_linked_lemmas(
        self, queries: DictionaryQueries, dicts: dict[int, dict], groups: dict[tuple, dict]
    ) -> dict[str, list[tuple]]:
        """The lemmas of the entries that only link to them (a conjugated form's link to its infinitive) are looked
        up as candidates of their own, so that clicking the form shows the lemma's entry; _without_shown_links then
        hides the link and keeps its labels on the lemma. A lemma already shown (by a deinflection, say) is not
        looked up again, and a target matches a row by its headword first, by its reading when no headword does
        (wiktionary-to-yomitan links to спасти́, the reading of its спасти row). Returns each target with the groups
        it was looked up as."""
        shown = {group["expression"] for group in groups.values()}
        wanted: dict[str, str] = {}  # The lemma and the source text that led to it.
        for group in groups.values():
            targets = _link_targets(group)
            if targets is None:
                continue
            for target in targets:
                if target not in shown:
                    wanted.setdefault(target, group["source"])
        if not wanted:
            return {}
        by_headword: dict[str, list] = {}
        by_pronunciation: dict[str, list] = {}
        for row in queries.terms(list(dicts), list(wanted)):
            if row["expression"] in wanted:
                by_headword.setdefault(row["expression"], []).append(row)
            if row["reading"] in wanted:
                by_pronunciation.setdefault(row["reading"], []).append(row)
        matches: dict[int, tuple] = {}
        rows_of: dict[str, list] = {target: [] for target in wanted}
        for target, source in wanted.items():
            for row in by_headword.get(target) or by_pronunciation.get(target, []):
                # One step away from the text, like a deinflection, so the lemma sorts after the direct matches.
                rank = (len(source), True, -1, True)
                best = matches.get(row["id"])
                if best is None or rank > best[0]:
                    matches[row["id"]] = (rank, source, Deinflection(target, 0, ()), row)
                rows_of[target].append(row)
        for key, group in self._group(matches, dicts).items():
            groups.setdefault(key, group)
        resolved: dict[str, list[tuple]] = {}
        for target, rows in rows_of.items():
            keys = []
            for row in rows:
                reading = (row["reading"] or row["expression"]).replace("ɡ", "g")
                key = (row["expression"], reading_key(reading, self.language))
                if key in groups and key not in keys:
                    keys.append(key)
            if keys:
                resolved[target] = keys
        return resolved

    def _same_reading(self, item: dict, group: dict) -> bool:
        return not item["reading"] or reading_key(item["reading"], self.language) == reading_key(
            group["reading"], self.language
        )

    def _add_frequencies_and_pronunciations(
        self, queries: DictionaryQueries, dicts: dict[int, dict], groups: dict[tuple, dict]
    ) -> None:
        expressions = list({group["expression"] for group in groups.values()})
        freqs = queries.frequencies(dicts, expressions)
        sounds = queries.pronunciations(dicts, expressions)
        for group in groups.values():
            group["frequencies"] = [
                frequency
                for frequency in sorted(freqs.get(group["expression"], []), key=lambda frequency: frequency["priority"])
                if self._same_reading(frequency, group)
            ]
            group["pronunciations"] = [
                {field: value for field, value in sound_entry.items() if field != "priority"}
                for sound_entry in sorted(sounds.get(group["expression"], []), key=lambda sound: sound["priority"])
                if self._same_reading(sound_entry, group)
            ]
            if self.language == "ja":
                self._add_pitch_patterns(group)
            # The rank comes from the first frequency list that has the word, and smaller means more frequent.
            group["frequency_rank"] = next(
                (
                    frequency["value"]
                    for frequency in group["frequencies"]
                    if isinstance(frequency["value"], (int, float))
                ),
                float("inf"),
            )

    @staticmethod
    def _add_pitch_patterns(group: dict) -> None:
        """The pattern of each pitch accent (heiban, kifuku...), and the card's: its first dictionary's first."""
        group["pitch"] = ""
        for pronunciation in group["pronunciations"]:
            if "pitches" not in pronunciation:
                continue
            reading = pronunciation["reading"] or group["reading"]
            pronunciation["patterns"] = [
                pitch_accent.pattern(reading, position, group.get("conjugated", False))
                if isinstance(position, int)
                else ""
                for position in pronunciation["pitches"]
            ]
            if not group["pitch"]:  # The first pitch is the one that fits the reading.
                position = next(
                    (pitch for pitch, pattern in zip(pronunciation["pitches"], pronunciation["patterns"]) if pattern),
                    None,
                )
                if position is not None:
                    group["pitch"] = pitch_accent.marker(position, group.get("conjugated", False))

    @staticmethod
    def _order(groups: dict[tuple, dict]) -> list[dict]:
        """Longest match first, then the word as written over its kana reading (食べる before たべる), the least
        inflected, the headword over the reading, the Taiwan reading (when Taiwanese pronunciation is forced), the most
        frequent, the first dictionary, the best score."""
        return sorted(
            groups.values(),
            key=lambda group: (
                -group["rank"][0],
                -group["rank"][1],
                -group["rank"][2],
                not group["rank"][3],
                "taiwan_reading" not in group,
                group["frequency_rank"],
                min(definition["priority"] for definition in group["definitions"]),
                -group["score"],
            ),
        )[:MAX_RESULTS]

    @staticmethod
    def _finish_definitions(queries: DictionaryQueries, ordered: list[dict]) -> None:
        """Definitions in the dictionaries' order, without repeats, with the notes of their tags."""
        tag_cache: dict[int, dict] = {}
        for group in ordered:
            group["definitions"].sort(
                key=lambda definition: (definition["priority"], definition["row"])
            )  # Senses keep the dictionary's order.
            group["definitions"] = merge_definitions(group["definitions"])
            for definition in group["definitions"]:
                names = set(definition["tags"]) | set(definition["term_tags"])
                notes = queries.tag_notes(definition["dict_id"], names - set(tag_cache.get(definition["dict_id"], {})))
                tag_cache.setdefault(definition["dict_id"], {}).update(notes)
                definition["tag_info"] = {name: tag_cache[definition["dict_id"]].get(name, {}) for name in names}
            _add_hanja(group)
            del group["rank"]
            del group["frequency_rank"]

    @staticmethod
    def _add_characters(queries: DictionaryQueries, dicts: dict[int, dict], ordered: list[dict], language: str) -> None:
        """The sheets of the characters of each word (of its hanja in Korean), which the popup opens on a click: from
        the character dictionaries, or only the strokes of a stroke order. A sheet says whether a stroke order of the
        language draws its character: the strokes themselves are only sent when it opens (stroke_order())."""
        written = {id(group): group["expression"] + group.get("hanja", "") for group in ordered}
        found = queries.characters(dicts, list(written.values()))
        sheets = {character: _character_sheet(character, entries, language) for character, entries in found.items()}
        stroke_orders = queries.stroke_dictionaries(preferences.stroke_orders(language).sheets)
        if stroke_orders:
            characters = list(
                dict.fromkeys(character for text in written.values() for character in HAN_CHARACTER.findall(text))
            )
            for character in queries.stroked_characters(stroke_orders, characters):
                sheets.setdefault(character, _character_sheet(character, [], language))["strokes"] = True
        for group in ordered:
            group["characters"] = [
                sheets[character]
                for character in dict.fromkeys(HAN_CHARACTER.findall(written[id(group)]))
                if character in sheets
            ]

    @staticmethod
    def _other_saved_readings(group: dict, ordered: list[dict]) -> list[str]:
        """The other readings a word of the list of Taiwan readings may have been saved under: with the Taiwan reading
        forced, the dictionaries' (the one it replaced, and for a word of several characters the other entries': 垃圾
        lājī for lèsè); without it, the Taiwan one it would get."""
        taiwan = group.get("taiwan_reading")
        if taiwan:
            readings = [taiwan["replaced"]] if taiwan["replaced"] else []
            if len(group["expression"]) > 1:
                readings += [
                    other["reading"]
                    for other in ordered
                    if other is not group and other["expression"] == group["expression"]
                ]
            return readings
        alias = group.pop("_taiwan_alias", None)
        return [alias] if alias else []

    def _add_statuses(self, ordered: list[dict]) -> None:
        """The form the word is saved under, its status, and for Chinese its script and its other form."""
        language = self.language
        for group in ordered:
            # A word found by its kana reading (たべる for 食べる) is saved as written in the text, with たべる as its reading.
            form = group.get("written") or words.preferred_form(language, group["expression"])
            group["form"] = form
            group["status"] = words.status_of(language, form, group["reading"])
            # A word of the Taiwan readings list may be saved under another reading from before "Force Taiwanese pronunciation" changed.
            # It keeps its status under that reading (status_reading).
            others = self._other_saved_readings(group, ordered)  # This always takes the private _taiwan_alias out.
            for reading in others if group["status"]["status"] == "new" else ():
                saved = words.status_of(language, form, reading)
                if saved["status"] != "new":
                    group["status"], group["status_reading"] = saved, reading
                    break
            if language in CHINESE_LANGUAGES:
                group["script"] = chinese_script(group["expression"])
                other = chinese_counterpart(group["expression"], language)
                group["counterpart"] = {"script": other[0], "expression": other[1]} if other else None


def lookup(language: str, text: str) -> dict:
    """Entries for `text` (the text from the cursor onwards), longest match first."""
    return DictionaryLookup(language, text).run()


def lookup_selection(language: str, text: str) -> dict:
    """Entries for exactly `text` (words selected in the page): the dictionaries' when they have it, else one entry
    without definitions ("free": True), so that a card can still be made of it (好嗎, a set phrase)."""
    text = text.strip()
    result = lookup(language, text)
    result["entries"] = [entry for entry in result["entries"] if entry["length"] == len(text)]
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
    shown = [entry for entry in entries if recommended.UNIHAN_TAG not in entry["tags"]] or entries
    readings: dict[tuple, dict] = {}
    for entry in shown:
        # Mandarin is shown in pinyin or zhuyin, as the user reads it.
        onyomi = [words.display_reading(language, character, reading_entry) for reading_entry in entry["onyomi"]]
        reading = readings.setdefault(
            (tuple(onyomi), tuple(entry["kunyomi"])), {"onyomi": onyomi, "kunyomi": entry["kunyomi"], "meanings": []}
        )
        reading["meanings"] += [meaning for meaning in entry["meanings"] if meaning not in reading["meanings"]]
    stats: dict = {}
    for entry in entries:
        for key, value in entry["stats"].items():
            stats.setdefault(key, value)
    return {
        "character": character,
        "entries": [
            reading_entry
            for reading_entry in readings.values()
            if reading_entry["onyomi"] or reading_entry["kunyomi"] or reading_entry["meanings"]
        ],
        "stats": stats,
        "frequencies": entries[0]["frequencies"] if entries else [],
    }


def stroke_order(language: str, character: str) -> dict | None:
    """{"data", "credit"}: how a character's sheet draws it, in the stroke orders of the language (None: none
    installed has it)."""
    with database.session() as conn:
        queries = DictionaryQueries(conn)
        orders = queries.stroke_dictionaries(preferences.stroke_orders(language).sheets)
        order = queries.stroke_order(orders, character)
    return {"data": order["data"], "credit": order["credit"]} if order else None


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
    if not tokens or any(HAN_CHARACTER.search(token["text"]) and not token["pinyin"] for token in tokens):
        return ""
    return " ".join(display_pinyin(token["pinyin"], "pinyin").replace(" ", "") for token in tokens if token["pinyin"])


def _japanese_reading(text: str) -> str:
    """The kana of the words of `text`, their conjugated endings included: 食べたい店 たべたいみせ."""
    tokens = segmentation.segment("ja", text)
    found: dict[str, str] = {}
    with database.session() as conn:
        for expression, reading, _ in DictionaryQueries(conn).readings(
            "ja", [token[2] for token in tokens if token[2]]
        ):
            found.setdefault(expression, reading or expression)
    parts, pos = [], 0
    for start, length, headword in tokens:
        surface = text[start : start + length]
        parts += [
            text[pos:start],
            inflected_reading(surface, headword, found.get(headword)) if headword in found else surface,
        ]
        pos = start + length
    reading = "".join([*parts, text[pos:]])
    return "" if HAN_CHARACTER.search(reading) else reading
