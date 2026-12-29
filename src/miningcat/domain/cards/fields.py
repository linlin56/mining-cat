import html
import re

from miningcat.domain.cards import note_type

# Each MiningCat card field has a marker that inserts it in a note field.
CARD_FIELDS = {
    "word": "Word",
    "reading": "Reading",
    "zhuyin": "Zhuyin (Mandarin, from the reading)",
    "tailo": "Tâi-lô (Taigi, from the reading)",
    "poj": "Pe̍h-ōe-jī (Taigi, from the reading)",
    "definition": "Definition",
    "sentence": "Sentence",
    "sentence_translation": "Sentence translation",
    "word_readings": "Word with its reading (Mandarin: 字[zi4], Taigi: 字[jī], Japanese: 食[た]べる)",
    "sentence_readings": "Sentence with the reading of every word (Mandarin: 你[ni3]好[hao3], Taigi: 你[lí]好[hó])",
    "notes": "Notes",
    "source": "Source",
    "pitch": "Pitch accent (Japanese: its downstep position, 0 for flat)",
    "frequency": "Frequency (rank in your frequency list)",
    "language": "Language (its tag: zh-Hant, ja, fr…)",
    "image": "Image",
    "audio": "Word audio",
    "sentence_audio": "Sentence audio",
    "hanja": "Hanja (Korean: 紹介하다)",
    "hanja_readings": "Hanja with their hangul (Korean: 紹介[소개]하다)",
}

MEDIA_FIELDS = ("image", "audio", "sentence_audio")

# Each marker goes to the first unused field of the user's note type that matches its pattern, in this order.
# A clear "Definitions" field wins over a "Translation" one, since some note types use "Translation" for the sentence.
_GUESSES = [
    (re.compile(r"sentence.*(audio|sound)|(audio|sound).*sentence", re.I), "{sentence_audio}"),
    # This is the downstep position, and not a pattern name like Lapis' PitchCategories or a recording.
    (re.compile(r"^pitch$|pitch.?(position|accent|num|pos$)", re.I), "{pitch}"),
    (re.compile(r"(audio|sound|pronunciation)", re.I), "{audio}"),
    (re.compile(r"(image|picture|screenshot|photo)", re.I), "{image}"),
    (
        re.compile(r"(translation|english|meaning).*sentence|sentence.*(translation|meaning|english)", re.I),
        "{sentence_translation}",
    ),
    (re.compile(r"(sentence|example|context|phrase)", re.I), "{sentence}"),
    (re.compile(r"(zhuyin|bopomofo)", re.I), "{zhuyin}"),
    (re.compile(r"(t[aâ]i-?l[oô]|tailo)", re.I), "{tailo}"),
    (re.compile(r"(poj|p[eē]h-?[oō]e-?j[iī])", re.I), "{poj}"),
    (re.compile(r"hanja", re.I), "{hanja}"),
    (re.compile(r"(reading|pinyin|furigana|kana|jyutping|pronunciation|romaji)", re.I), "{reading}"),
    (re.compile(r"(definition|meaning|gloss)", re.I), "{definition}"),
    (re.compile(r"(word|expression|vocab|term|hanzi|kanji|front|target|key)", re.I), "{word}"),
    (re.compile(r"(translation|english|back)", re.I), "{definition}"),
    (re.compile(r"(translation|english)", re.I), "{sentence_translation}"),
    (re.compile(r"(source|book|reference)", re.I), "{source}"),
    (re.compile(r"(frequency|freq|rank)", re.I), "{frequency}"),
    (re.compile(r"(note|comment|remark)", re.I), "{notes}"),
    (re.compile(r"^lang(uage)?$", re.I), "{language}"),
]

# Some note types have flag fields like "Is Vocabulary Card", which must never be filled with content.
_FLAG_FIELD = re.compile(r"^is\b", re.I)


def guess_field_templates(field_names: list[str], language: str = "") -> dict[str, str]:
    """Proposes a marker for each field of a note type, from the field names (MiningCat's own note type gets its
    markers for the cards of `language`)."""
    if note_type.is_note_type(field_names):
        known = note_type.field_templates(language)
        return {name: known.get(name, "") for name in field_names}
    templates = dict.fromkeys(field_names, "")
    used = set()
    for pattern, template in _GUESSES:
        if template in used:
            continue
        name = next(
            (
                field_name
                for field_name in field_names
                if not templates[field_name] and not _FLAG_FIELD.match(field_name) and pattern.search(field_name)
            ),
            None,
        )
        if name is not None:
            templates[name] = template
            used.add(template)
    # When nothing is recognised, the word goes on the front and the definition on the back.
    if not used and field_names:
        templates[field_names[0]] = "{word}"
        if len(field_names) > 1:
            templates[field_names[1]] = "{definition}"
    return templates


def media_markup(kind: str, media: dict | None) -> str:
    if not media:
        return ""
    if kind == "image":
        return f'<img src="{html.escape(media["filename"])}">'
    return f"[sound:{media['filename']}]"


_MARKER = re.compile(r"\{([a-z_]+)\}")


def render_template(template: str, fields: dict, media: dict) -> str:
    def replace(match):
        key = match.group(1)
        if key in MEDIA_FIELDS:
            return media_markup("image" if key == "image" else "audio", media.get(key))
        return str(fields.get(key, "") or "")

    return _MARKER.sub(replace, template or "")
