"""The dictionaries and frequency lists MiningCat offers to install in one click (the guided setup of a language).

Only openly licensed data (each entry names its license, checked by hand), downloaded from where its makers publish
it: MiningCat never hosts a copy. The guided setup shows each one's source and approximate size before anything is
downloaded. Definitions are in English (Wiktionary, KRDICT and JMdict also exist in other languages, imported by
hand)."""

import re
from dataclasses import dataclass

from miningcat.domain.dictionary import stroke_orders
from miningcat.domain.languages import LANGUAGES

DICTIONARY = "dictionary"
FREQUENCY = "frequency"

# The format says how a downloaded file becomes something MiningCat imports (infrastructure/dictionaries/word_lists.py).
YOMITAN = "yomitan"  # A Yomitan zip is imported as it is.
WORD_COUNTS = "word_counts"  # Each line is a word and its count, most frequent first, as in FrequencyWords.
NGSL = "ngsl"  # NGSL's CSV: lemma, rank...
TBCL_LEVELS = "tbcl_levels"  # TBCL's word list (.xlsx) gives words by level.
TBCL_FREQUENCY = "tbcl_frequency"  # This is NAER's general word frequency list (.xlsx).
KRDICT_LEVELS = "krdict_levels"  # KRDICT's Yomitan zip gives its own beginner, intermediate and advanced levels.
UNIHAN = "unihan"  # Unicode's Unihan database (Unihan.zip) makes a character dictionary for each language.
UNIHAN_TAG = "unihan"  # The popup only shows this tag for the characters no other dictionary has.
# Stroke orders are shown on the character sheets (infrastructure/dictionaries/strokes.py).
HANZI_WRITER = "hanzi_writer"  # Each line is one character's JSON in Hanzi Writer's format.
HANJAMASTER = (
    "hanjamaster"  # The zip of HanjaMaster's repository has a JSON file for each character, named by its code point.
)

CC_BY_SA_4 = ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/")
CC_BY_SA_3 = ("CC BY-SA 3.0", "https://creativecommons.org/licenses/by-sa/3.0/")
CC_BY_4 = ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/")
CC_BY_SA_2_KR = ("CC BY-SA 2.0 KR", "https://creativecommons.org/licenses/by-sa/2.0/kr/")
UNICODE_LICENSE = ("Unicode License v3", "https://www.unicode.org/license.txt")
CC_BY_NC_SA_3_TW = ("CC BY-NC-SA 3.0 TW", "https://creativecommons.org/licenses/by-nc-sa/3.0/tw/")
CC_BY_NC_ND_3_TW = ("CC BY-NC-ND 3.0 TW", "https://creativecommons.org/licenses/by-nc-nd/3.0/tw/")
ARPHIC = ("Arphic Public License", "https://ftp.gnu.org/non-gnu/chinese-fonts-truetype/LICENSE")


@dataclass(frozen=True)
class Download:
    """Where the file is. `url`: the file itself. `index_url`: a Yomitan index.json whose downloadUrl is the file
    (the dictionaries that change names with each release). `github`: ("owner/repo", regex of the asset's name), the
    asset of the repository's latest release."""

    url: str = ""
    index_url: str = ""
    github: tuple[str, str] | None = None


@dataclass(frozen=True)
class RecommendedSource:
    id: str
    languages: tuple[str, ...]
    kind: str  # The kind is DICTIONARY or FREQUENCY.
    title: str  # The title is shown, and it names the lists MiningCat builds.
    description: str
    size_mb: float  # This is the rough size of the download.
    source_url: str  # This is the page of the data and of its makers.
    download: Download
    license: tuple[str, str] = CC_BY_SA_4  # The license is a name and the address of its text.
    format: str = YOMITAN
    checked: bool = True  # A checked source is ticked in the guided setup.
    # A source made for one reading system, like CC-CEDICT in zhuyin, is only ticked for the users who read in it.
    reading_system: str = ""
    note: str = ""  # The note is a warning shown under the source, like a non-commercial license.
    attribution: str = ""  # The license asks for this text in the lists MiningCat builds (index.json).
    # A source imported by hand is recognized by the title in its index.json, without its revision ("CC-CEDICT [2026-12-15]").
    index_title: str = ""
    # A stroke order is only ticked for the languages drawn with its standard (stroke_orders.py).
    # Its makers' name is shown under its drawings, as its license asks.
    stroke_standard: str = ""
    credit: str = ""

    @property
    def imported_title(self) -> str:
        return self.index_title or self.title

    def as_dict(self) -> dict:
        """What the guided setup shows."""
        fields = ("id", "kind", "title", "description", "size_mb", "source_url", "note")
        return {name: getattr(self, name) for name in fields}


