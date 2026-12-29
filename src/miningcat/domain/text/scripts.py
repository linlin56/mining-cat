"""Writing systems, as regular expressions matching one character."""

import re

# This matches CJK ideographs, hiragana and katakana, half-width katakana included.
CJK = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uff66-\uff9f]")
# This matches Hangul syllables and compatibility jamo.
HANGUL = re.compile(r"[\uac00-\ud7a3\u3131-\u314e\u314f-\u3163]")
LATIN_LETTER = re.compile(r"[A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff]")
CYRILLIC = re.compile(r"[\u0400-\u04ff]")
# Taigi is written in Hanji, in romanization (Tâi-lô, POJ), or both.
HAN_OR_LATIN = re.compile(r"[\u4e00-\u9fffA-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff]")

# This matches Chinese characters (CJK and extension A), as character lists count them.
HAN = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
# This matches what a Japanese character list counts: Chinese characters, hiragana and katakana.
HAN_AND_KANA = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\u3040-\u309f\u30a0-\u30ff]")

# These are the Chinese characters a word is written with, for a regular expression in Python or in JavaScript.
# They are those of CJK, extension A, the compatibility ideographs, the supplementary planes, and the marks written like them: 〇 and 々.
CHINESE_CHARACTERS = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003347f〇々"
# This matches one Chinese character, kanji or hanja.
HAN_CHARACTER = re.compile(f"[{CHINESE_CHARACTERS}]")
