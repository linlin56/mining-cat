import shutil

import pytest
from shared import (
    MOCK_EPUB_CN,
    MOCK_EPUB_CS,
    MOCK_EPUB_DE,
    MOCK_EPUB_EN_GB,
    MOCK_EPUB_EN_US,
    MOCK_EPUB_ES,
    MOCK_EPUB_FR,
    MOCK_EPUB_IT,
    MOCK_EPUB_JA,
    MOCK_EPUB_KO,
    MOCK_EPUB_NL,
    MOCK_EPUB_PL,
    MOCK_EPUB_PT,
    MOCK_EPUB_RU,
    MOCK_EPUB_TW,
    MOCK_EPUB_UK,
    MOCK_EPUB_VI,
    MOCK_EPUB_YUE_HK,
    MOCK_SRT_CS,
    MOCK_SRT_DE,
    MOCK_SRT_EN_GB,
    MOCK_SRT_EN_US,
    MOCK_SRT_ES,
    MOCK_SRT_FR,
    MOCK_SRT_IT,
    MOCK_SRT_JA,
    MOCK_SRT_KO,
    MOCK_SRT_NL,
    MOCK_SRT_PL,
    MOCK_SRT_PT,
    MOCK_SRT_RU,
    MOCK_SRT_UK,
    MOCK_SRT_VI,
    MOCK_SRT_YUE_HK,
    MOCK_TXT_CN,
    MOCK_TXT_CS,
    MOCK_TXT_DE,
    MOCK_TXT_EN_GB,
    MOCK_TXT_EN_US,
    MOCK_TXT_ES,
    MOCK_TXT_FR,
    MOCK_TXT_IT,
    MOCK_TXT_JA,
    MOCK_TXT_KO,
    MOCK_TXT_NL,
    MOCK_TXT_PL,
    MOCK_TXT_PT,
    MOCK_TXT_RU,
    MOCK_TXT_TW,
    MOCK_TXT_UK,
    MOCK_TXT_VI,
    MOCK_TXT_YUE_HK,
    skip_if_no_epub_cn,
    skip_if_no_epub_cs,
    skip_if_no_epub_de,
    skip_if_no_epub_en_gb,
    skip_if_no_epub_en_us,
    skip_if_no_epub_es,
    skip_if_no_epub_fr,
    skip_if_no_epub_it,
    skip_if_no_epub_ja,
    skip_if_no_epub_ko,
    skip_if_no_epub_nl,
    skip_if_no_epub_pl,
    skip_if_no_epub_pt,
    skip_if_no_epub_ru,
    skip_if_no_epub_tw,
    skip_if_no_epub_uk,
    skip_if_no_epub_vi,
    skip_if_no_epub_yue_hk,
    skip_if_no_srt_cs,
    skip_if_no_srt_de,
    skip_if_no_srt_en_gb,
    skip_if_no_srt_en_us,
    skip_if_no_srt_es,
    skip_if_no_srt_fr,
    skip_if_no_srt_it,
    skip_if_no_srt_ja,
    skip_if_no_srt_ko,
    skip_if_no_srt_nl,
    skip_if_no_srt_pl,
    skip_if_no_srt_pt,
    skip_if_no_srt_ru,
    skip_if_no_srt_uk,
    skip_if_no_srt_vi,
    skip_if_no_srt_yue_hk,
    skip_if_no_txt_cn,
    skip_if_no_txt_cs,
    skip_if_no_txt_de,
    skip_if_no_txt_en_gb,
    skip_if_no_txt_en_us,
    skip_if_no_txt_es,
    skip_if_no_txt_fr,
    skip_if_no_txt_it,
    skip_if_no_txt_ja,
    skip_if_no_txt_ko,
    skip_if_no_txt_nl,
    skip_if_no_txt_pl,
    skip_if_no_txt_pt,
    skip_if_no_txt_ru,
    skip_if_no_txt_tw,
    skip_if_no_txt_uk,
    skip_if_no_txt_vi,
    skip_if_no_txt_yue_hk,
)

from miningcat.application.converter.steps import ebook_extraction
from miningcat.config.paths import paths

EXPECTED_LINES_TW = [
    "你好。",
    "我是測試檔案。",
    "我是用來測試軟體是否正常運作的。",
    "「這是一句非常有趣的句子，裡面包含了標點符號。」",
]

