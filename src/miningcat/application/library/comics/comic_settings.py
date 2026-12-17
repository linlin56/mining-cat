"""The comic reader's settings, the same for every comic."""
from miningcat.config.paths import paths
from miningcat.infrastructure.files.json_files import read_json, write_json

DEFAULT_SETTINGS = {
    "spread": "auto",  # The layout is "single", "double", or "auto" for two pages side by side when the window is wide.
    "first_single": True,  # In two-page spreads the cover stands alone, so that the spreads match the printed book.
    "text": "hover",  # OCR text over the page is "hover" under the cursor, "always", or "boxes" for outlines.
    "colors": "status",  # Words are coloured by status when the text is shown, unless this is "off".
    "i1": True,  # Recommended (i+1) sentences are underlined.
}

_CHOICES = {"spread": ("auto", "single", "double"), "text": ("hover", "always", "boxes"), "colors": ("status", "off")}


def get_settings() -> dict:
    return {**DEFAULT_SETTINGS, **read_json(paths.comic_settings, {})}


def save_settings(values: dict) -> dict:
    settings = get_settings()
    for key, default in DEFAULT_SETTINGS.items():
        if key not in values:
            continue
        if isinstance(default, bool):
            settings[key] = bool(values[key])
        elif values[key] in _CHOICES[key]:
            settings[key] = values[key]
    write_json(paths.comic_settings, settings)
    return settings
