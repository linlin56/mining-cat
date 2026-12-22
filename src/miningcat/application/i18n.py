"""The interface languages (English, French), kept in interfaces/web/translations/<lang>.json.

The keys are dot-separated paths ( "nav.home", "settings.title" ). The English file is the reference:
a key missing in another language falls back to English, and a key missing everywhere returns the key itself.
"""

import json
from pathlib import Path

from miningcat.application import user_preferences

TRANSLATIONS_DIR = Path(__file__).parent.parent / "interfaces" / "web" / "translations"

# Each language's name in its own tongue, shown in the choice of Settings › Preferences.
NAMES = {"en": "English", "fr": "Français"}

_cache: dict[str, dict] = {}


def available_languages() -> list[str]:
    """The language codes of the translation files present."""
    return sorted(path.stem for path in TRANSLATIONS_DIR.glob("*.json"))


def _load(language: str) -> dict:
    if language not in _cache:
        path = TRANSLATIONS_DIR / f"{language}.json"
        _cache[language] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return _cache[language]


def _flatten(data: dict, prefix: str = "") -> dict[str, str]:
    """Flattens nested dictionaries into dot-separated keys."""
    result: dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            result.update(_flatten(value, full_key))
        else:
            result[full_key] = str(value)
    return result


_flat_cache: dict[str, dict[str, str]] = {}


def _flat(language: str) -> dict[str, str]:
    if language not in _flat_cache:
        _flat_cache[language] = _flatten(_load(language))
    return _flat_cache[language]


def coverage(language: str) -> int:
    """The share of the English reference keys that `language` translates, as a percentage (English: 100).

    A key present but empty counts as missing, like the fallback to English treats it.
    """
    reference = _flat("en")
    if language == "en" or not reference:
        return 100
    translated = _flat(language)
    return round(100 * sum(1 for key in reference if translated.get(key)) / len(reference))


def describe_languages() -> list[dict]:
    """The interface languages available, each with its code, its own name and its coverage of the English keys."""
    return [{"code": code, "name": NAMES.get(code, code), "coverage": coverage(code)} for code in available_languages()]


def current_language() -> str:
    """The UI language chosen in the preferences, or English."""
    language = user_preferences.get_preferences().get("ui_language", "en")
    return language if language in available_languages() else "en"


def translate(key: str, language: str | None = None, **kwargs: object) -> str:
    """The translation of `key` in `language` (the current one by default), with `kwargs` formatted in.

    Falls back to English, then to the key itself. Unknown `kwargs` are left as {name} placeholders.
    """
    lang = language or current_language()
    text = _flat(lang).get(key) or _flat("en").get(key) or key
    for name, value in kwargs.items():
        text = text.replace("{" + name + "}", str(value))
    return text


def page_data() -> dict:
    """What the scripts of the pages need to speak the current language. `messages`: the server's own messages, always
    in English, each with its translation ([] in English)."""
    language = current_language()
    messages = [
        [text, translate(key, language)]
        for key, text in _flat("en").items()
        if language != "en" and key.startswith("messages.")
    ]
    return {"language": language, "translations": all_translations(language), "messages": messages}


def all_translations(language: str | None = None) -> dict[str, str]:
    """Every translation of `language` (the current one by default) as a flat dict, for the web pages."""
    lang = language or current_language()
    result = _flat("en")
    if lang != "en":
        result = {**result, **_flat(lang)}
    return result