EXPECTED_LINES_CN = [
    "你好。",
    "我是测试文件。",
    "我是用来测试软件是否正常运行的。",
    "“这是一句非常有趣的句子，里面包含了标点符号。”",
]

EXPECTED_LINES_JA = [
    "こんにちは。",
    "私はテストファイルです。",
    "ソフトウェアが正常に動作するかをテストするために使われます。",
    "「これはとても興味深い文で、句読点が含まれています。」",
]

EXPECTED_LINES_FR = [
    "Bonjour.",
    "Je suis un fichier de test.",
    "Je suis utilisé pour tester le bon fonctionnement du logiciel.",
    "« C'est une phrase très intéressante, qui contient de la ponctuation. »",
]

EXPECTED_LINES_EN_US = [
    "Hello.",
    "I'm a test file.",
    "I am used to test the proper functioning of the software.",
    '"This is a very interesting sentence that contains punctuation."',
]

EXPECTED_LINES_EN_GB = [
    "Hello.",
    "I'm a test file.",
    "I am used to test the proper functioning of the software.",
    "‘This is a very interesting sentence that contains punctuation.’",
]

EXPECTED_LINES_IT = [
    "Ciao.",
    "Sono un file di test.",
    "Vengo utilizzato per verificare il corretto funzionamento del software.",
    "«Questa è una frase molto interessante, che contiene della punteggiatura.»",
]

EXPECTED_LINES_ES = [
    "Hola.",
    "Soy un archivo de prueba.",
    "Soy utilizado para probar el correcto funcionamiento del software.",
    "«Es una frase muy interesante, que contiene puntuación.»",
    "¿Esto es una pregunta?",
    "¡Esto es una exclamación!",
]

EXPECTED_LINES_PL = [
    "Cześć.",
    "Jestem plikiem testowym.",
    "Służę do testowania poprawnego działania oprogramowania.",
    '„To jest bardzo interesujące zdanie, które zawiera znaki interpunkcyjne."',
]

EXPECTED_LINES_CS = [
    "Dobrý den.",
    "Jsem testovací soubor.",
    "Sloužím k testování správného fungování programu.",
    "„Toto je velmi zajímavá věta, která obsahuje interpunkční znaménka.“",
]

EXPECTED_LINES_KO = [
    "안녕하세요.",
    "저는 테스트 파일입니다.",
    "저는 소프트웨어가 정상적으로 작동하는지 테스트하는 데 사용됩니다.",
    '"이것은 문장 부호가 포함된 매우 흥미로운 문장입니다."',
]

EXPECTED_LINES_DE = [
    "Hallo.",
    "Ich bin eine Testdatei.",
    "Ich werde verwendet, um die ordnungsgemäße Funktion der Software zu testen.",
    '„Das ist ein sehr interessanter Satz, der Satzzeichen enthält."',
]

EXPECTED_LINES_NL = [
    "Hallo.",
    "Ik ben een testbestand.",
    "Ik word gebruikt om de goede werking van de software te testen.",
    "“Dit is een heel interessante zin die leestekens bevat.”",
]

EXPECTED_LINES_PT = [
    "Olá.",
    "Sou um arquivo de teste.",
    "Sou utilizado para testar o bom funcionamento do software.",
    "«Esta é uma frase muito interessante, que contém pontuação.»",
]

EXPECTED_LINES_VI = [
    "Xin chào.",
    "Tôi là một tệp thử nghiệm.",
    "Tôi được dùng để kiểm tra hoạt động đúng đắn của phần mềm.",
    '"Đây là một câu rất thú vị có chứa dấu câu."',
]

EXPECTED_LINES_RU = [
    "Здравствуйте.",
    "Я тестовый файл.",
    "Меня используют, чтобы проверить правильную работу программы.",
    "«Это очень интересное предложение, в котором есть знаки препинания.»",
]

EXPECTED_LINES_UK = [
    "Добрий день.",
    "Я тестовий файл.",
    "Мене використовують, щоб перевірити правильну роботу програми.",
    "«Це дуже цікаве речення, у якому є розділові знаки.»",
]

EXPECTED_LINES_YUE_HK = [
    "你好。",
    "我係測試檔案。",
    "我係用嚟測試軟件係咪正常運作嘅。",
    "「呢句係一個好有趣嘅句子，入面有標點符號。」",
]

