import random

from miningcat.domain.subtitles.audiobook_place import BookText

random.seed(7)
POOL = "的一是不了人我在有他這中大來上國個到說們為子和你地出道也時年得就那要下以生會自著去之過家學對可她裡後小麼心多天而能好都然沒日於起還發成事只作當想看文無開手十用主行方又如前所本見經頭面公同三已老從動兩長知民樣現分將外但身些與高意進把法此實回二理美點月明其種聲全工己話兒者向情部正名定女問力機給等幾很業最間新什打便位因重被走電四第門相次東政海口使教西再平真聽世氣信北少關並內加化由卻代軍產入先山五太水萬市眼體別處總才場師書比住員九笑性通目華報立馬命張活難神數件安表原車白應路期叫死常提感金何更反合放做系計或司利受光王果親界及今京務制解各任至清物台象記邊共風戰干接它許八特覺望直服毛林題建南度統色字請交愛讓"


def sentence():
    return "".join(random.choice(POOL) for _ in range(14))


SENTENCES = [sentence() for _ in range(300)]
BOOK = BookText("".join(SENTENCES), "zh")
START = sum(len(earlier) for earlier in SENTENCES[:120])


def misheard(text, every=9):
    """A transcription: one character in `every` wrong."""
    return "".join("某" if index % every == 4 else character for index, character in enumerate(text))


def test_a_transcription_is_found_where_it_is_in_the_book():
    heard = "".join(SENTENCES[120:126])
    assert BOOK.locate(heard) == (START, START + len(heard))


def test_a_transcription_a_little_wrong_and_an_introduction_not_in_the_book():
    heard = "這是有聲書由某某朗讀" + misheard("".join(SENTENCES[120:126]))
    first, last = BOOK.locate(heard)
    assert first == START and abs(last - (START + 6 * 14)) <= 4


def test_a_transcription_not_in_the_book():
    assert BOOK.locate("".join(sentence() for _ in range(6))) is None
    assert BOOK.locate("") is None


def test_only_after_a_place():
    # When a book has the same passage twice, the one after `after` is found.
    twice = BookText("".join(SENTENCES[:50] + SENTENCES[10:20] + SENTENCES[50:60]), "zh")
    heard = "".join(SENTENCES[10:14])
    at = sum(len(sentence) for sentence in SENTENCES[:10])
    assert twice.locate(heard)[0] == at
    again = sum(len(sentence) for sentence in SENTENCES[:50])
    assert twice.locate(heard, after=at + 1)[0] == again


def test_a_language_with_spaces():
    words = "the old man walked slowly to the market where his daughter sold bread every morning before dawn".split()
    text = "".join(words * 3 + ["andthenhesatdownbytheriverandwatchedtheboats"])
    book = BookText(text, "en")
    assert book.locate("hesatdownbytheriverandwatchedtheboats") is not None
