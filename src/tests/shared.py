from pathlib import Path

import pytest

from miningcat.infrastructure.translation.errors import TranslateError

MOCK_DIR = Path(__file__).parent / "mock"
MOCK_EPUB_TW = MOCK_DIR / "book_zh-TW.epub"
MOCK_EPUB_CN = MOCK_DIR / "book_zh-CN.epub"
MOCK_EPUB_JA = MOCK_DIR / "book_ja.epub"
MOCK_TXT_TW = MOCK_DIR / "book_zh-TW.txt"
MOCK_TXT_CN = MOCK_DIR / "book_zh-CN.txt"
MOCK_TXT_JA = MOCK_DIR / "book_ja.txt"
MOCK_EPUB_FR = MOCK_DIR / "book_fr.epub"
MOCK_TXT_FR = MOCK_DIR / "book_fr.txt"
MOCK_EPUB_EN_US = MOCK_DIR / "book_en-US.epub"
MOCK_TXT_EN_US = MOCK_DIR / "book_en-US.txt"
MOCK_EPUB_EN_GB = MOCK_DIR / "book_en-GB.epub"
MOCK_TXT_EN_GB = MOCK_DIR / "book_en-GB.txt"
MOCK_SRT_CN = MOCK_DIR / "srt_zh-CN.srt"
MOCK_SRT_TW = MOCK_DIR / "srt_zh-TW.srt"
MOCK_SRT_JA = MOCK_DIR / "srt_ja.srt"
MOCK_SRT_FR = MOCK_DIR / "srt_fr.srt"
MOCK_SRT_EN_US = MOCK_DIR / "srt_en-US.srt"
MOCK_SRT_EN_GB = MOCK_DIR / "srt_en-GB.srt"
MOCK_EPUB_IT = MOCK_DIR / "book_it.epub"
MOCK_TXT_IT = MOCK_DIR / "book_it.txt"
MOCK_SRT_IT = MOCK_DIR / "srt_it.srt"
MOCK_EPUB_ES = MOCK_DIR / "book_es.epub"
MOCK_TXT_ES = MOCK_DIR / "book_es.txt"
MOCK_SRT_ES = MOCK_DIR / "srt_es.srt"
MOCK_EPUB_PL = MOCK_DIR / "book_pl.epub"
MOCK_TXT_PL = MOCK_DIR / "book_pl.txt"
MOCK_SRT_PL = MOCK_DIR / "srt_pl.srt"
MOCK_EPUB_CS = MOCK_DIR / "book_cs.epub"
MOCK_TXT_CS = MOCK_DIR / "book_cs.txt"
MOCK_SRT_CS = MOCK_DIR / "srt_cs.srt"
MOCK_EPUB_KO = MOCK_DIR / "book_ko.epub"
MOCK_TXT_KO = MOCK_DIR / "book_ko.txt"
MOCK_SRT_KO = MOCK_DIR / "srt_ko.srt"
MOCK_EPUB_DE = MOCK_DIR / "book_de.epub"
MOCK_TXT_DE = MOCK_DIR / "book_de.txt"
MOCK_SRT_DE = MOCK_DIR / "srt_de.srt"
MOCK_EPUB_NL = MOCK_DIR / "book_nl.epub"
MOCK_TXT_NL = MOCK_DIR / "book_nl.txt"
MOCK_SRT_NL = MOCK_DIR / "srt_nl.srt"
MOCK_EPUB_PT = MOCK_DIR / "book_pt.epub"
MOCK_TXT_PT = MOCK_DIR / "book_pt.txt"
MOCK_SRT_PT = MOCK_DIR / "srt_pt.srt"
MOCK_EPUB_VI = MOCK_DIR / "book_vi.epub"
MOCK_TXT_VI = MOCK_DIR / "book_vi.txt"
MOCK_SRT_VI = MOCK_DIR / "srt_vi.srt"
MOCK_EPUB_RU = MOCK_DIR / "book_ru.epub"
MOCK_TXT_RU = MOCK_DIR / "book_ru.txt"
MOCK_SRT_RU = MOCK_DIR / "srt_ru.srt"
MOCK_EPUB_UK = MOCK_DIR / "book_uk.epub"
MOCK_TXT_UK = MOCK_DIR / "book_uk.txt"
MOCK_SRT_UK = MOCK_DIR / "srt_uk.srt"
MOCK_EPUB_YUE_HK = MOCK_DIR / "book_yue-HK.epub"
MOCK_TXT_YUE_HK = MOCK_DIR / "book_yue-HK.txt"
MOCK_SRT_YUE_HK = MOCK_DIR / "srt_yue-HK.srt"

