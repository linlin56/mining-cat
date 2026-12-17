from miningcat.domain.dictionary import recommended
from miningcat.domain.languages import CHINESE_LANGUAGES
from miningcat.domain.words.forms import READING_SYSTEMS, SCRIPTS
from miningcat.domain.words.status import WordError
from miningcat.infrastructure.persistence.settings_store import settings

_SCRIPTS_SETTING = "chinese_scripts"  # Each language maps to traditional, simplified or both.
_READING_SYSTEMS_SETTING = "reading_systems"  # Mandarin uses pinyin or zhuyin, and Taigi uses tailo or poj.
_TAIWAN_READINGS_SETTING = "taiwan_readings"  # When this is on, MiningCat's Taiwan readings win over the dictionaries'.
_STROKE_ORDERS_SETTING = "stroke_orders"  # Mandarin follows taiwan or china.
# The standards of stroke order a language can follow: those of its stroke orders installed in one click.
STROKE_ORDERS = {
    language: recommended.stroke_standards(language)
    for source in recommended.SOURCES
    if source.stroke_standard
    for language in source.languages
}


def taiwan_readings() -> bool:
    """Whether the Mandarin readings are forced to the Taiwan ones of MiningCat's list."""
    return bool(settings.get(_TAIWAN_READINGS_SETTING, False))


def set_taiwan_readings(enabled: bool) -> None:
    settings.set(_TAIWAN_READINGS_SETTING, bool(enabled))


def taiwan_readings_apply(language: str) -> bool:
    return language == "zh" and taiwan_readings()


def chinese_script_preference(language: str) -> str:
    """The Chinese script the user learns: words are saved in it."""
    return (settings.get(_SCRIPTS_SETTING, {}) or {}).get(language, "both")


def set_chinese_script_preference(language: str, script: str) -> None:
    if language not in CHINESE_LANGUAGES or script not in SCRIPTS:
        raise WordError("Invalid script setting.")
    prefs = settings.get(_SCRIPTS_SETTING, {}) or {}
    prefs[language] = script
    settings.set(_SCRIPTS_SETTING, prefs)


def stroke_order(language: str) -> str:
    """The standard of the stroke order the character sheets show ("" for none): Mandarin's Taiwan or China, chosen in
    the settings, by default Taiwan's for those who learn traditional characters or Taiwan's readings."""
    standards = STROKE_ORDERS.get(language)
    if not standards:
        return ""
    chosen = (settings.get(_STROKE_ORDERS_SETTING, {}) or {}).get(language)
    if chosen in standards:
        return chosen
    if language == "zh":
        return "taiwan" if chinese_script_preference(language) == "traditional" or taiwan_readings() else "china"
    return standards[0]


def set_stroke_order(language: str, standard: str) -> None:
    if standard not in STROKE_ORDERS.get(language, ()):
        raise WordError("Invalid stroke order setting.")
    prefs = settings.get(_STROKE_ORDERS_SETTING, {}) or {}
    prefs[language] = standard
    settings.set(_STROKE_ORDERS_SETTING, prefs)


def reading_system(language: str) -> str:
    """How Mandarin and Taigi readings are shown ("" for other languages)."""
    if language not in READING_SYSTEMS:
        return ""
    return (settings.get(_READING_SYSTEMS_SETTING, {}) or {}).get(language, READING_SYSTEMS[language][0])


def set_reading_system(language: str, system: str) -> None:
    if system not in READING_SYSTEMS.get(language, ()):
        raise WordError("Invalid reading setting.")
    prefs = settings.get(_READING_SYSTEMS_SETTING, {}) or {}
    prefs[language] = system
    settings.set(_READING_SYSTEMS_SETTING, prefs)