EPUB_PARAMS = [
    pytest.param(MOCK_EPUB_TW, marks=skip_if_no_epub_tw, id="zh-TW"),
    pytest.param(MOCK_EPUB_CN, marks=skip_if_no_epub_cn, id="zh-CN"),
    pytest.param(MOCK_EPUB_JA, marks=skip_if_no_epub_ja, id="ja"),
    pytest.param(MOCK_EPUB_FR, marks=skip_if_no_epub_fr, id="fr"),
    pytest.param(MOCK_EPUB_EN_US, marks=skip_if_no_epub_en_us, id="en-US"),
    pytest.param(MOCK_EPUB_EN_GB, marks=skip_if_no_epub_en_gb, id="en-GB"),
    pytest.param(MOCK_EPUB_IT, marks=skip_if_no_epub_it, id="it"),
    pytest.param(MOCK_EPUB_ES, marks=skip_if_no_epub_es, id="es"),
    pytest.param(MOCK_EPUB_PL, marks=skip_if_no_epub_pl, id="pl"),
    pytest.param(MOCK_EPUB_CS, marks=skip_if_no_epub_cs, id="cs"),
    pytest.param(MOCK_EPUB_KO, marks=skip_if_no_epub_ko, id="ko"),
    pytest.param(MOCK_EPUB_DE, marks=skip_if_no_epub_de, id="de"),
    pytest.param(MOCK_EPUB_NL, marks=skip_if_no_epub_nl, id="nl"),
    pytest.param(MOCK_EPUB_PT, marks=skip_if_no_epub_pt, id="pt"),
    pytest.param(MOCK_EPUB_VI, marks=skip_if_no_epub_vi, id="vi"),
    pytest.param(MOCK_EPUB_RU, marks=skip_if_no_epub_ru, id="ru"),
    pytest.param(MOCK_EPUB_UK, marks=skip_if_no_epub_uk, id="uk"),
    pytest.param(MOCK_EPUB_YUE_HK, marks=skip_if_no_epub_yue_hk, id="yue-HK"),
]


@pytest.fixture
def epub_dir(request):
    epub_src = request.param
    paths.ebook.mkdir(parents=True, exist_ok=True)
    shutil.copy(epub_src, paths.ebook / epub_src.name)
    return paths.ebook


@pytest.mark.parametrize("epub_dir", EPUB_PARAMS, indirect=True)
def test_run_list_only(epub_dir):
    ebook_extraction.run(list_only=True)
    assert not paths.chapters_text.exists()


@pytest.mark.parametrize("epub_dir", EPUB_PARAMS, indirect=True)
def test_run_saves_chapters(epub_dir):
    ebook_extraction.run()
    assert paths.chapters_text.exists()
    assert len(list(paths.chapters_text.glob("chapter_*.txt"))) > 0


