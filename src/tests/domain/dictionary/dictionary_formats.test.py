"""Real entries of the dictionaries' generators (tests/mock/dictionaries/), as glossary.structure splits them: a
generator changing its format breaks a test here instead of the popup quietly showing less."""
import json

import pytest

from miningcat.domain.dictionary.glossary import plain_text, structure

from shared import MOCK_DIR


def entry(name: str, expression: str, reading: str | None = None) -> list:
    """The structured glossary of a fixture's entry."""
    rows = json.loads((MOCK_DIR / "dictionaries" / f"{name}.json").read_text())["rows"]
    row = next(r for r in rows if r[0] == expression and reading in (None, r[1]))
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


@pytest.mark.parametrize("name", ["cc_cedict", "jitendex", "kaikki_fr", "kaikki_ko", "wordshk"])
def test_fixtures_are_small_and_say_their_license(name):
    path = MOCK_DIR / "dictionaries" / f"{name}.json"
    data = json.loads(path.read_text())
    assert data["license"] and data["source"].startswith("https://") and data["rows"]
    assert path.stat().st_size < 20_000


def test_cc_cedict_is_shown_as_it_is():
    # a "zh" over the whole entry, its English definitions included: not split by language
    [(lang, text)] = parts(entry("cc_cedict", "你好"))["definitions"]
    assert lang == "" and text == "hello; hi"
    assert parts(entry("cc_cedict", "行", "ㄒㄧㄥˊ"))["definitions"][0][1].startswith("(bound form) to walk")


def test_jitendex_examples_and_source():
    cd = parts(entry("jitendex", "ＣＤプレーヤー"))
    assert cd["examples"] == [{"text": "私は、このＣＤプレイヤーをただで得ました。", "translation": "I got this CD player for free."}]
    assert cd["source"] == ["JMdict | Tatoeba"]
    [(lang, text)] = cd["definitions"]
    assert lang == "" and text == "nounCD player"
    # the table of spellings and readings
    assert cd["notes"] == ["formsＣＤプレーヤーＣＤプレイヤーシーディープレーヤーシーディープレイヤー"]
    # "See also" (en) and its 猫 link (ja) are marked, the definitions aren't: no split by language
    cat = parts(entry("jitendex", "猫", "ねこま"))
    assert [lang for lang, _ in cat["definitions"]] == [""] and cat["source"] == ["JMdict"]


def test_kaikki_examples_and_wiktionary_link():
    women = parts(entry("kaikki_ko", "여자"))
    assert women["examples"] == [{"text": "여자친구", "translation": "girlfriend"},
                                 {"text": "여자 세 명이 왔다 갔다.", "translation": "Three women came and went."}]
    assert women["source"] == ["Wiktionary"]
    assert women["definitions"] == [("", "woman")]
    # its grammar and morphemes, one block of notes
    assert women["notes"] == ["Grammar여자 • (yeoja) (hanja 女子)MorphemesSino-Korean word from 女子, from 女 (“female”) + 子 (“offspring”)"]
    minitel = parts(entry("kaikki_fr", "3615"))
    assert minitel["examples"] == [{"text": "3615 LOVE"}]
    assert "1 example" not in minitel["definitions"][0][1]
    cat = parts(entry("kaikki_fr", "chat"))
    assert cat["examples"] == [] and cat["definitions"] == [("", "cat (feline)(male) cat, tom, tomcattag, tig (children’s game)")]
    [notes] = cat["notes"]
    assert notes.startswith("Grammarchat m (plural chats") and "EtymologyInherited from Middle French chat" in notes


def test_words_hk_explanations_translations_examples_and_source():
    hello = parts(entry("wordshk", "你好"))
    assert hello["definitions"] == [("yue", "見面嗰陣同人講嘅說話寫信開頭嘅客氣說話"),
                                    ("en", "hello; a greetinga polite opening of a letter")]
    assert hello["examples"] == [{"text": "講你好", "translation": "to say hello"},
                                 {"text": "你好，我係阿明。", "translation": "Hello, I'm Ming."}]
    assert hello["source"] == ["粵典 words.hk"]
