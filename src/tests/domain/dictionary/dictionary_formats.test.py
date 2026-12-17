"""Real entries of the dictionaries' generators (tests/mock/dictionaries/), as glossary.structure splits them: a
generator changing its format breaks a test here instead of the popup quietly showing less."""

import json

import pytest
from shared import MOCK_DIR

from miningcat.domain.dictionary.glossary import plain_text, structure


def entry(name: str, expression: str, reading: str | None = None) -> list:
    """The structured glossary of a fixture's entry."""
    rows = json.loads((MOCK_DIR / "dictionaries" / f"{name}.json").read_text())["rows"]
    row = next(candidate for candidate in rows if candidate[0] == expression and reading in (None, candidate[1]))
    return structure(row[5], row[0])


def json_row(name: str, index: int) -> list:
    """The structured glossary of a fixture's row."""
    row = json.loads((MOCK_DIR / "dictionaries" / f"{name}.json").read_text())["rows"][index]
    return structure(row[5], row[0])


def parts(glossary: list) -> dict:
    """{"definitions": [(lang, text)], "notes": [text], "source": [text], "examples": [{text, translation}]}"""
    out = {"definitions": [], "notes": [], "source": [], "examples": []}
    for item in glossary:
        if item.get("type") == "senses":
            out["examples"] += item["examples"]
        elif item.get("role") in ("notes", "source"):
            out[item["role"]].append(plain_text(item["content"]).strip())
        else:
            out["definitions"].append((item.get("lang", ""), plain_text(item["content"]).strip()))
    return out


@pytest.mark.parametrize(
    "name", ["caocaochan", "cc_cedict", "jitendex", "jmdict", "kaikki_fr", "kaikki_ko", "krdict", "stdict", "wordshk"]
)
def test_fixtures_are_small_and_say_their_license(name):
    path = MOCK_DIR / "dictionaries" / f"{name}.json"
    data = json.loads(path.read_text())
    assert data["license"] and data["source"].startswith("https://") and data["rows"]
    assert path.stat().st_size < 20_000


def test_cc_cedict_without_its_headword():
    # Its 【學習・学习】 line goes, since the popup shows the word.
    assert parts(entry("cc_cedict", "學習"))["definitions"] == [("", "to learn; to study")]
    assert parts(entry("cc_cedict", "你好"))["definitions"] == [("", "hello; hi")]
    assert parts(entry("cc_cedict", "行", "xíng"))["definitions"][0][1].startswith("(bound form) to walk")
    # The Chinese words of its English sentences stay in them rather than forming a Chinese part.
    assert parts(entry("cc_cedict", "L照"))["definitions"] == [("", "nude picture (from 裸照)")]
    assert parts(entry("cc_cedict", "堡寨"))["definitions"] == [("", "fortfortressCL:座")]


def test_jitendex_examples_and_source():
    cd = parts(entry("jitendex", "ＣＤプレーヤー"))
    assert cd["examples"] == [
        {"text": "私は、このＣＤプレイヤーをただで得ました。", "translation": "I got this CD player for free."}
    ]
    assert cd["source"] == ["JMdict | Tatoeba"]
    [(lang, text)] = cd["definitions"]
    assert lang == "" and text == "nounCD player"
    # This is the table of spellings and readings.
    assert cd["notes"] == ["formsＣＤプレーヤーＣＤプレイヤーシーディープレーヤーシーディープレイヤー"]
    # Only "See also" (en) and its 猫 link (ja) are marked, so nothing is split by language.
    cat = parts(entry("jitendex", "猫", "ねこま"))
    assert [lang for lang, _ in cat["definitions"]] == [""] and cat["source"] == ["JMdict"]