@pytest.mark.parametrize(
    "epub_dir,expected",
    [
        pytest.param(MOCK_EPUB_TW, EXPECTED_LINES_TW, marks=skip_if_no_epub_tw, id="zh-TW"),
        pytest.param(MOCK_EPUB_CN, EXPECTED_LINES_CN, marks=skip_if_no_epub_cn, id="zh-CN"),
        pytest.param(MOCK_EPUB_JA, EXPECTED_LINES_JA, marks=skip_if_no_epub_ja, id="ja"),
        pytest.param(MOCK_EPUB_FR, EXPECTED_LINES_FR, marks=skip_if_no_epub_fr, id="fr"),
        pytest.param(MOCK_EPUB_EN_US, EXPECTED_LINES_EN_US, marks=skip_if_no_epub_en_us, id="en-US"),
        pytest.param(MOCK_EPUB_EN_GB, EXPECTED_LINES_EN_GB, marks=skip_if_no_epub_en_gb, id="en-GB"),
        pytest.param(MOCK_EPUB_IT, EXPECTED_LINES_IT, marks=skip_if_no_epub_it, id="it"),
        pytest.param(MOCK_EPUB_ES, EXPECTED_LINES_ES, marks=skip_if_no_epub_es, id="es"),
        pytest.param(MOCK_EPUB_PL, EXPECTED_LINES_PL, marks=skip_if_no_epub_pl, id="pl"),
        pytest.param(MOCK_EPUB_CS, EXPECTED_LINES_CS, marks=skip_if_no_epub_cs, id="cs"),
        pytest.param(MOCK_EPUB_KO, EXPECTED_LINES_KO, marks=skip_if_no_epub_ko, id="ko"),
        pytest.param(MOCK_EPUB_DE, EXPECTED_LINES_DE, marks=skip_if_no_epub_de, id="de"),
        pytest.param(MOCK_EPUB_NL, EXPECTED_LINES_NL, marks=skip_if_no_epub_nl, id="nl"),
        pytest.param(MOCK_EPUB_PT, EXPECTED_LINES_PT, marks=skip_if_no_epub_pt, id="pt"),
        pytest.param(MOCK_EPUB_VI, EXPECTED_LINES_VI, marks=skip_if_no_epub_vi, id="vi"),
        pytest.param(MOCK_EPUB_RU, EXPECTED_LINES_RU, marks=skip_if_no_epub_ru, id="ru"),
        pytest.param(MOCK_EPUB_UK, EXPECTED_LINES_UK, marks=skip_if_no_epub_uk, id="uk"),
        pytest.param(MOCK_EPUB_YUE_HK, EXPECTED_LINES_YUE_HK, marks=skip_if_no_epub_yue_hk, id="yue-HK"),
    ],
    indirect=["epub_dir"],
)
def test_run_chapter_content(epub_dir, expected):
    ebook_extraction.run()

    all_text = "".join(path.read_text(encoding="utf-8") for path in sorted(paths.chapters_text.glob("chapter_*.txt")))
    for line in expected:
        assert line in all_text, f"Expected line not found in output: {line!r}"


# These tests cover TXT files.

TXT_PARAMS = [
    pytest.param(MOCK_TXT_TW, marks=skip_if_no_txt_tw, id="zh-TW"),
    pytest.param(MOCK_TXT_CN, marks=skip_if_no_txt_cn, id="zh-CN"),
    pytest.param(MOCK_TXT_JA, marks=skip_if_no_txt_ja, id="ja"),
    pytest.param(MOCK_TXT_FR, marks=skip_if_no_txt_fr, id="fr"),
    pytest.param(MOCK_TXT_EN_US, marks=skip_if_no_txt_en_us, id="en-US"),
    pytest.param(MOCK_TXT_EN_GB, marks=skip_if_no_txt_en_gb, id="en-GB"),
    pytest.param(MOCK_TXT_IT, marks=skip_if_no_txt_it, id="it"),
    pytest.param(MOCK_TXT_ES, marks=skip_if_no_txt_es, id="es"),
    pytest.param(MOCK_TXT_PL, marks=skip_if_no_txt_pl, id="pl"),
    pytest.param(MOCK_TXT_CS, marks=skip_if_no_txt_cs, id="cs"),
    pytest.param(MOCK_TXT_KO, marks=skip_if_no_txt_ko, id="ko"),
    pytest.param(MOCK_TXT_DE, marks=skip_if_no_txt_de, id="de"),
    pytest.param(MOCK_TXT_NL, marks=skip_if_no_txt_nl, id="nl"),
    pytest.param(MOCK_TXT_PT, marks=skip_if_no_txt_pt, id="pt"),
    pytest.param(MOCK_TXT_VI, marks=skip_if_no_txt_vi, id="vi"),
    pytest.param(MOCK_TXT_RU, marks=skip_if_no_txt_ru, id="ru"),
    pytest.param(MOCK_TXT_UK, marks=skip_if_no_txt_uk, id="uk"),
    pytest.param(MOCK_TXT_YUE_HK, marks=skip_if_no_txt_yue_hk, id="yue-HK"),
]


@pytest.fixture
def txt_dir(request):
    txt_src = request.param
    paths.ebook.mkdir(parents=True, exist_ok=True)
    shutil.copy(txt_src, paths.ebook / txt_src.name)
    return paths.ebook


@pytest.mark.parametrize("txt_dir", TXT_PARAMS, indirect=True)
def test_txt_list_only(txt_dir):
    ebook_extraction.run(list_only=True)
    assert not paths.chapters_text.exists()


