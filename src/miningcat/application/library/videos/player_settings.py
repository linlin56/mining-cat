"""The player's settings, the same for every video."""

import threading

from miningcat.config.paths import paths
from miningcat.infrastructure.files.json_files import read_json, write_json

DEFAULT_SETTINGS = {
    "sub_size": 34,  # The size is in px, for subtitles over the video.
    "sub_display": "shown",  # Main subtitles are "shown", "blur" until hovered, or "hidden".
    "second_display": "shown",  # Second subtitles have the same choices.
    "hide_mastered": False,  # Lines without a new or learning word can be hidden over the video.
    "auto_pause": False,  # The video can pause at the end of every subtitle.
    "shorten_gaps": False,  # Long passages without subtitles can be played faster or skipped.
    "gap_speed": "skip",  # This is their speed, or "skip" to jump over them.
    "gap_min": 2.0,  # Gaps shorter than this many seconds are played as they are.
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
GAP_SPEEDS = ("1.25", "1.5", "2", "3", "4", "6", "8", "skip")
_CHOICES = {
    "sub_display": _DISPLAYS,
    "second_display": _DISPLAYS,
    "colors": ("status", "off"),
    "gap_speed": GAP_SPEEDS,
}

# These are the lowest and highest values of the numbers, which the pages show too.
RANGES = {
    "sub_size": (14, 80),
    "gap_min": (0, 5),
    "audio_before": (0, AUDIO_MARGIN_MAX_MS),
    "audio_after": (0, AUDIO_MARGIN_MAX_MS),
}

_lock = threading.Lock()  # Two changes saved at once would each write the file without the other.


def get_settings() -> dict:
    return {**DEFAULT_SETTINGS, **read_json(paths.player_settings, {})}


def save_settings(values: dict) -> dict:
    with _lock:
        settings = get_settings()
        for key, default in DEFAULT_SETTINGS.items():
            if key not in values:
                continue
            value = values[key]
            if isinstance(default, bool):
                settings[key] = bool(value)
            elif key in RANGES:
                low, high = RANGES[key]
                try:
                    settings[key] = max(low, min(high, type(default)(value)))
                except (TypeError, ValueError):
                    continue
            elif value in _CHOICES[key]:
                settings[key] = value
        write_json(paths.player_settings, settings)
        return settings