skip_if_no_epub_tw = pytest.mark.skipif(not MOCK_EPUB_TW.exists(), reason="tests/mock/book_zh-TW.epub not available")
skip_if_no_epub_cn = pytest.mark.skipif(not MOCK_EPUB_CN.exists(), reason="tests/mock/book_zh-CN.epub not available")
skip_if_no_epub_ja = pytest.mark.skipif(not MOCK_EPUB_JA.exists(), reason="tests/mock/book_ja.epub not available")
skip_if_no_txt_tw = pytest.mark.skipif(not MOCK_TXT_TW.exists(), reason="tests/mock/book_zh-TW.txt not available")
skip_if_no_txt_cn = pytest.mark.skipif(not MOCK_TXT_CN.exists(), reason="tests/mock/book_zh-CN.txt not available")
skip_if_no_txt_ja = pytest.mark.skipif(not MOCK_TXT_JA.exists(), reason="tests/mock/book_ja.txt not available")
skip_if_no_srt_cn = pytest.mark.skipif(not MOCK_SRT_CN.exists(), reason="tests/mock/srt_zh-CN.srt not available")
skip_if_no_srt_tw = pytest.mark.skipif(not MOCK_SRT_TW.exists(), reason="tests/mock/srt_zh-TW.srt not available")
skip_if_no_srt_ja = pytest.mark.skipif(not MOCK_SRT_JA.exists(), reason="tests/mock/srt_ja.srt not available")
skip_if_no_epub_fr = pytest.mark.skipif(not MOCK_EPUB_FR.exists(), reason="tests/mock/book_fr.epub not available")
skip_if_no_txt_fr = pytest.mark.skipif(not MOCK_TXT_FR.exists(), reason="tests/mock/book_fr.txt not available")
skip_if_no_srt_fr = pytest.mark.skipif(not MOCK_SRT_FR.exists(), reason="tests/mock/srt_fr.srt not available")
skip_if_no_epub_en_us = pytest.mark.skipif(
    not MOCK_EPUB_EN_US.exists(), reason="tests/mock/book_en-US.epub not available"
)
skip_if_no_txt_en_us = pytest.mark.skipif(not MOCK_TXT_EN_US.exists(), reason="tests/mock/book_en-US.txt not available")
skip_if_no_srt_en_us = pytest.mark.skipif(not MOCK_SRT_EN_US.exists(), reason="tests/mock/srt_en-US.srt not available")
skip_if_no_epub_en_gb = pytest.mark.skipif(
    not MOCK_EPUB_EN_GB.exists(), reason="tests/mock/book_en-GB.epub not available"
)
skip_if_no_txt_en_gb = pytest.mark.skipif(not MOCK_TXT_EN_GB.exists(), reason="tests/mock/book_en-GB.txt not available")
skip_if_no_srt_en_gb = pytest.mark.skipif(not MOCK_SRT_EN_GB.exists(), reason="tests/mock/srt_en-GB.srt not available")
skip_if_no_epub_it = pytest.mark.skipif(not MOCK_EPUB_IT.exists(), reason="tests/mock/book_it.epub not available")
skip_if_no_txt_it = pytest.mark.skipif(not MOCK_TXT_IT.exists(), reason="tests/mock/book_it.txt not available")
skip_if_no_srt_it = pytest.mark.skipif(not MOCK_SRT_IT.exists(), reason="tests/mock/srt_it.srt not available")
skip_if_no_epub_es = pytest.mark.skipif(not MOCK_EPUB_ES.exists(), reason="tests/mock/book_es.epub not available")
skip_if_no_txt_es = pytest.mark.skipif(not MOCK_TXT_ES.exists(), reason="tests/mock/book_es.txt not available")
skip_if_no_srt_es = pytest.mark.skipif(not MOCK_SRT_ES.exists(), reason="tests/mock/srt_es.srt not available")
skip_if_no_epub_pl = pytest.mark.skipif(not MOCK_EPUB_PL.exists(), reason="tests/mock/book_pl.epub not available")
skip_if_no_txt_pl = pytest.mark.skipif(not MOCK_TXT_PL.exists(), reason="tests/mock/book_pl.txt not available")
skip_if_no_srt_pl = pytest.mark.skipif(not MOCK_SRT_PL.exists(), reason="tests/mock/srt_pl.srt not available")
skip_if_no_epub_cs = pytest.mark.skipif(not MOCK_EPUB_CS.exists(), reason="tests/mock/book_cs.epub not available")
skip_if_no_txt_cs = pytest.mark.skipif(not MOCK_TXT_CS.exists(), reason="tests/mock/book_cs.txt not available")
skip_if_no_srt_cs = pytest.mark.skipif(not MOCK_SRT_CS.exists(), reason="tests/mock/srt_cs.srt not available")
skip_if_no_epub_ko = pytest.mark.skipif(not MOCK_EPUB_KO.exists(), reason="tests/mock/book_ko.epub not available")
skip_if_no_txt_ko = pytest.mark.skipif(not MOCK_TXT_KO.exists(), reason="tests/mock/book_ko.txt not available")
skip_if_no_srt_ko = pytest.mark.skipif(not MOCK_SRT_KO.exists(), reason="tests/mock/srt_ko.srt not available")
skip_if_no_epub_de = pytest.mark.skipif(not MOCK_EPUB_DE.exists(), reason="tests/mock/book_de.epub not available")
skip_if_no_txt_de = pytest.mark.skipif(not MOCK_TXT_DE.exists(), reason="tests/mock/book_de.txt not available")
skip_if_no_srt_de = pytest.mark.skipif(not MOCK_SRT_DE.exists(), reason="tests/mock/srt_de.srt not available")
skip_if_no_epub_nl = pytest.mark.skipif(not MOCK_EPUB_NL.exists(), reason="tests/mock/book_nl.epub not available")
skip_if_no_txt_nl = pytest.mark.skipif(not MOCK_TXT_NL.exists(), reason="tests/mock/book_nl.txt not available")
skip_if_no_srt_nl = pytest.mark.skipif(not MOCK_SRT_NL.exists(), reason="tests/mock/srt_nl.srt not available")
skip_if_no_epub_pt = pytest.mark.skipif(not MOCK_EPUB_PT.exists(), reason="tests/mock/book_pt.epub not available")
skip_if_no_txt_pt = pytest.mark.skipif(not MOCK_TXT_PT.exists(), reason="tests/mock/book_pt.txt not available")
skip_if_no_srt_pt = pytest.mark.skipif(not MOCK_SRT_PT.exists(), reason="tests/mock/srt_pt.srt not available")
skip_if_no_epub_vi = pytest.mark.skipif(not MOCK_EPUB_VI.exists(), reason="tests/mock/book_vi.epub not available")
skip_if_no_txt_vi = pytest.mark.skipif(not MOCK_TXT_VI.exists(), reason="tests/mock/book_vi.txt not available")
skip_if_no_srt_vi = pytest.mark.skipif(not MOCK_SRT_VI.exists(), reason="tests/mock/srt_vi.srt not available")
skip_if_no_epub_ru = pytest.mark.skipif(not MOCK_EPUB_RU.exists(), reason="tests/mock/book_ru.epub not available")
skip_if_no_txt_ru = pytest.mark.skipif(not MOCK_TXT_RU.exists(), reason="tests/mock/book_ru.txt not available")
skip_if_no_srt_ru = pytest.mark.skipif(not MOCK_SRT_RU.exists(), reason="tests/mock/srt_ru.srt not available")
skip_if_no_epub_uk = pytest.mark.skipif(not MOCK_EPUB_UK.exists(), reason="tests/mock/book_uk.epub not available")
skip_if_no_txt_uk = pytest.mark.skipif(not MOCK_TXT_UK.exists(), reason="tests/mock/book_uk.txt not available")
skip_if_no_srt_uk = pytest.mark.skipif(not MOCK_SRT_UK.exists(), reason="tests/mock/srt_uk.srt not available")
skip_if_no_epub_yue_hk = pytest.mark.skipif(
    not MOCK_EPUB_YUE_HK.exists(), reason="tests/mock/book_yue-HK.epub not available"
)
skip_if_no_txt_yue_hk = pytest.mark.skipif(
    not MOCK_TXT_YUE_HK.exists(), reason="tests/mock/book_yue-HK.txt not available"
)
skip_if_no_srt_yue_hk = pytest.mark.skipif(
    not MOCK_SRT_YUE_HK.exists(), reason="tests/mock/srt_yue-HK.srt not available"
)