@pytest.mark.parametrize("txt_dir", TXT_PARAMS, indirect=True)
def test_txt_saves_single_chapter(txt_dir):
    ebook_extraction.run()
    chapters = sorted(paths.chapters_text.glob("chapter_*.txt"))
    assert len(chapters) == 1


@pytest.mark.parametrize(
    "txt_dir,expected",
    [
        pytest.param(MOCK_TXT_TW, EXPECTED_LINES_TW, marks=skip_if_no_txt_tw, id="zh-TW"),
        pytest.param(MOCK_TXT_CN, EXPECTED_LINES_CN, marks=skip_if_no_txt_cn, id="zh-CN"),
        pytest.param(MOCK_TXT_JA, EXPECTED_LINES_JA, marks=skip_if_no_txt_ja, id="ja"),
        pytest.param(MOCK_TXT_FR, EXPECTED_LINES_FR, marks=skip_if_no_txt_fr, id="fr"),
        pytest.param(MOCK_TXT_EN_US, EXPECTED_LINES_EN_US, marks=skip_if_no_txt_en_us, id="en-US"),
        pytest.param(MOCK_TXT_EN_GB, EXPECTED_LINES_EN_GB, marks=skip_if_no_txt_en_gb, id="en-GB"),
        pytest.param(MOCK_TXT_IT, EXPECTED_LINES_IT, marks=skip_if_no_txt_it, id="it"),
        pytest.param(MOCK_TXT_ES, EXPECTED_LINES_ES, marks=skip_if_no_txt_es, id="es"),
        pytest.param(MOCK_TXT_PL, EXPECTED_LINES_PL, marks=skip_if_no_txt_pl, id="pl"),
        pytest.param(MOCK_TXT_CS, EXPECTED_LINES_CS, marks=skip_if_no_txt_cs, id="cs"),
        pytest.param(MOCK_TXT_KO, EXPECTED_LINES_KO, marks=skip_if_no_txt_ko, id="ko"),
        pytest.param(MOCK_TXT_DE, EXPECTED_LINES_DE, marks=skip_if_no_txt_de, id="de"),
        pytest.param(MOCK_TXT_NL, EXPECTED_LINES_NL, marks=skip_if_no_txt_nl, id="nl"),
        pytest.param(MOCK_TXT_PT, EXPECTED_LINES_PT, marks=skip_if_no_txt_pt, id="pt"),
        pytest.param(MOCK_TXT_VI, EXPECTED_LINES_VI, marks=skip_if_no_txt_vi, id="vi"),
        pytest.param(MOCK_TXT_RU, EXPECTED_LINES_RU, marks=skip_if_no_txt_ru, id="ru"),
        pytest.param(MOCK_TXT_UK, EXPECTED_LINES_UK, marks=skip_if_no_txt_uk, id="uk"),
        pytest.param(MOCK_TXT_YUE_HK, EXPECTED_LINES_YUE_HK, marks=skip_if_no_txt_yue_hk, id="yue-HK"),
    ],
    indirect=["txt_dir"],
)
def test_txt_chapter_content(txt_dir, expected):
    ebook_extraction.run()

    all_text = "".join(path.read_text(encoding="utf-8") for path in sorted(paths.chapters_text.glob("chapter_*.txt")))
    for line in expected:
        assert line in all_text, f"Expected line not found in output: {line!r}"


# These tests cover several TXT files.

multi_txt_skip = pytest.mark.skipif(
    not (MOCK_TXT_TW.exists() and MOCK_TXT_CN.exists()),
    reason="tests/mock/book_zh-TW.txt and book_zh-CN.txt not available",
)


@pytest.fixture
def multi_txt_dir():
    paths.ebook.mkdir(parents=True, exist_ok=True)
    for src in [MOCK_TXT_TW, MOCK_TXT_CN]:
        shutil.copy(src, paths.ebook / src.name)
    return paths.ebook


@multi_txt_skip
def test_multi_txt_list_only(multi_txt_dir):
    ebook_extraction.run(list_only=True)
    assert not (paths.chapters_text).exists()


@multi_txt_skip
def test_multi_txt_saves_one_chapter_per_file(multi_txt_dir):
    ebook_extraction.run()
    chapters = sorted((paths.chapters_text).glob("chapter_*.txt"))
    assert len(chapters) == 2


