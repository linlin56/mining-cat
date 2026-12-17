# Mocks

Should only contain short, small files.
Only open-source!

## book_zh-TW.epub

A .epub that I made to test Taiwanese mandarin.

### Content

你好。
我是測試檔案。
我是用來測試軟體是否正常運作的。
「這是一句非常有趣的句子，裡面包含了標點符號。」

## book_zh-CN.epub

A .epub that I made to test Chinese mandarin.

### Content

你好。
我是测试文件。
我是用来测试软件是否正常运行的。
“这是一句非常有趣的句子，里面包含了标点符号。”

## book_ja.epub

A .epub to test Japanese. _(not yet available - use book_ja.txt in the meantime)_

## book_ja.txt / srt_ja.srt

Plain-text and SRT mocks for Japanese.

### Content

こんにちは。
私はテストファイルです。
ソフトウェアが正常に動作するかをテストするために使われます。
「これはとても興味深い文で、句読点が含まれています。」

## book_fr.epub / book_fr.txt / srt_fr.srt

EPUB, plain-text, and SRT mocks for French.

### Content

Bonjour.
Je suis un fichier de test.
Je suis utilisé pour tester le bon fonctionnement du logiciel.
« C'est une phrase très intéressante, qui contient de la ponctuation. »

## book_en.epub / book_en.txt / srt_en.srt

EPUB, plain-text, and SRT mocks for English (United States).

### Content

Hello.
I'm a test file.
I am used to test the proper functioning of the software.
"This is a very interesting sentence that contains punctuation."

## book_en-GB.epub / book_en-GB.txt / srt_en-GB.srt

EPUB, plain-text, and SRT mocks for English (United Kingdom).

### Content

Hello.
I'm a test file.
I am used to test the proper functioning of the software.
'This is a very interesting sentence that contains punctuation.'

## book_it.epub / book_it.txt / srt_it.srt

EPUB, plain-text, and SRT mocks for Italian.

### Content

Ciao.
Sono un file di test.
Vengo utilizzato per verificare il corretto funzionamento del software.
«Questa è una frase molto interessante, che contiene della punteggiatura.»

## book_es.epub / book_es.txt / srt_es.srt

EPUB, plain-text, and SRT mocks for Spanish.

### Content

Hola.
Soy un archivo de prueba.
Soy utilizado para probar el correcto funcionamiento del software.
«Es una frase muy interesante, que contiene puntuación.»
¿Esto es una pregunta?
¡Esto es una exclamación!

## book_pl.epub / book_pl.txt / srt_pl.srt

EPUB, plain-text, and SRT mocks for Polish.

### Content

Cześć.
Jestem plikiem testowym.
Służę do testowania poprawnego działania oprogramowania.
„To jest bardzo interesujące zdanie, które zawiera znaki interpunkcyjne."

## book_ko.epub / book_ko.txt / srt_ko.srt

EPUB, plain-text, and SRT mocks for Korean.

### Content

안녕하세요.
저는 테스트 파일입니다.
저는 소프트웨어가 정상적으로 작동하는지 테스트하는 데 사용됩니다.
"이것은 문장 부호가 포함된 매우 흥미로운 문장입니다."

## book_de.epub / book_de.txt / srt_de.srt

EPUB, plain-text, and SRT mocks for German.

### Content

Hallo.
Ich bin eine Testdatei.
Ich werde verwendet, um die ordnungsgemäße Funktion der Software zu testen.
„Das ist ein sehr interessanter Satz, der Satzzeichen enthält."

## book_pt.epub / book_pt.txt / srt_pt.srt

EPUB, plain-text, and SRT mocks for Portuguese.

### Content

Olá.
Sou um arquivo de teste.
Sou utilizado para testar o bom funcionamento do software.
«Esta é uma frase muito interessante, que contém pontuação.»

## book_vi.epub / book_vi.txt / srt_vi.srt

EPUB, plain-text, and SRT mocks for Vietnamese.

### Content

Xin chào.
Tôi là một tệp thử nghiệm.
Tôi được dùng để kiểm tra hoạt động đúng đắn của phần mềm.
"Đây là một câu rất thú vị có chứa dấu câu."

## book_ru.epub / book_ru.txt / srt_ru.srt