def test_kaikki_examples_and_wiktionary_link():
    women = parts(entry("kaikki_ko", "여자"))
    assert women["examples"] == [
        {"text": "여자친구", "translation": "girlfriend"},
        {"text": "여자 세 명이 왔다 갔다.", "translation": "Three women came and went."},
    ]
    assert women["source"] == ["Wiktionary"]
    assert women["definitions"] == [("", "woman")]
    # Its grammar and morphemes make one block of notes.
    assert women["notes"] == [
        "Grammar여자 • (yeoja) (hanja 女子)MorphemesSino-Korean word from 女子, from 女 (“female”) + 子 (“offspring”)"
    ]
    minitel = parts(entry("kaikki_fr", "3615"))
    assert minitel["examples"] == [{"text": "3615 LOVE"}]
    assert "1 example" not in minitel["definitions"][0][1]
    cat = parts(entry("kaikki_fr", "chat"))
    assert cat["examples"] == [] and cat["definitions"] == [
        ("", "cat (feline)(male) cat, tom, tomcattag, tig (children’s game)")
    ]
    [notes] = cat["notes"]
    assert notes.startswith("Grammarchat m (plural chats") and "EtymologyInherited from Middle French chat" in notes


def test_jmdict_examples_without_their_own_marks():
    # A box of examples has a line each, the Japanese sentence then its English one.
    eat = parts(entry("jmdict", "食べる"))
    assert eat["definitions"] == [("", "to eat")]
    assert eat["examples"] == [{"text": "もっと果物を食べるべきです。", "translation": "You should eat more fruit."}]


def test_krdict_examples_related_words_and_headword():
    edge, suffix = (parts(entry("krdict", "가", None)), parts(json_row("krdict", 1)))
    assert edge["examples"][:2] == [
        {"text": "가를 꾸미다."},
        {"text": "가를 장식하다."},
    ]  # Its phrases are on one line.
    assert {"text": "가 차는 어디에 주차했어요? 나 저기 운동장 가에 세워 뒀어요."} in edge[
        "examples"
    ]  # This is a dialogue.
    assert edge["definitions"][0] == (
        "en",
        "edge; vergeThe perimeter or outer limits of a place or a thing.by; fringeThe surrounding area of a place.",
    )
    assert all("가1" not in text for _, text in edge["definitions"])  # Its headword goes.
    assert suffix["examples"] == [{"text": "김가"}, {"text": "박가"}, {"text": "이가"}]


def test_stdict_examples_and_related_words():
    house = parts(entry("stdict", "ㄱ자집"))
    assert house["definitions"] == [("", "건설‘ㄱ’ 자 모양으로 만든 집.")]
    assert house["examples"] == [{"text": "사랑채도 없이 겨우 안방, 머릿방, 마루, 부엌을 갖춘 ㄱ자집."}]
    assert house["notes"] == ["동의어 곡자집, 기역자집"]


def test_caocaochan_without_headword_and_with_examples():
    study = parts(entry("caocaochan", "學習"))
    # Its sense numbers (❶ ❷) go too, since its senses are lines of their own.
    assert study["definitions"] == [("", "通过读书、练习等方法得到新的知识或本领。照着别人的样子去做。")]
    assert study["examples"] == [{"text": "她每天晚上学习一个小时的中文。"}, {"text": "我们要学习他认真的态度。"}]
    # In this Genshin dictionary, the English name is a few words of the Chinese entry, not a part of its own.
    apple = parts(entry("caocaochan", "苹果"))
    assert [lang for lang, _ in apple["definitions"]] == [""] and "一种常见的水果" in apple["definitions"][0][1]
    assert apple["notes"] == ["道具"]


def test_words_hk_explanations_translations_examples_and_source():
    hello = parts(entry("wordshk", "你好"))
    assert hello["definitions"] == [
        ("yue", "見面嗰陣同人講嘅說話寫信開頭嘅客氣說話"),
        ("en", "hello; a greetinga polite opening of a letter"),
    ]
    assert hello["examples"] == [
        {"text": "講你好", "translation": "to say hello"},
        {"text": "你好，我係阿明。", "translation": "Hello, I'm Ming."},
    ]
    assert hello["source"] == ["粵典 words.hk"]
