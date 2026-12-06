"""The sentence audio cut for the card creator (from a video, an audiobook or a game), as a data URL: in the cards' format of the settings, or as the WAV of the card creator's waveform."""

import base64

from miningcat.application import anki
from miningcat.infrastructure.media.audio_clip import CODECS, Encoding


def requested_encoding(body: dict) -> Encoding:
    """The cards' encoding, or the WAV of the card creator's waveform (`format` "wav").
    The waveform always has the voice filter: it draws a single channel, so it must be mono."""
    if body.get("format") == "wav":
        return Encoding("wav", None, voice_filter=True)
    return anki.card_audio()


def clip_json(data: bytes, encoding: Encoding) -> dict:
    """{data: data URL, name: sentence.<extension>} for the card creator's "Sentence audio"."""
    codec = CODECS[encoding.fmt]
    return {
        "data": f"data:{codec.mime};base64," + base64.b64encode(data).decode("ascii"),
        "name": f"sentence.{codec.extension}",
    }