_WIKTIONARY_URL = "https://github.com/yomidevs/wiktionary-to-yomitan"
_WIKTIONARY_INDEX = "https://huggingface.co/datasets/daxida/wty-release/resolve/main/latest/index/wty-{0}-en-index.json"
_FREQUENCY_WORDS_URL = "https://github.com/hermitdave/FrequencyWords"
_FREQUENCY_WORDS_FILE = (
    "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/{0}/{0}_50k.txt"
)
_CEDICT = "https://github.com/MarvNC/cc-cedict-yomitan"
_CEDICT_FILE = "https://github.com/MarvNC/cc-cedict-yomitan/releases/latest/download/"
_TAIGI = "https://github.com/linlin56/yomitan-dictionaries"
_TAIGI_INDEX = _TAIGI + "/releases/latest/download/linlin56-taigi-{0}.index.json"
_TAIGI_NOTE = (
    "Free for non-commercial use only. © Maryknoll Language Service Center, Bernard L. M. Embree and the "
    "other sources listed in the dictionary: " + _TAIGI
)


_ANIMCJK_URL = "https://github.com/parsimonhi/animCJK"
_HANJAMASTER_URL = "https://github.com/heyday07/hanjamaster-kaiti-strokes"
# The version checked for MiningCat is kept, since the repository has no releases and may change.
_HANJAMASTER_VERSION = "d501861d3037b0e6fc3b54a363cfab16996b9d1c"
_MISSING_STROKES_URL = "https://github.com/linlin56/cantonese-taigi-strokes"


def _wiktionary(language: str, size_mb: float, checked: bool = True, note: str = "") -> RecommendedSource:
    return RecommendedSource(
        id=f"wiktionary-{language}",
        languages=(language,),
        kind=DICTIONARY,
        title="Wiktionary",
        index_title=f"wty-{language}-en",
        description="English Wiktionary's entries, with their forms and inflections (wiktionary-to-yomitan).",
        size_mb=size_mb,
        source_url=_WIKTIONARY_URL,
        download=Download(index_url=_WIKTIONARY_INDEX.format(language)),
        checked=checked,
        note=note,
    )


def _unihan(language: str) -> RecommendedSource:
    return RecommendedSource(
        id=f"unihan-{language}",
        languages=(language,),
        kind=DICTIONARY,
        title=f"Unihan ({LANGUAGES[language]})",
        description="Unicode's database of Chinese characters: their readings, an English meaning, stroke counts "
        "and traditional or simplified forms. Completes the other character dictionaries.",
        size_mb=8.3,
        license=UNICODE_LICENSE,
        source_url="https://www.unicode.org/charts/unihan.html",
        download=Download(url="https://www.unicode.org/Public/UCD/latest/ucd/Unihan.zip"),
        format=UNIHAN,
        attribution="Unicode Han Database (Unihan), © Unicode, Inc., Unicode License v3: "
        "https://www.unicode.org/license.txt",
    )


def _arphic_strokes(
    source_id: str, title: str, description: str, size_mb: float, standard: str, **values
) -> RecommendedSource:
    return RecommendedSource(
        id=source_id,
        languages=tuple(stroke_orders.languages_drawn_with(standard)),
        kind=DICTIONARY,
        title=title,
        description=description,
        size_mb=size_mb,
        license=ARPHIC,
        stroke_standard=standard,
        **values,
    )


def _animcjk(
    source_id: str, title: str, description: str, size_mb: float, standard: str, name: str
) -> RecommendedSource:
    return _arphic_strokes(
        source_id,
        title,
        description,
        size_mb,
        standard,
        source_url=_ANIMCJK_URL,
        download=Download(url=f"https://raw.githubusercontent.com/parsimonhi/animCJK/master/{name}"),
        format=HANZI_WRITER,
        attribution=f"animCJK ({name}), © FM&SH, derived from Arphic Technology's fonts, Arphic Public "
        f"License: {_ANIMCJK_URL}",
        credit="animCJK",
    )


