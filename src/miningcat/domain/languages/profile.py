import re
from dataclasses import dataclass
from enum import Enum


class WordSegmentation(Enum):
    """How a text is split into words for a word frequency list."""

    SPACES = "spaces"  # Words are separated by spaces and punctuation.
    CHINESE = "chinese"  # Jieba splits the words.
    JAPANESE = "japanese"  # Janome splits the words.
    TAIGI = "taigi"  # Taibun splits Hanji words, and romanized words are separated by spaces.


class SpeechEngine(Enum):
    """What transcribes a language, or aligns a book on its audiobook. Whisper by default; local models for the
    languages it doesn't know."""

    WHISPER = "whisper"
    QWEN3_ASR = "qwen3"  # Qwen3-ASR transcribes Taigi in Hanji.
    MMS = "mms"  # Meta's MMS aligner does a CTC forced alignment of the romanized text.


@dataclass(frozen=True)
class Voice:
    """An edge-tts voice, or a local one (Meta's MMS voices, see infrastructure/speech/mms_tts.py). OmniVoice's voices
    aren't declared here: every language has one when it's installed (see application/voices.py)."""

    label: str
    voice_id: str


@dataclass(frozen=True)
class CharacterList:
    """A Kanji Grid character list: its language tag, and the characters it counts."""

    tag: str
    characters: re.Pattern


@dataclass(frozen=True)
class LatinOcr:
    """The OCR languages reading the Latin lines of a language: Apple Vision's BCP-47 code, and EasyOCR's."""

    apple: str
    easyocr: str


@dataclass(frozen=True)
class LanguageProfile:
    """Everything the converter, the OCR and the downloads need to know about one language variant.

    Build one with `LanguageProfileBuilder`: most fields have sensible defaults.
    """

    # The dropdowns show the label, which names the region for languages with several standards.
    label: str
    # This is the study language the variant belongs to ("zh", "yue", "ja"...), see study_language.py.
    key: str
    # The dictionary popup and the fonts use this BCP-47 tag for texts in this variant.
    tag: str
    whisper_code: str
    # The MP4 subtitle track metadata uses this three-letter code.
    iso639_2: str
    # Whisper sometimes puts sentence-final punctuation at the start of the next segment, and loses opening marks.
    closing_punct: frozenset[str]
    opening_punct: frozenset[str]
    # Vocabulary or ruby annotations embedded in ebooks are stripped before alignment, and "" means there are none.
    vocab_annotation_pattern: str
    # Apple Vision takes a BCP-47 code, and EasyOCR has its own code.
    ocr_lang_apple: str
    ocr_lang_easyocr: str
    # Text read by OCR without a single character of this script is noise.
    ocr_script: re.Pattern
    # The CJK model loses the tone marks of Taigi's romanizations, so a Latin model reads those lines again.
    # None means that the language's own OCR reads everything.
    latin_ocr: LatinOcr | None
    voices: tuple[Voice, ...]
    # YouTube caption codes are tried in this order of preference.
    youtube_caption_codes: tuple[str, ...]
    # Chinese variants convert their subtitles from OpenCC's "s", "tw" or "hk", and Taigi from any of its systems ("nan").
    # None means that there is no conversion.
    script: str | None
    # Whisper only knows a few languages (like Cantonese) with its large-v3 and turbo checkpoints.
    large_whisper_models_only: bool
    transcriber: SpeechEngine
    aligner: SpeechEngine
    word_segmentation: WordSegmentation
    character_list: CharacterList | None

    @property
    def default_voice(self) -> Voice | None:
        return self.voices[0] if self.voices else None

    def voice_id(self, label: str) -> str | None:
        return next((voice.voice_id for voice in self.voices if voice.label == label), None)
