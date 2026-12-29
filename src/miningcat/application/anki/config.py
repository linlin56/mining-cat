import re

from miningcat.domain.cards.errors import AnkiError
from miningcat.domain.languages import LANGUAGES
from miningcat.domain.words.status import DEFAULT_KNOWN_INTERVAL
from miningcat.infrastructure.anki.ankiconnect import AnkiConnect
from miningcat.infrastructure.media.audio_clip import CARD_FORMATS, CODECS, Encoding
from miningcat.infrastructure.persistence.settings_store import settings
from miningcat.infrastructure.speech import omnivoice_tts
from miningcat.infrastructure.translation.install import DEFAULT_MODEL as DEFAULT_TRANSLATION_MODEL
from miningcat.infrastructure.translation.install import MODELS as TRANSLATION_MODELS

DEFAULT_URL = "http://127.0.0.1:8765"
DEFAULT_TAG = "mining-cat"
OLD_DEFAULT_TAG = "miningcat"
_SETTING = "anki"
# Each sentence audio format has its bitrates in kb/s and its default bitrate.
AUDIO_FORMATS = {
    audio_format: {"bitrates": list(CODECS[audio_format].bitrates), "default": CODECS[audio_format].default_bitrate}
    for audio_format in CARD_FORMATS
}


def get_config() -> dict:
    """The settings of the cards (they also hold the voice reading the sentences, and the translation language)."""
    config = settings.get(_SETTING, {}) or {}
    config.setdefault("url", DEFAULT_URL)
    config.setdefault("known_interval", DEFAULT_KNOWN_INTERVAL)
    config.setdefault("notes", {})  # Each language has a deck, a model, its fields as {note field: template}, and tags.
    config.setdefault("sync", {})  # Each language has a list of {deck, field, reading_field}.
    # Each language has the {deck, follow, basic_hanja} of its writing cards (application/anki/writing.py).
    config.setdefault("writing", {})
    config.setdefault("tts_voices", {})  # Each language has the voice reading its sentences, and "" means none.
    # OmniVoice reads the sentences locally, or Edge's faster online voices when this is on, with OmniVoice taking over when Edge fails.
    config.setdefault("tts_use_edge", True)
    config.setdefault(
        "tts_steps", omnivoice_tts.DEFAULT_STEPS
    )  # These are OmniVoice's diffusion steps (omnivoice_tts.STEPS).
    config.setdefault(
        "translation_language", "en"
    )  # Sentences are translated to this language, and "" means that they are not translated.
    config.setdefault("translation_model", DEFAULT_TRANSLATION_MODEL)  # This model translates them (install.MODELS).
    # Qwen3 also translates the cards' sentences when it is the model, and NLLB-200 does otherwise.
    config.setdefault("translation_cards_with_context", False)
    # Sentence audio cut from a video, an audiobook or a game has a format (audio_clip.CARD_FORMATS) and a bitrate in kb/s.
    if config.get("audio_format") not in CARD_FORMATS:  # The format may be unset, or one that no longer exists.
        config["audio_format"] = "mp3"
    if config.get("audio_bitrate") not in CODECS[config["audio_format"]].bitrates:
        config["audio_bitrate"] = CODECS[config["audio_format"]].default_bitrate
    config.setdefault("audio_voice_filter", True)  # The audio is mono, the voices first, at the loudness of speech.
    config.pop("translation_engine", None)  # The model was Argos Translate or NLLB-200 before Argos was removed.
    for setup in config["notes"].values():
        if setup.get("tags") == OLD_DEFAULT_TAG:  # The default tag used to be "miningcat".
            setup["tags"] = DEFAULT_TAG
    return config


