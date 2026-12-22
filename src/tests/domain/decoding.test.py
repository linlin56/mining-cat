import codecs

import pytest

from miningcat.domain.text.decoding import decode_text

TEXTS = [
    ("cp1251", "Привет, как дела? Я думаю, что всё будет хорошо.", "ru"),
    ("cp1251", "Доброго ранку! Як справи? Я живу в Україні.", "uk"),
    ("cp1250", "Dzień dobry, jak się masz? Myślę, że wszystko będzie dobrze.", "pl"),
    ("cp1250", "Dobrý den, jak se máte? Příliš žluťoučký kůň.", "cs"),
    ("cp1252", "Il a été très étonné. Ça a déjà commencé à côté de l'hôtel.", "fr"),
    ("cp1252", "« Oui », dit Paul.", "fr"),
    ("cp1252", "Ich möchte das schöne Mädchen grüßen, natürlich.", "de"),
    ("cp1252", "El niño está aquí mañana, ¿verdad? Sí, señor.", "es"),
    ("big5", "他們說這個國家很漂亮。", "zh"),
    ("gb18030", "他们说这个国家很漂亮。", "zh"),
    ("shift_jis", "これは日本語の文章です。", "ja"),
    ("shift_jis", "はい、ｱﾘｶﾞﾄｳ｡", "ja"),
    ("cp1252", "Det finnes små øyer.", "no"),
    ("cp1252", "Där är en blå sjö på ön.", "sv"),
    ("euc-kr", "안녕하세요, 저는 한국 사람입니다.", "ko"),
]


@pytest.mark.parametrize(("encoding", "text", "language"), TEXTS)
@pytest.mark.parametrize("repeated", [1, 20])
def test_legacy_encodings(encoding, text, language, repeated):
    data = (text * repeated).encode(encoding)
    assert decode_text(data) == text * repeated
    assert decode_text(data, language) == text * repeated


@pytest.mark.parametrize(("encoding", "text", "language"), TEXTS)
@pytest.mark.parametrize("hint", ["zh", "ja", "ko", "fr", "pl", "ru"])
def test_a_wrong_hint_doesnt_override_the_text(encoding, text, language, hint):
    assert decode_text(text.encode(encoding), hint) == text


def test_the_hint_decides_when_the_text_doesnt():
    # The same byte is a letter of both languages.
    data = b"se\xf1"
    assert decode_text(data) == decode_text(data, "es") == "señ"
    assert decode_text(data, "pl") == "seń"


@pytest.mark.parametrize("hint", [None, "ru"])
def test_the_hint_is_ignored_for_unicode_files(hint):
    text = "他們說 été"
    for data in (text.encode(), codecs.BOM_UTF8 + text.encode(), text.encode("utf-16")):
        assert decode_text(data, hint) == text


def test_a_text_whose_first_pages_are_ascii():
    text = "The first pages. " * 2000 + "Voilà un café très étonné."
    assert decode_text(text.encode("cp1252")) == text