@multi_txt_skip
def test_multi_txt_chapter_titles(multi_txt_dir):
    import json

    ebook_extraction.run()
    manifest = json.loads((paths.temp / "ebook_chapters.json").read_text())
    titles = {entry["title"] for entry in manifest}
    assert "book_zh-TW" in titles
    assert "book_zh-CN" in titles


@multi_txt_skip
def test_multi_txt_chapter_content(multi_txt_dir):
    ebook_extraction.run()
    all_text = "".join(path.read_text(encoding="utf-8") for path in sorted((paths.chapters_text).glob("chapter_*.txt")))
    for line in EXPECTED_LINES_TW + EXPECTED_LINES_CN:
        assert line in all_text, f"Expected line not found: {line!r}"


@multi_txt_skip
def test_multi_txt_range(multi_txt_dir):
    ebook_extraction.run(range_str="1-1")
    chapters = sorted((paths.chapters_text).glob("chapter_*.txt"))
    assert len(chapters) == 1


@multi_txt_skip
def test_multi_txt_chapters_str(multi_txt_dir):
    ebook_extraction.run(chapters_str="2")
    chapters = sorted((paths.chapters_text).glob("chapter_*.txt"))
    assert len(chapters) == 1


# These tests cover SRT files.


@skip_if_no_srt_ja
def test_srt_ja_segment_count():
    segments = [block for block in MOCK_SRT_JA.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_JA)


@skip_if_no_srt_ja
def test_srt_ja_content():
    text = MOCK_SRT_JA.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_JA:
        assert line in text


@skip_if_no_srt_ja
def test_srt_ja_timecodes():
    timecodes = [line for line in MOCK_SRT_JA.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_JA)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_fr
def test_srt_fr_segment_count():
    segments = [block for block in MOCK_SRT_FR.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_FR)


@skip_if_no_srt_fr
def test_srt_fr_content():
    text = MOCK_SRT_FR.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_FR:
        assert line in text


@skip_if_no_srt_fr
def test_srt_fr_timecodes():
    timecodes = [line for line in MOCK_SRT_FR.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_FR)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_en_us
def test_srt_en_segment_count():
    segments = [block for block in MOCK_SRT_EN_US.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_EN_US)


@skip_if_no_srt_en_us
def test_srt_en_content():
    text = MOCK_SRT_EN_US.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_EN_US:
        assert line in text


@skip_if_no_srt_en_us
def test_srt_en_timecodes():
    timecodes = [line for line in MOCK_SRT_EN_US.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_EN_US)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_en_gb
def test_srt_en_gb_segment_count():
    segments = [block for block in MOCK_SRT_EN_GB.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_EN_GB)


@skip_if_no_srt_en_gb
def test_srt_en_gb_content():
    text = MOCK_SRT_EN_GB.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_EN_GB:
        assert line in text


@skip_if_no_srt_en_gb
def test_srt_en_gb_timecodes():
    timecodes = [line for line in MOCK_SRT_EN_GB.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_EN_GB)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_it
def test_srt_it_segment_count():
    segments = [block for block in MOCK_SRT_IT.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_IT)


@skip_if_no_srt_it
def test_srt_it_content():
    text = MOCK_SRT_IT.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_IT:
        assert line in text


@skip_if_no_srt_it
def test_srt_it_timecodes():
    timecodes = [line for line in MOCK_SRT_IT.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_IT)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_es
def test_srt_es_segment_count():
    segments = [block for block in MOCK_SRT_ES.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_ES)


@skip_if_no_srt_es
def test_srt_es_content():
    text = MOCK_SRT_ES.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_ES:
        assert line in text


@skip_if_no_srt_es
def test_srt_es_timecodes():
    timecodes = [line for line in MOCK_SRT_ES.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_ES)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_pl
def test_srt_pl_segment_count():
    segments = [block for block in MOCK_SRT_PL.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_PL)


@skip_if_no_srt_pl
def test_srt_pl_content():
    text = MOCK_SRT_PL.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_PL:
        assert line in text


@skip_if_no_srt_pl
def test_srt_pl_timecodes():
    timecodes = [line for line in MOCK_SRT_PL.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_PL)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_cs
def test_srt_cs_segment_count():
    segments = [block for block in MOCK_SRT_CS.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_CS)