def save_config(values: dict) -> dict:
    config = get_config()
    if "url" in values:
        url = str(values["url"] or DEFAULT_URL).strip()
        if not re.match(r"^https?://", url):
            raise AnkiError("The AnkiConnect address must start with http:// or https://")
        config["url"] = url.rstrip("/")
    if "known_interval" in values:
        try:
            config["known_interval"] = max(1, min(3650, int(values["known_interval"])))
        except TypeError, ValueError:
            raise AnkiError("Invalid interval.")
    for language, setup in (values.get("notes") or {}).items():
        if language not in LANGUAGES:
            continue
        if setup is None:
            config["notes"].pop(language, None)
            continue
        config["notes"][language] = {
            "deck": str(setup.get("deck") or ""),
            "model": str(setup.get("model") or ""),
            "fields": {str(key): str(value) for key, value in (setup.get("fields") or {}).items()},
            "tags": str(setup.get("tags") or DEFAULT_TAG),
        }
    if "translation_language" in values:
        target = str(values["translation_language"] or "")
        if target and target not in LANGUAGES:
            raise AnkiError(f"Unknown language: {target!r}")
        config["translation_language"] = target
    if "translation_model" in values:
        name = str(values["translation_model"] or DEFAULT_TRANSLATION_MODEL)
        if name not in TRANSLATION_MODELS:
            raise AnkiError(f"Unknown translation model: {name!r}")
        config["translation_model"] = name
    if "translation_cards_with_context" in values:
        config["translation_cards_with_context"] = bool(values["translation_cards_with_context"])
    for language, voice in (values.get("tts_voices") or {}).items():
        if language not in LANGUAGES:
            continue
        if voice is None:  # The voice goes back to the language's default voice.
            config["tts_voices"].pop(language, None)
        else:
            config["tts_voices"][language] = str(voice)
    if "tts_use_edge" in values:
        config["tts_use_edge"] = bool(values["tts_use_edge"])
    if "tts_steps" in values:
        try:
            steps = int(values["tts_steps"])
        except TypeError, ValueError:
            steps = None
        if steps not in omnivoice_tts.STEPS:
            raise AnkiError(f"The voice quality must be one of {', '.join(map(str, omnivoice_tts.STEPS))} steps.")
        config["tts_steps"] = steps
    if "audio_format" in values or "audio_bitrate" in values:
        fmt = str(values.get("audio_format") or config["audio_format"])
        if fmt not in CARD_FORMATS:
            raise AnkiError(f"Unknown audio format: {fmt!r}")
        codec = CODECS[fmt]
        bitrate = values.get("audio_bitrate", codec.default_bitrate)  # A new format starts at its default bitrate.
        if type(bitrate) is not int or bitrate not in codec.bitrates:
            raise AnkiError(f"The audio bitrate must be one of {', '.join(map(str, codec.bitrates))} kb/s.")
        config["audio_format"], config["audio_bitrate"] = fmt, bitrate
    if "audio_voice_filter" in values:
        if not isinstance(values["audio_voice_filter"], bool):
            raise AnkiError("The voice filter must be on (true) or off (false).")
        config["audio_voice_filter"] = values["audio_voice_filter"]
    for language, sources in (values.get("sync") or {}).items():
        if language not in LANGUAGES:
            continue
        config["sync"][language] = [
            {
                "deck": str(source.get("deck") or ""),
                "field": str(source.get("field") or ""),
                "reading_field": str(source.get("reading_field") or ""),
            }
            for source in (sources or [])
            if source.get("deck") and source.get("field")
        ]
    for language, setup in (values.get("writing") or {}).items():
        if language in LANGUAGES:
            config["writing"][language] = {
                "deck": str(setup.get("deck") or ""),
                "follow": bool(setup.get("follow")),
                "basic_hanja": bool(setup.get("basic_hanja")),
            }
    settings.set(_SETTING, config)
    return config


def card_audio() -> Encoding:
    """How the sentence audio cut for the cards is written: its format, bitrate (kb/s) and voice filter."""
    config = get_config()
    return Encoding(config["audio_format"], config["audio_bitrate"], config["audio_voice_filter"])


def note_setup(language: str) -> dict:
    """The deck, note type and field templates of the cards of a language."""
    setup = get_config()["notes"].get(language)
    if not setup or not setup.get("deck") or not setup.get("model") or not setup.get("fields"):
        raise AnkiError(
            f"Choose the Anki deck and note type for {LANGUAGES.get(language, language)} in Settings › Anki first."
        )
    return setup


def anki() -> AnkiConnect:
    """The AnkiConnect client at the address of the settings."""
    return AnkiConnect(get_config()["url"])
