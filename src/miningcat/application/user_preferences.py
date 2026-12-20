"""The user's preferences for every page (Settings › Preferences), kept in user/user-config.json."""

from miningcat.config.paths import paths
from miningcat.infrastructure.files.json_files import read_json, write_json
from miningcat.infrastructure.ocr.engine import AUTO, ENGINES

# Each preference and its choices, the first one by default.
CHOICES = {
    "theme": ("system", "light", "dark"),  # This is the colour mode, and "system" follows the OS.
    "highlights": ("default", "deutan", "tritan"),  # These are the highlight colours of the text, for colour blindness.
    "heatmap": (
        "orange",
        "green",
        "blue",
        "purple",
        "pink",
        "rainbow",
    ),  # This is the colour of the home page's heatmap of reviews.
    "discord": ("on", "off"),  # The Discord status shows what the user does in MiningCat.
    "updates": ("ask", "launch"),  # Updates are offered by the home page, or done at launch.
    # The achievements (application/achievements.py) are off until the user turns them on; "ask": the home page offers them.
    "achievements": ("ask", "on", "off"),
    # The language of the interface (menus, buttons, messages), not of the languages studied.
    "ui_language": ("en", "fr"),
    "ocr_engine": (
        AUTO,
        *ENGINES,
    ),  # This is the OCR engine of Settings › Components, and "auto" picks the best one here.
}


def get_preferences() -> dict:
    saved = read_json(paths.user_config, {})
    if not isinstance(saved, dict):
        saved = {}
    return {key: saved[key] if saved.get(key) in choices else choices[0] for key, choices in CHOICES.items()}


def save_preferences(values: dict) -> dict:
    """Keeps the known preferences of `values` with a valid choice; the others are left as they are."""
    preferences = get_preferences()
    for key, choices in CHOICES.items():
        if values.get(key) in choices:
            preferences[key] = values[key]
    write_json(paths.user_config, preferences)
    return preferences


def ocr_engine() -> str:
    """The OCR engine chosen (infrastructure/ocr/engine.py's ENGINES), or "auto"."""
    return get_preferences()["ocr_engine"]