EPUB, plain-text, and SRT mocks for Russian.

### Content

Здравствуйте.
Я тестовый файл.
Меня используют, чтобы проверить правильную работу программы.
«Это очень интересное предложение, в котором есть знаки препинания.»

## book_nl.epub / book_nl.txt / srt_nl.srt

EPUB, plain-text, and SRT mocks for Dutch.

### Content

Hallo.
Ik ben een testbestand.
Ik word gebruikt om de goede werking van de software te testen.
“Dit is een heel interessante zin die leestekens bevat.”

## book_cs.epub / book_cs.txt / srt_cs.srt

EPUB, plain-text, and SRT mocks for Czech.

### Content

Dobrý den.
Jsem testovací soubor.
Sloužím k testování správného fungování programu.
„Toto je velmi zajímavá věta, která obsahuje interpunkční znaménka.“

## book_uk.epub / book_uk.txt / srt_uk.srt

EPUB, plain-text, and SRT mocks for Ukrainian.

### Content

Добрий день.
Я тестовий файл.
Мене використовують, щоб перевірити правильну роботу програми.
«Це дуже цікаве речення, у якому є розділові знаки.»

## book_yue-HK.epub / book_yue-HK.txt / srt_yue-HK.srt

EPUB, plain-text, and SRT mocks for Cantonese (Hong Kong, Traditional).

### Content

你好。
我係測試檔案。
我係用嚟測試軟件係咪正常運作嘅。
「呢句係一個好有趣嘅句子，入面有標點符號。」

## dictionaries/

A few entries from Yomitan/Yomichan dictionaries that MiningCat reads.
Most available dictionaries for Yomitan use the same generator, so we can reliabily estimate their format in most cases.
`domain/dictionary/dictionary_formats.test.py` checks how MiningCat splits them into definitions, examples, notes and source.
When a generator changes its format, a test breaks there.

| File | Dictionary | Entries | License |
| --- | --- | --- | --- |
| `cc_cedict.json` | [CC-CEDICT](https://github.com/MarvNC/cc-cedict-yomitan) | 你好, 行, 學習, L照, 堡寨 | CC BY-SA 4.0 |
| `jitendex.json` | [Jitendex](https://jitendex.org/) | 猫 (ねこま), ＣＤプレーヤー | CC BY-SA 4.0 |
| `kaikki_fr.json` | [kaikki-to-yomitan](https://github.com/yomidevs/kaikki-to-yomitan), French-English (Wiktionary) | chat, 3615 | CC BY-SA 4.0 |
| `kaikki_ko.json` | [kaikki-to-yomitan](https://github.com/yomidevs/kaikki-to-yomitan), Korean-English (Wiktionary) | 여자 | CC BY-SA 4.0 |
| `wordshk.json` | Made up, with the structure of [Words.hk's](https://github.com/MarvNC/wordshk-yomitan) | 你好 | AGPL-3.0 (MiningCat's own version with one word) |
| `krdict.json` | [KRDICT](https://github.com/Lyroxide/yomitan-ko-dic), Korean-English | 가 | CC BY-SA 2.0 KR (National Institute of Korean Language) |
| `stdict.json` | [STDICT](https://github.com/Lyroxide/yomitan-ko-dic), Korean | ㄱ자집 | CC BY-SA 2.0 KR (National Institute of Korean Language) |
| `caocaochan.json` | Made up, with the structure of [caocaochan's](https://github.com/caocaochan) 现代汉语大词典 and Genshin dictionaries | 學習, 苹果 | AGPL-3.0 (MiningCat's own version with two words) |
| `jmdict.json` | [JMdict](https://github.com/yomidevs/jmdict-yomitan) (English, with examples) | 食べる | CC BY-SA 4.0 (EDRDG) |

Note about wordshk: The original content of the dictionary is not open-source.
To avoid any complication, I made a dictionary using the same format as MarvNC's version (the generator is MIT licensed), but with MiningCat's own content.
I think this dictionary should be supported as most people learning Cantonese will use it.

Note about CaoCao's dictionaires: some are converted from works that aren't always open-source.
Like for Words.hk, `caocaochan.json` keeps the structure of their entries with MiningCat's own content to avoid any infringement.
