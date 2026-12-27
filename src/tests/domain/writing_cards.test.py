import re

from miningcat.domain.cards import note_type, writing

GAP = '<span class="mc-gap">ㄉㄧㄢˋ ㄧㄥˇ</span>'


def test_the_gap_shows_the_reading_of_the_word():
    assert writing.gap_reading("電影[dian4 ying3]", "", "zhuyin") == "ㄉㄧㄢˋ ㄧㄥˇ"
    assert writing.gap_reading("電影[dian4 ying3]", "", "pinyin") == "diàn yǐng"
    assert writing.gap_reading("AA制[zhi4]", "", "zhuyin") == "AA ㄓˋ"
    # A note made without the readings in brackets still has its Reading field.
    for reading in ("ㄉㄧㄢˋㄧㄥˇ", "dian4 ying3", "diànyǐng"):
        assert writing.gap_reading("電影", reading, "zhuyin") == "ㄉㄧㄢˋ ㄧㄥˇ"
        assert writing.gap_reading("電影", reading, "pinyin") == "diàn yǐng"
    assert writing.gap_reading("電影", "?", "zhuyin") == "?"


def test_the_word_is_hidden_everywhere_in_the_sentence():
    sentence = (
        "看[kan4]<strong>電影[dian4 ying3]</strong>，台灣[tai2 wan1]電影[dian4 ying3]&amp;電影院[dian4 ying3 yuan4]"
    )
    assert writing.gap_sentence(sentence, "電影", "ㄉㄧㄢˋ ㄧㄥˇ") == f"看{GAP}，台灣{GAP}&amp;＿＿院"


def test_a_sentence_without_its_word_marked_or_without_text():
    assert writing.gap_sentence("我看電影。", "電影", "ㄉㄧㄢˋ ㄧㄥˇ") == f"我看{GAP}。"
    assert writing.gap_sentence("", "電影", "ㄉㄧㄢˋ ㄧㄥˇ") == GAP
    assert writing.gap_sentence("我餓了。", "電影", "ㄉㄧㄢˋ ㄧㄥˇ") == GAP


def test_the_hint_never_shows_the_word():
    definition = "<p>電影 (ㄉㄧㄢˋ ㄧㄥˇ) ★★★</p><p>film, 看電影 (voir)</p>"
    assert writing.hint(definition, "電影") == "<p>film, 看＿＿ (voir)</p>"
    assert writing.hint('<img src="電影.png">film', "電影") == '<img src="電影.png">film'


def test_the_characters_to_draw():
    assert writing.characters("AA制") == ["制"]
    assert writing.characters("謝謝") == ["謝"]
    assert writing.characters("OK") == []


def test_a_note_without_the_writing_field_has_no_card():
    """Anki makes a card as soon as a field shows on its front, so every field must be inside the condition."""
    front = note_type.templates({"zh": "zhuyin"})["cards"]["Writing"]["Front"]
    outside = re.sub(r"\{\{#Writing\}\}.*\{\{/Writing\}\}", "", front, flags=re.S)
    assert "{{" not in outside
    assert "mc-variants" in front
