"""The dictionaries and frequency lists MiningCat offers to install in one click (the guided setup of a language).

Only openly licensed data, downloaded from where its makers publish it: MiningCat never hosts a copy. Each entry says
where the file comes from, its license and its approximate size, shown before anything is downloaded. Definitions are
in English (Wiktionary, KRDICT and JMdict also exist in other languages, imported by hand)."""

from dataclasses import dataclass

from miningcat.domain.languages import LANGUAGES

DICTIONARY = "dictionary"
FREQUENCY = "frequency"

# How a downloaded file becomes something MiningCat imports (infrastructure/dictionaries/word_lists.py):
YOMITAN = "yomitan"  # a Yomitan zip, imported as it is
WORD_COUNTS = "word_counts"  # "word count" lines, most frequent first (FrequencyWords)
NGSL = "ngsl"  # NGSL's CSV: lemma, rank...
TBCL_LEVELS = "tbcl_levels"  # TBCL's word list (.xlsx): words by level
TBCL_FREQUENCY = "tbcl_frequency"  # NAER's general word frequency list (.xlsx)
JLPT_LEVELS = "jlpt_levels"  # a Yomitan zip of JLPT levels (N5...N1), made a list ranked by level
KRDICT_LEVELS = "krdict_levels"  # KRDICT's own levels (beginner, intermediate, advanced), from its Yomitan zip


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
    kind: str  # DICTIONARY or FREQUENCY
    title: str  # the name shown, and the title of the lists MiningCat builds
    description: str
    size_mb: float  # the download, roughly
    license: str
    license_url: str
    source_url: str  # the page of the data and of its makers
    download: Download
    format: str = YOMITAN
    checked: bool = True  # ticked in the guided setup
    # Two versions of one dictionary (CC-CEDICT in pinyin or zhuyin): the guided setup ticks only the one that fits.
    group: str = ""
    note: str = ""  # a warning shown under it (a non-commercial license...)
    attribution: str = ""  # written in the lists MiningCat builds (index.json), as their license asks

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "description": self.description,
            "size_mb": self.size_mb,
            "license": self.license,
            "license_url": self.license_url,
            "source_url": self.source_url,
            "checked": self.checked,
            "group": self.group,
            "note": self.note,
        }


CC_BY_SA_4 = ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/")
CC_BY_SA_3 = ("CC BY-SA 3.0", "https://creativecommons.org/licenses/by-sa/3.0/")
CC_BY_4 = ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/")

_WIKTIONARY_URL = "https://github.com/yomidevs/wiktionary-to-yomitan"
_WIKTIONARY_INDEX = "https://huggingface.co/datasets/daxida/wty-release/resolve/main/latest/index/wty-{0}-en-index.json"
_FREQUENCY_WORDS_URL = "https://github.com/hermitdave/FrequencyWords"
_FREQUENCY_WORDS_FILE = (
    "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/{0}/{0}_50k.txt"
)
_CEDICT = "https://github.com/MarvNC/cc-cedict-yomitan"
_CEDICT_FILE = "https://github.com/MarvNC/cc-cedict-yomitan/releases/latest/download/"


def _wiktionary(language: str, size_mb: float, checked: bool = True, note: str = "") -> RecommendedSource:
    return RecommendedSource(
        id=f"wiktionary-{language}",
        languages=(language,),
        kind=DICTIONARY,
        title="Wiktionary",
        description="English Wiktionary's entries, with their forms and inflections (wiktionary-to-yomitan).",
        size_mb=size_mb,
        license=CC_BY_SA_4[0],
        license_url=CC_BY_SA_4[1],
        source_url=_WIKTIONARY_URL,
        download=Download(index_url=_WIKTIONARY_INDEX.format(language)),
        checked=checked,
        note=note,
    )


def _subtitle_frequencies(language: str, file_code: str, size_mb: float, note: str = "") -> RecommendedSource:
    return RecommendedSource(
        id=f"frequency-words-{language}",
        languages=(language,),
        kind=FREQUENCY,
        title=f"{LANGUAGES[language]} subtitle frequencies",
        description="The 50,000 most frequent words of the OpenSubtitles 2018 subtitles.",
        size_mb=size_mb,
        license=CC_BY_SA_4[0],
        license_url=CC_BY_SA_4[1],
        source_url=_FREQUENCY_WORDS_URL,
        download=Download(url=_FREQUENCY_WORDS_FILE.format(file_code)),
        format=WORD_COUNTS,
        note=note,
        attribution="Hermit Dave, FrequencyWords (OpenSubtitles 2018), CC BY-SA 4.0: " + _FREQUENCY_WORDS_URL,
    )