def redirect_path(monkeypatch, name: str, path) -> None:
    """Points one folder of ProjectPaths (paths.srt, paths.temp...) to a folder of the test."""
    from miningcat.config.paths import ProjectPaths

    monkeypatch.setattr(ProjectPaths, name, property(lambda self: path))


class FakeEngine:
    """A translation engine (NLLB-200 or Qwen3), its packages there, translating each line to "[source>target] line"."""

    def __init__(self, engine: type, installed: set):
        self.MODELS, self.LANGUAGES = engine.MODELS, engine.LANGUAGES
        self.installed_names = set(installed)
        self.packages = True
        self.batches = []
        self.loaded = False

    def available(self) -> bool:
        return self.packages

    def installed(self, name) -> bool:
        return name in self.installed_names

    def install(self, name, progress=None) -> None:
        if progress:
            progress(1, 1)
        self.installed_names.add(name)

    def uninstall(self, name) -> None:
        if name not in self.installed_names:
            raise TranslateError("This model isn't installed.")
        self.installed_names.remove(name)

    def unload(self) -> None:
        self.loaded = False

    def translate_lines(self, name, lines, source, target, progress=None) -> list:
        self.loaded = True
        self.batches.append(len(lines))
        if progress:
            progress(len(lines), len(lines))
        return [f"[{source}>{target}]  {line} " for line in lines]


def FakeNllb(installed: set) -> FakeEngine:
    from miningcat.infrastructure.translation.nllb import Nllb

    return FakeEngine(Nllb, installed)


def FakeQwen(installed: set) -> FakeEngine:
    from miningcat.infrastructure.translation.qwen3 import Qwen3

    return FakeEngine(Qwen3, installed)
