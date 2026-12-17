from enum import Enum
from pathlib import Path


class AudioSourceMode(Enum):
    """How the audio files of an audiobook become its chapters."""

    MULTI_AUDIO = "multi_audio"  # Each of several files is one chapter.
    SINGLE_M4B = "single_m4b"  # One .m4b file is split by its chapter markers.
    SINGLE_AUDIO = "single_audio"  # One file is one chapter.

    @classmethod
    def of(cls, files: list[Path]) -> AudioSourceMode:
        if len(files) > 1:
            return cls.MULTI_AUDIO
        if files[0].suffix.lower() == ".m4b":
            return cls.SINGLE_M4B
        return cls.SINGLE_AUDIO