SOURCES: tuple[RecommendedSource, ...] = (
    # Mandarin
    RecommendedSource(
        id="cc-cedict",
        languages=("zh",),
        kind=DICTIONARY,
        title="CC-CEDICT (pinyin)",
        description="The open Chinese-English dictionary, updated every day; its definitions write readings in pinyin.",
        size_mb=7.4,
        license=CC_BY_SA_4[0],
        license_url=CC_BY_SA_4[1],
        source_url=_CEDICT,
        download=Download(url=_CEDICT_FILE + "CC-CEDICT.zip"),
        group="cc-cedict",
    ),
    RecommendedSource(
        id="cc-cedict-zhuyin",
        languages=("zh",),
        kind=DICTIONARY,
        title="CC-CEDICT (zhuyin)",
        description="The same dictionary, its definitions writing readings in zhuyin.",
        size_mb=7.5,
        license=CC_BY_SA_4[0],
        license_url=CC_BY_SA_4[1],
        source_url=_CEDICT,
        download=Download(url=_CEDICT_FILE + "CC-CEDICT.Zhuyin.zip"),
        group="cc-cedict",
    ),
    RecommendedSource(
        id="cc-cedict-hanzi",
        languages=("zh",),
        kind=DICTIONARY,
        title="CC-CEDICT Hanzi",
        description="Single characters: their readings and meanings.",
        size_mb=4.2,
        license=CC_BY_SA_4[0],
        license_url=CC_BY_SA_4[1],
        source_url=_CEDICT,
        download=Download(url=_CEDICT_FILE + "CC-CEDICT.Hanzi.zip"),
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
        license=CC_BY_4[0],
        license_url=CC_BY_4[1],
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
        license=CC_BY_4[0],
        license_url=CC_BY_4[1],
        source_url="https://coct.naer.edu.tw/page.jsp?ID=4",
        download=Download(
            url="https://coct.naer.edu.tw/file/files/"
            "%E9%80%9A%E7%94%A8%E8%A9%9E%E9%A0%BB%E8%A1%A8%20-%20%E5%AE%9A%E7%A8%BF1141208.xlsx?download=true"
        ),
        format=TBCL_FREQUENCY,
        attribution="國家教育研究院 (NAER), 通用詞頻表, CC BY 4.0: https://coct.naer.edu.tw/",
    ),
    # Cantonese
    RecommendedSource(
        id="cc-canto",
        languages=("yue",),
        kind=DICTIONARY,
        title="CC-Canto",
        description="Pleco's open Cantonese-English dictionary, made to go with CC-CEDICT.",
        size_mb=1.7,
        license=CC_BY_SA_3[0],
        license_url=CC_BY_SA_3[1],
        source_url="https://cccanto.org/",
        download=Download(url=_CEDICT_FILE + "CC-Canto.zip"),
    ),
    RecommendedSource(
        id="cc-cedict-canto",
        languages=("yue",),
        kind=DICTIONARY,
        title="CC-CEDICT with Cantonese readings",
        description="CC-CEDICT's words, read in jyutping.",
        size_mb=6.0,
        license="CC BY-SA (CC-CEDICT 4.0, CC-Canto 3.0)",
        license_url=CC_BY_SA_4[1],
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
        license="Non-Commercial Open Data License 1.0",
        license_url="https://words.hk/base/hoifong/",
        source_url="https://words.hk/",
        download=Download(
            index_url="https://github.com/MarvNC/wordshk-yomitan/releases/latest/download/term_index.json"
        ),
        note="Free for non-commercial use only. © Words.hk and its contributors: https://words.hk/",
    ),
    # Japanese
    RecommendedSource(
        id="jitendex",
        languages=("ja",),
        kind=DICTIONARY,
        title="Jitendex",
        description="JMdict's Japanese-English dictionary, rewritten for learners, with example sentences.",
        size_mb=37.1,
        license=CC_BY_SA_4[0],
        license_url=CC_BY_SA_4[1],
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
        license=CC_BY_SA_4[0],
        license_url=CC_BY_SA_4[1],
        source_url="https://www.edrdg.org/wiki/index.php/KANJIDIC_Project",
        download=Download(
            url="https://github.com/yomidevs/jmdict-yomitan/releases/latest/download/KANJIDIC_english.zip"
        ),
    ),
    _wiktionary("ja", 16.0, checked=False),
    RecommendedSource(
        id="jlpt-levels",
        languages=("ja",),
        kind=FREQUENCY,
        title="JLPT levels",
        description="Jonathan Waller's JLPT lists (N5 to N1), matched to JMdict: the words of N5 come first. "
        "The JLPT publishes no official list.",
        size_mb=0.1,
        license=CC_BY_SA_4[0],
        license_url=CC_BY_SA_4[1],
        source_url="https://github.com/stephenmk/yomitan-jlpt-vocab",
        download=Download(url="https://github.com/stephenmk/yomitan-jlpt-vocab/releases/latest/download/jlpt.zip"),
        format=JLPT_LEVELS,
        attribution="Stephen Kraus, yomitan-jlpt-vocab, CC BY-SA 4.0, from Jonathan Waller's JLPT lists (CC BY): "
        "https://github.com/stephenmk/yomitan-jlpt-vocab",
    ),
    # Korean
    RecommendedSource(
        id="krdict",
        languages=("ko",),
        kind=DICTIONARY,
        title="KRDICT (Korean-English)",
        description="The National Institute of Korean Language's dictionary for learners (한국어기초사전), "
        "with example sentences.",
        size_mb=17.5,
        license="CC BY-SA 2.0 KR",
        license_url="https://creativecommons.org/licenses/by-sa/2.0/kr/",
        source_url="https://krdict.korean.go.kr/",
        download=Download(github=("Lyroxide/yomitan-ko-dic", r"^KO-EN\.KRDICT\.\d+\.zip$")),
    ),
    _wiktionary("ko", 7.2),
    RecommendedSource(
        id="krdict-levels",
        languages=("ko",),
        kind=FREQUENCY,
        title="KRDICT levels",
        description="The level KRDICT gives each word (초급 beginner, 중급 intermediate, 고급 advanced): "
        "the beginner words come first. There is no official TOPIK list.",
        size_mb=4.7,
        license="CC BY-SA 2.0 KR",
        license_url="https://creativecommons.org/licenses/by-sa/2.0/kr/",
        source_url="https://krdict.korean.go.kr/",
        download=Download(github=("Lyroxide/yomitan-ko-dic", r"^KO-EN\.KRDICT\.-\.no\.examples\.\d+\.zip$")),
        format=KRDICT_LEVELS,
        attribution="국립국어원, 한국어기초사전, CC BY-SA 2.0 KR: https://krdict.korean.go.kr/",
    ),
    _subtitle_frequencies("ko", "ko", 0.7),
    # Russian
    RecommendedSource(
        id="openrussian",
        languages=("ru",),
        kind=DICTIONARY,
        title="OpenRussian",
        description="OpenRussian's Russian-English dictionary, with the stress of every form.",
        size_mb=26.9,
        license="CC BY-SA",
        license_url="https://en.openrussian.org/dictionary-data",
        source_url="https://github.com/ImenaOphelia/openrussian-to-yomitan",
        download=Download(github=("ImenaOphelia/openrussian-to-yomitan", r"^opr-ru-en\.zip$")),
    ),
    _wiktionary("ru", 25.1),
    _subtitle_frequencies("ru", "ru", 1.0),
    # English
    _wiktionary("en", 106.4, note="English definitions of English words."),
    RecommendedSource(
        id="ngsl",
        languages=("en",),
        kind=FREQUENCY,
        title="New General Service List (NGSL)",
        description="The 2,800 most useful words of English for learners, ranked.",
        size_mb=0.1,
        license=CC_BY_SA_4[0],
        license_url=CC_BY_SA_4[1],
        source_url="https://www.newgeneralservicelist.com/",
        download=Download(url="https://www.newgeneralservicelist.com/s/NGSL_12_stats.csv"),
        format=NGSL,
        attribution="Browne, C., Culligan, B., and Phillips, J., New General Service List, CC BY-SA 4.0: "
        "https://www.newgeneralservicelist.com/",
    ),
    _subtitle_frequencies("en", "en", 0.6),
    # The other languages: Wiktionary and the subtitles' frequencies
    _wiktionary("fr", 10.7),
    _subtitle_frequencies("fr", "fr", 0.6),
    _wiktionary("de", 16.6),
    _subtitle_frequencies("de", "de", 0.6),
    _wiktionary("es", 21.4),
    _subtitle_frequencies("es", "es", 0.6),
    _wiktionary("it", 16.6),
    _subtitle_frequencies("it", "it", 0.6),
    _wiktionary("pt", 11.2),
    _subtitle_frequencies("pt", "pt", 0.6),
    _wiktionary("pl", 21.2),
    _subtitle_frequencies("pl", "pl", 0.6),
    _wiktionary("vi", 4.2),
    _subtitle_frequencies(
        "vi", "vi", 0.5, note="Counts syllables, not words: a rough guide only, Vietnamese words having several."
    ),
)

_BY_ID = {source.id: source for source in SOURCES}


def for_language(language: str) -> list[RecommendedSource]:
    return [source for source in SOURCES if language in source.languages]


def get(source_id: str) -> RecommendedSource | None:
    return _BY_ID.get(source_id)