def _completing_strokes(
    source_id: str, title: str, description: str, size_mb: float, standard: str, name: str
) -> RecommendedSource:
    return _arphic_strokes(
        source_id,
        title,
        description,
        size_mb,
        standard,
        source_url=_MISSING_STROKES_URL,
        download=Download(url=f"{_MISSING_STROKES_URL}/releases/latest/download/{name}"),
        format=HANZI_WRITER,
        attribution="cantonese-taigi-strokes, by linlin56, outlines from TW-Kai (Taiwan's Ministry of Digital Affairs) "
        f"and Free HK Kai (CC BY 4.0), Arphic Public License: {_MISSING_STROKES_URL}",
        credit="cantonese-taigi-strokes",
    )


def _subtitle_frequencies(language: str, size_mb: float, note: str = "") -> RecommendedSource:
    return RecommendedSource(
        id=f"frequency-words-{language}",
        languages=(language,),
        kind=FREQUENCY,
        title=f"{LANGUAGES[language]} subtitle frequencies",
        description="The 50,000 most frequent words of the OpenSubtitles 2018 subtitles.",
        size_mb=size_mb,
        source_url=_FREQUENCY_WORDS_URL,
        download=Download(url=_FREQUENCY_WORDS_FILE.format(language)),
        format=WORD_COUNTS,
        note=note,
        attribution="Hermit Dave, FrequencyWords (OpenSubtitles 2018), CC BY-SA 4.0: " + _FREQUENCY_WORDS_URL,
    )