@skip_if_no_srt_cs
def test_srt_cs_content():
    text = MOCK_SRT_CS.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_CS:
        assert line in text


@skip_if_no_srt_cs
def test_srt_cs_timecodes():
    timecodes = [line for line in MOCK_SRT_CS.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_CS)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_ko
def test_srt_ko_segment_count():
    segments = [block for block in MOCK_SRT_KO.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_KO)


@skip_if_no_srt_ko
def test_srt_ko_content():
    text = MOCK_SRT_KO.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_KO:
        assert line in text


@skip_if_no_srt_ko
def test_srt_ko_timecodes():
    timecodes = [line for line in MOCK_SRT_KO.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_KO)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_de
def test_srt_de_segment_count():
    segments = [block for block in MOCK_SRT_DE.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_DE)


@skip_if_no_srt_de
def test_srt_de_content():
    text = MOCK_SRT_DE.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_DE:
        assert line in text


@skip_if_no_srt_de
def test_srt_de_timecodes():
    timecodes = [line for line in MOCK_SRT_DE.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_DE)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_nl
def test_srt_nl_segment_count():
    segments = [block for block in MOCK_SRT_NL.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_NL)


@skip_if_no_srt_nl
def test_srt_nl_content():
    text = MOCK_SRT_NL.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_NL:
        assert line in text


@skip_if_no_srt_nl
def test_srt_nl_timecodes():
    timecodes = [line for line in MOCK_SRT_NL.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_NL)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_pt
def test_srt_pt_segment_count():
    segments = [block for block in MOCK_SRT_PT.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_PT)


@skip_if_no_srt_pt
def test_srt_pt_content():
    text = MOCK_SRT_PT.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_PT:
        assert line in text


@skip_if_no_srt_pt
def test_srt_pt_timecodes():
    timecodes = [line for line in MOCK_SRT_PT.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_PT)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_vi
def test_srt_vi_segment_count():
    segments = [block for block in MOCK_SRT_VI.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_VI)


@skip_if_no_srt_vi
def test_srt_vi_content():
    text = MOCK_SRT_VI.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_VI:
        assert line in text


@skip_if_no_srt_vi
def test_srt_vi_timecodes():
    timecodes = [line for line in MOCK_SRT_VI.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_VI)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_ru
def test_srt_ru_segment_count():
    segments = [block for block in MOCK_SRT_RU.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_RU)


@skip_if_no_srt_ru
def test_srt_ru_content():
    text = MOCK_SRT_RU.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_RU:
        assert line in text


@skip_if_no_srt_ru
def test_srt_ru_timecodes():
    timecodes = [line for line in MOCK_SRT_RU.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_RU)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_uk
def test_srt_uk_segment_count():
    segments = [block for block in MOCK_SRT_UK.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_UK)


@skip_if_no_srt_uk
def test_srt_uk_content():
    text = MOCK_SRT_UK.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_UK:
        assert line in text


@skip_if_no_srt_uk
def test_srt_uk_timecodes():
    timecodes = [line for line in MOCK_SRT_UK.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_UK)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


@skip_if_no_srt_yue_hk
def test_srt_yue_hk_segment_count():
    segments = [block for block in MOCK_SRT_YUE_HK.read_text(encoding="utf-8").strip().split("\n\n") if block.strip()]
    assert len(segments) == len(EXPECTED_LINES_YUE_HK)


@skip_if_no_srt_yue_hk
def test_srt_yue_hk_content():
    text = MOCK_SRT_YUE_HK.read_text(encoding="utf-8")
    for line in EXPECTED_LINES_YUE_HK:
        assert line in text


@skip_if_no_srt_yue_hk
def test_srt_yue_hk_timecodes():
    timecodes = [line for line in MOCK_SRT_YUE_HK.read_text(encoding="utf-8").splitlines() if "-->" in line]
    assert len(timecodes) == len(EXPECTED_LINES_YUE_HK)
    for tc in timecodes:
        start, end = tc.split(" --> ")
        assert start < end


def test_text_file_in_big5():
    paths.ebook.mkdir(parents=True)
    (paths.ebook / "book.txt").write_bytes("他們說這個國家很漂亮。".encode("big5"))
    ebook_extraction.run()
    assert (paths.chapters_text / "chapter_001.txt").read_text(encoding="utf-8") == "他們說這個國家很漂亮。"
