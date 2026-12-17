"""Every study language is in each engine's table, unless the table says why not."""

import pytest

from miningcat.domain.dictionary import recommended
from miningcat.domain.languages.study_language import STUDY_LANGUAGES
from miningcat.domain.text import language_detection
from miningcat.infrastructure.speech import omnivoice_tts, qwen3_asr
from miningcat.infrastructure.translation import nllb, qwen3
from miningcat.infrastructure.word_audio import wikimedia

STUDY_LANGUAGE_KEYS = {language.key for language in STUDY_LANGUAGES}
NOT_LATIN = {"zh", "yue", "nan", "ja", "ko", "ru", "uk"}

# Each table gives the keys it has and the study languages left out on purpose (a missing key fails silently).
TABLES = {
    "NLLB translation": (set(nllb.CODES), {"nan"}),  # NLLB has no Taigi.
    "Qwen3 translation": (set(qwen3.NAMES), set()),
    "Qwen3-ASR transcription": (set(qwen3_asr.QWEN_LANGUAGES), {"uk"}),  # Qwen3-ASR has no Ukrainian.
    "Wikimedia word audio": (set(wikimedia.FILE_PREFIXES), set()),
    "OmniVoice reference texts": (set(omnivoice_tts.REFERENCE_TEXTS), set()),
    # Languages in other scripts are told apart by their characters, not by frequent words.
    "Language detection hints": (set(language_detection._LATIN_HINTS), NOT_LATIN),
    # Taigi's dictionaries belong to a separate project.
    "One-click dictionaries": ({key for source in recommended.SOURCES for key in source.languages}, {"nan"}),
}


@pytest.mark.parametrize("table", TABLES)
def test_every_study_language_is_in_the_table_or_left_out_on_purpose(table):
    keys, left_out = TABLES[table]
    assert STUDY_LANGUAGE_KEYS - keys == left_out