SOURCES: tuple[RecommendedSource, ...] = (
    # These sources are for Mandarin.
    RecommendedSource(
        id="cc-cedict",
        languages=("zh",),
        kind=DICTIONARY,
        title="CC-CEDICT (pinyin)",
        index_title="CC-CEDICT",
        description="The open Chinese-English dictionary, updated every day; its definitions write readings in pinyin.",
        size_mb=7.4,
        source_url=_CEDICT,
        download=Download(url=_CEDICT_FILE + "CC-CEDICT.zip"),
        reading_system="pinyin",
    ),
    RecommendedSource(
        id="cc-cedict-zhuyin",
        languages=("zh",),
        kind=DICTIONARY,
        title="CC-CEDICT (zhuyin)",
        index_title="CC-CEDICT Zhuyin",
        description="The same dictionary, its definitions writing readings in zhuyin.",
        size_mb=7.5,
        source_url=_CEDICT,
        download=Download(url=_CEDICT_FILE + "CC-CEDICT.Zhuyin.zip"),
        reading_system="zhuyin",
    ),
    RecommendedSource(
        id="cc-cedict-hanzi",
        languages=("zh",),
        kind=DICTIONARY,
        title="CC-CEDICT Hanzi",
        description="Single characters: their readings and meanings.",
        size_mb=4.2,
        source_url=_CEDICT,
        download=Download(url=_CEDICT_FILE + "CC-CEDICT.Hanzi.zip"),
    ),
    _unihan("zh"),
    RecommendedSource(
        id="strokes-taiwan",
        languages=tuple(stroke_orders.languages_drawn_with(stroke_orders.TAIWAN)),
        kind=DICTIONARY,
        title="Stroke order (Taiwan)",
        description="The stroke order of Taiwan's Ministry of Education (國字標準字體筆順學習網) for its 6,063 "
        "characters: their sheets draw them stroke by stroke.",
        size_mb=33.0,
        license=CC_BY_NC_ND_3_TW,
        source_url="https://github.com/taiwancards/taiwan-strokes",
        download=Download(github=("taiwancards/taiwan-strokes", r"^graphics\.jsonl$")),
        format=HANZI_WRITER,
        note="Free for non-commercial use only. © 中華民國教育部《國字標準字體筆順學習網》: "
        "https://stroke-order.learningweb.moe.edu.tw/",
        attribution="中華民國教育部《國字標準字體筆順學習網》, CC BY-NC-ND 3.0 TW: "
        "https://stroke-order.learningweb.moe.edu.tw/",
        stroke_standard=stroke_orders.TAIWAN,
        credit="中華民國教育部《國字標準字體筆順學習網》",
    ),
    _arphic_strokes(
        source_id="strokes-china",
        title="Stroke order (China)",
        description="Make Me a Hanzi's stroke order (Hanzi Writer's), as written in China, for 9,500 "
        "characters: their sheets draw them stroke by stroke.",
        size_mb=30.8,
        source_url="https://github.com/skishore/makemeahanzi",
        download=Download(url="https://raw.githubusercontent.com/skishore/makemeahanzi/master/graphics.txt"),
        format=HANZI_WRITER,
        attribution="Make Me a Hanzi (graphics.txt), derived from Arphic Technology's fonts, Arphic Public License: "
        "https://github.com/skishore/makemeahanzi",
        standard=stroke_orders.CHINA,
        credit="Make Me a Hanzi",
    ),
    _wiktionary("zh", 20.5),
    RecommendedSource(
        id="tbcl-levels",
        languages=("zh",),
        kind=FREQUENCY,
        title="TBCL word list 2026",
        description="Taiwan's official word list for learners (also the TOCFL's since 2027), level 1 to 7: "
        "the words of level 1 come first.",
        size_mb=0.8,
        license=CC_BY_4,
        source_url="https://coct.naer.edu.tw/page.jsp?ID=4",
        download=Download(
            url="https://coct.naer.edu.tw/file/files/"
            "TBCL%E8%8F%AF%E8%AA%9E%E6%96%87%E8%A9%9E%E8%A1%A82026%E4%BF%AE%E8%A8%82%E7%89%88"
            "(%E5%90%AB%E4%B8%BB%E8%A9%9E%E8%A1%A8%E8%88%87%E9%99%84%E9%8C%84)_1130.xlsx?download=true"
        ),
        format=TBCL_LEVELS,
        attribution="國家教育研究院 (NAER), TBCL華語文詞表2026修訂版, CC BY 4.0: https://coct.naer.edu.tw/",
    ),
    RecommendedSource(
        id="tbcl-frequency",
        languages=("zh",),
        kind=FREQUENCY,
        title="NAER general word frequency (通用詞頻表)",
        description="163,000 words ranked by their frequency in Taiwan's written, spoken and news corpora.",
        size_mb=16.5,
        license=CC_BY_4,
        source_url="https://coct.naer.edu.tw/page.jsp?ID=4",
        download=Download(
            url="https://coct.naer.edu.tw/file/files/"
            "%E9%80%9A%E7%94%A8%E8%A9%9E%E9%A0%BB%E8%A1%A8%20-%20%E5%AE%9A%E7%A8%BF1141208.xlsx?download=true"
        ),
        format=TBCL_FREQUENCY,
        attribution="國家教育研究院 (NAER), 通用詞頻表, CC BY 4.0: https://coct.naer.edu.tw/",
    ),
    # These sources are for Cantonese.
    RecommendedSource(
        id="cc-canto",
        languages=("yue",),
        kind=DICTIONARY,
        title="CC-Canto",
        description="Pleco's open Cantonese-English dictionary, made to go with CC-CEDICT.",
        size_mb=1.7,
        license=CC_BY_SA_3,
        source_url="https://cccanto.org/",
        download=Download(url=_CEDICT_FILE + "CC-Canto.zip"),
    ),
    RecommendedSource(
        id="cc-cedict-canto",
        languages=("yue",),
        kind=DICTIONARY,
        title="CC-CEDICT with Cantonese readings",
        index_title="CC-CEDICT Canto",
        description="CC-CEDICT's words, read in jyutping.",
        size_mb=6.0,
        license=("CC BY-SA (CC-CEDICT 4.0, CC-Canto 3.0)", CC_BY_SA_4[1]),
        source_url=_CEDICT,
        download=Download(url=_CEDICT_FILE + "CC-CEDICT.Canto.zip"),
    ),
    RecommendedSource(
        id="words-hk",
        languages=("yue",),
        kind=DICTIONARY,
        title="Words.hk 粵典",
        description="The largest open Cantonese dictionary, with definitions in Cantonese and English.",
        size_mb=13.0,
        license=("Non-Commercial Open Data License 1.0", "https://words.hk/base/hoifong/"),
        source_url="https://words.hk/",
        download=Download(
            index_url="https://github.com/MarvNC/wordshk-yomitan/releases/latest/download/term_index.json"
        ),
        note="Free for non-commercial use only. © Words.hk and its contributors: https://words.hk/",
    ),
    _unihan("yue"),
    _completing_strokes(
        "strokes-cantonese",
        "Stroke order (Cantonese)",
        "The Cantonese characters the other stroke orders lack, such as 佢 and 哋, in Hong Kong's order. Completes "
        "Taiwan's or China's.",
        0.5,
        stroke_orders.HONG_KONG,
        "graphicsYue.jsonl",
    ),
    # These sources are for Taigi.
    RecommendedSource(
        id="taigi-en",
        languages=("nan",),
        kind=DICTIONARY,
        title="Taigi English",
        description="The Maryknoll and Embree dictionaries in one, with example sentences. Words are found in "
        "Tâi-lô, POJ, without tone marks, or in hanji when one is known.",
        size_mb=5.9,
        license=CC_BY_NC_SA_3_TW,
        source_url=_TAIGI,
        download=Download(index_url=_TAIGI_INDEX.format("en")),
        note=_TAIGI_NOTE,
    ),
    RecommendedSource(
        id="taigi-zh",
        languages=("nan",),
        kind=DICTIONARY,
        title="Taigi 華語",
        description="The same words with definitions in Mandarin, and iTaigi's words too.",
        size_mb=5.6,
        license=CC_BY_NC_SA_3_TW,
        source_url=_TAIGI,
        download=Download(index_url=_TAIGI_INDEX.format("zh")),
        checked=False,
        note=_TAIGI_NOTE,
    ),
    _completing_strokes(
        "strokes-taigi",
        "Stroke order (Taigi)",
        "The Taigi characters the other stroke orders lack, such as 𪜶 and 𨑨, in Taiwan's order. Completes Taiwan's "
        "or China's.",
        1.9,
        stroke_orders.TAIGI,
        "graphicsNan.jsonl",
    ),
    # These sources are for Japanese.
    RecommendedSource(
        id="jitendex",
        languages=("ja",),
        kind=DICTIONARY,
        title="Jitendex",
        index_title="Jitendex.org",
        description="JMdict's Japanese-English dictionary, rewritten for learners, with example sentences.",
        size_mb=37.1,
        source_url="https://jitendex.org/",
        download=Download(
            url="https://github.com/stephenmk/stephenmk.github.io/releases/latest/download/jitendex-yomitan.zip"
        ),
    ),
    RecommendedSource(
        id="kanjidic",
        languages=("ja",),
        kind=DICTIONARY,
        title="KANJIDIC",
        description="Kanji: their readings, meanings, stroke counts and grades.",
        size_mb=0.7,
        source_url="https://www.edrdg.org/wiki/index.php/KANJIDIC_Project",
        download=Download(
            url="https://github.com/yomidevs/jmdict-yomitan/releases/latest/download/KANJIDIC_english.zip"
        ),
    ),
    _wiktionary("ja", 16.0, checked=False),
    _unihan("ja"),
    _animcjk(
        "strokes-japan",
        "Stroke order (Japan)",
        "animCJK's stroke order, as written in Japan, for 7,300 kanji: their sheets draw them stroke by stroke.",
        23.3,
        stroke_orders.JAPAN,
        "graphicsJa.txt",
    ),
    RecommendedSource(
        id="jlpt-levels",
        languages=("ja",),
        kind=FREQUENCY,
        title="JLPT levels",
        index_title="JLPT",
        description="Jonathan Waller's JLPT lists (N5 to N1), matched to JMdict: the words of N5 come first. "
        "The JLPT publishes no official list.",
        size_mb=0.1,
        source_url="https://github.com/stephenmk/yomitan-jlpt-vocab",
        download=Download(url="https://github.com/stephenmk/yomitan-jlpt-vocab/releases/latest/download/jlpt.zip"),
    ),
    # These sources are for Korean.
    RecommendedSource(
        id="krdict",
        languages=("ko",),
        kind=DICTIONARY,
        title="KRDICT (Korean-English)",
        index_title="KRDICT EN",
        description="The National Institute of Korean Language's dictionary for learners (한국어기초사전), "
        "with example sentences.",
        size_mb=17.5,
        license=CC_BY_SA_2_KR,
        source_url="https://krdict.korean.go.kr/",
        download=Download(github=("Lyroxide/yomitan-ko-dic", r"^KO-EN\.KRDICT\.\d+\.zip$")),
    ),
    _wiktionary("ko", 7.2),
    _unihan("ko"),
    _animcjk(
        "strokes-korea",
        "Stroke order (Korea)",
        "animCJK's stroke order for 530 hanja in their Korean forms. Completes Taiwan's or China's, which have the "
        "others.",
        1.4,
        stroke_orders.KOREA,
        "graphicsKo.txt",
    ),
    _arphic_strokes(
        source_id="strokes-korea-hanjamaster",
        title="Stroke order (Korea, more hanja)",
        description="HanjaMaster's stroke order for 3,900 hanja in their Korean forms. Completes animCJK's, and "
        "Taiwan's or China's still draw the hanja it lacks.",
        size_mb=9.5,
        source_url=_HANJAMASTER_URL,
        download=Download(url=f"{_HANJAMASTER_URL}/archive/{_HANJAMASTER_VERSION}.zip"),
        format=HANJAMASTER,
        attribution="hanjamaster-kaiti-strokes, by RedMoon Lab, derived from Make Me a Hanzi and Arphic Technology's "
        f"fonts, Arphic Public License: {_HANJAMASTER_URL}",
        standard=stroke_orders.KOREA_HANJAMASTER,
        credit="HanjaMaster (RedMoon Lab)",
    ),
    RecommendedSource(
        id="krdict-levels",
        languages=("ko",),
        kind=FREQUENCY,
        title="KRDICT levels",
        description="The level KRDICT gives each word (초급 beginner, 중급 intermediate, 고급 advanced): "
        "the beginner words come first. There is no official TOPIK list.",
        size_mb=4.7,
        license=CC_BY_SA_2_KR,
        source_url="https://krdict.korean.go.kr/",
        download=Download(github=("Lyroxide/yomitan-ko-dic", r"^KO-EN\.KRDICT\.-\.no\.examples\.\d+\.zip$")),
        format=KRDICT_LEVELS,
        attribution="국립국어원, 한국어기초사전, CC BY-SA 2.0 KR: https://krdict.korean.go.kr/",
    ),
    _subtitle_frequencies("ko", 0.7),
    # These sources are for Russian.
    RecommendedSource(
        id="openrussian",
        languages=("ru",),
        kind=DICTIONARY,
        title="OpenRussian",
        index_title="opr-ru-en",
        description="OpenRussian's Russian-English dictionary, with the stress of every form.",
        size_mb=26.9,
        license=("CC BY-SA", "https://en.openrussian.org/dictionary-data"),
        source_url="https://github.com/ImenaOphelia/openrussian-to-yomitan",
        download=Download(github=("ImenaOphelia/openrussian-to-yomitan", r"^opr-ru-en\.zip$")),
    ),
    _wiktionary("ru", 25.1),
    _subtitle_frequencies("ru", 1.0),
    # These sources are for English.
    _wiktionary("en", 106.4, note="English definitions of English words."),
    RecommendedSource(
        id="ngsl",
        languages=("en",),
        kind=FREQUENCY,
        title="New General Service List (NGSL)",
        description="The 2,800 most useful words of English for learners, ranked.",
        size_mb=0.1,
        source_url="https://www.newgeneralservicelist.com/",
        download=Download(url="https://www.newgeneralservicelist.com/s/NGSL_12_stats.csv"),
        format=NGSL,
        attribution="Browne, C., Culligan, B., and Phillips, J., New General Service List, CC BY-SA 4.0: "
        "https://www.newgeneralservicelist.com/",
    ),
    _subtitle_frequencies("en", 0.6),
    # The other languages get Wiktionary and the subtitles' frequencies.
    _wiktionary("fr", 10.7),
    _subtitle_frequencies("fr", 0.6),
    _wiktionary("de", 16.6),
    _subtitle_frequencies("de", 0.6),
    _wiktionary("nl", 8.3),
    _subtitle_frequencies("nl", 0.6),
    _wiktionary("es", 21.4),
    _subtitle_frequencies("es", 0.6),
    _wiktionary("it", 16.6),
    _subtitle_frequencies("it", 0.6),
    _wiktionary("pt", 11.2),
    _subtitle_frequencies("pt", 0.6),
    _wiktionary("pl", 21.2),
    _subtitle_frequencies("pl", 0.6),
    _wiktionary("cs", 7.4),
    _subtitle_frequencies("cs", 0.6),
    _wiktionary("uk", 9.6),
    _subtitle_frequencies("uk", 0.8),
    _wiktionary("vi", 4.2),
    _subtitle_frequencies(
        "vi", 0.5, note="Counts syllables, not words: a rough guide only, Vietnamese words having several."
    ),
)

_BY_ID = {source.id: source for source in SOURCES}


def for_language(language: str) -> list[RecommendedSource]:
    return [source for source in SOURCES if language in source.languages]


def get(source_id: str) -> RecommendedSource | None:
    return _BY_ID.get(source_id)


_REVISION = re.compile(r"\s*\[[^\]]*\]$")


def bare_title(title: str) -> str:
    """A dictionary's title without the revision some add to it ("Jitendex.org [2024-05-01]")."""
    return _REVISION.sub("", title)
