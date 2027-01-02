"""The player's settings, the same for every video."""
from miningcat.config.paths import paths
from miningcat.infrastructure.files.json_files import read_json, write_json

DEFAULT_SETTINGS = {
    "sub_size": 34,  # The size is in px, for subtitles over the video.
    "sub_display": "shown",  # Main subtitles are "shown", "blur" until hovered, or "hidden".
    "second_display": "shown",  # Second subtitles have the same choices.
    "hide_mastered": False,  # Lines without a new or learning word can be hidden over the video.
    "auto_pause": False,  # The video can pause at the end of every subtitle.
    "colors": "status",  # Words are coloured by status, unless this is "off".
    "list": True,  # A subtitle list can be shown next to the video.
    "audio_before": 200,  # Cards keep this many ms of audio before and after a line.
    "audio_after": 200,
    "secondary_translation": True,  # The second subtitles' lines become the card's sentence translation.
    "fullwidth_punctuation": True,  # ASCII punctuation in Chinese or Japanese subtitles is replaced, as in , → ，.
    "remux_mkv": False,  # MKV videos are repackaged as MP4, for browsers that accept MKV but play it badly.
}

AUDIO_MARGIN_MAX_MS = 3000

_DISPLAYS = ("shown", "blur", "hidden")
_CHOICES = {"sub_display": _DISPLAYS, "second_display": _DISPLAYS, "colors": ("status", "off")}


def get_settings() -> dict:
    return {**DEFAULT_SETTINGS, **read_json(paths.player_settings, {})}


def save_settings(values: dict) -> dict:
    settings = get_settings()
    for key, default in DEFAULT_SETTINGS.items():
        if key not in values:
            continue
        value = values[key]
        if isinstance(default, bool):
            settings[key] = bool(value)
        elif key in ("sub_size", "audio_before", "audio_after"):
            low, high = (14, 80) if key == "sub_size" else (0, AUDIO_MARGIN_MAX_MS)
            try:
                settings[key] = max(low, min(high, int(value)))
            except (TypeError, ValueError):
                continue
        elif value in _CHOICES[key]:
            settings[key] = value
    write_json(paths.player_settings, settings)
    return settings
