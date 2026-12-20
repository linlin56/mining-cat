"""The language the user studies, chosen on the home page: the pages only show its books, videos and words."""

from miningcat.application import i18n
from miningcat.application.mining import dictionaries, preferences, words
from miningcat.domain.languages import CHINESE_LANGUAGES, LANGUAGES, NATIVE_NAMES, TWO_SCRIPT_LANGUAGES, Language
from miningcat.infrastructure.persistence.settings_store import settings

SETTING = "study_language"

# The script-form labels of tags(), translated for the interface (the tags themselves stay the identifiers).
_TAG_LABEL_KEYS = {
    "Traditional characters": "common.traditional_characters",
    "Simplified characters": "common.simplified_characters",
}


def _tag_label(label: str) -> str:
    key = _TAG_LABEL_KEYS.get(label)
    return i18n.translate(key) if key else label


def current() -> str | None:
    language = settings.get(SETTING)
    return language if language in LANGUAGES else None


def set_current(language: str) -> None:
    if language not in LANGUAGES:
        raise ValueError(f"Unknown language: {language!r}")
    settings.set(SETTING, language)


def _prefers_simplified(language: str) -> bool:
    return language in CHINESE_LANGUAGES and preferences.chinese_script_preference(language) == "simplified"


def converter_languages(language: str | None) -> list[Language]:
    """The converter's variants of a study language, the script the user learns first."""
    if not language:
        return []
    variants = Language.variants_of(language)
    if _prefers_simplified(language):
        variants.sort(key=lambda lang: lang is not Language.MANDARIN_CN)
    return variants


def tags(language: str | None) -> list[tuple[str, str]]:
    """(BCP-47 tag, label) of the forms a book or a video of the language can take, for their language setting."""
    if language == "zh":
        both = [("zh-Hant", "Traditional characters"), ("zh-Hans", "Simplified characters")]
        return both[::-1] if _prefers_simplified(language) else both
    if language == "yue":
        return [("yue-Hant", "Cantonese")]
    return [(language, LANGUAGES[language])] if language else []


def default_tag(language: str | None) -> str:
    """The tag of what the user adds while studying a language."""
    return tags(language)[0][0] if language else "und"


def _name(language: str) -> str:
    """The language's name in the interface language, or its English name when it has no translation key."""
    key = f"languages.{language}"
    translated = i18n.translate(key)
    return translated if translated != key else LANGUAGES[language]


def describe(language: str | None) -> dict | None:
    if not language:
        return None
    return {
        "id": language,
        "name": _name(language),
        "native": NATIVE_NAMES.get(language, ""),
        "chinese": language in CHINESE_LANGUAGES,
        "two_scripts": language in TWO_SCRIPT_LANGUAGES,
        "tag": default_tag(language),
        "tags": [{"tag": tag, "label": _tag_label(label)} for tag, label in tags(language)],
        "converter": bool(converter_languages(language)),
    }


def overview() -> list[dict]:
    """Every study language, with the user's number of words, dictionaries and frequency lists."""
    counts = words.counts()
    dict_counts: dict[str, int] = {}
    frequency_counts: dict[str, int] = {}
    for dictionary in dictionaries.list_dictionaries():
        # The guided setup counts a file with entries as a dictionary, and one with frequencies as a frequency list.
        if dictionary.get("term_count") or dictionary.get("kanji_count"):
            dict_counts[dictionary["language"]] = dict_counts.get(dictionary["language"], 0) + 1
        if dictionary.get("meta_count"):
            frequency_counts[dictionary["language"]] = frequency_counts.get(dictionary["language"], 0) + 1
    return [
        {
            **describe(key),
            "words": sum((counts.get(key) or {}).values()),
            "dictionaries": dict_counts.get(key, 0),
            "frequency_lists": frequency_counts.get(key, 0),
        }
        for key in LANGUAGES
    ]
