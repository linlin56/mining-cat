import re

from miningcat.domain.cards import hanja, note_type, writing
from miningcat.domain.text.scripts import CHINESE_CHARACTERS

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
    assert writing.gap_sentence(sentence, "電影", GAP) == f"看{GAP}，台灣{GAP}&amp;＿＿院"


def test_a_sentence_without_its_word_marked_or_without_text():
    assert writing.gap_sentence("我看電影。", "電影", GAP) == f"我看{GAP}。"
    assert writing.gap_sentence("", "電影", GAP) == GAP
    assert writing.gap_sentence("我餓了。", "電影", GAP) == GAP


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


def test_every_character_to_write_is_drawn():
    """The mark 々 repeats the kanji before it, and 〇 is a numeral."""
    assert writing.characters("時々") == ["時", "々"]
    assert writing.characters("人々") == ["人", "々"]
    assert writing.characters("佐々木") == ["佐", "々", "木"]
    assert writing.characters("二〇二六") == ["二", "〇", "六"]
    assert writing.characters("食べる") == ["食"]
    script = note_type.templates({"zh": "zhuyin"})["cards"]["Writing"]["Back"]
    assert f"[{CHINESE_CHARACTERS}]" in script and "__" not in script.split("mc-strokes")[-1]


def japanese(word, reading, sentence):
    fields = {"Sentence": sentence, "Reading": reading, "Definition": f"{word} to eat"}
    return writing.card_fields("ja", fields, word, word, "")


def test_a_japanese_word_shows_the_reading_of_its_form():
    asked = lambda *reading: "".join(reading)
    gap = lambda reading: f'<span class="mc-gap">{reading}</span>'
    # The whole word is asked, in the form the sentence gives it.
    front = japanese("食べる", "たべる", "昨日<b>食べた</b>。食べたい。")["Writing"]
    assert front == asked("昨日", gap("たべた"), "。＿＿＿い。")
    assert japanese("取り扱う", "とりあつかう", "<b>取り扱って</b>")["Writing"] == gap("とりあつかって")
    assert japanese("時々", "ときどき", "<b>時々</b>行く")["Writing"] == asked(gap("ときどき"), "行く")
    # The kanji of 来る changes its reading.
    assert japanese("来る", "くる", "もう<b>来た</b>")["Writing"] == asked("もう", gap("きた"))
    # A sentence may write the word in kana, and a note may have no reading.
    assert japanese("食べる", "たべる", "<b>たべた</b>")["Writing"] == gap("たべた")
    assert japanese("食べる", "", "<b>食べる</b>")["Writing"] == gap("たべる")
    assert japanese("食べる", "たべる", "")["Writing hint"] == "＿＿＿ to eat"


def test_cantonese_and_taigi_keep_their_readings():
    assert writing.gap_reading("", "nei5 hou2", "", "yue") == "nei5 hou2"
    assert writing.gap_reading("佮意[kah-ì]", "", "tailo", "nan") == "kah-ì"
    fields = {"Sentence": "<b>你好</b>呀", "Reading": "nei5 hou2"}
    assert (
        writing.card_fields("yue", fields, "你好", "你好", "")["Writing"] == '<span class="mc-gap">nei5 hou2</span>呀'
    )
    # Without any reading, the gap still says how long the word is.
    fields = {"Sentence": "<b>你好</b>呀"}
    assert writing.card_fields("yue", fields, "你好", "你好", "")["Writing"] == '<span class="mc-gap">＿＿</span>呀'


def test_a_korean_word_asks_for_its_hanja():
    fields = {"Sentence": "친구를 <b>소개했다</b>.", "Definition": "<p>紹介: to introduce</p>"}
    filled = writing.card_fields("ko", fields, "소개하다", "紹介하다", "")
    assert filled["Writing"] == (
        '친구를 <b>소개했다</b>.<div class="mc-boxes">□□하다</div>'
        '<div class="mc-writing-meaning"><p>＿＿: to introduce</p></div>'
    )
    assert filled["Writing hint"] == ""
    # The word is highlighted when the sentence doesn't do it, and stands alone without a sentence.
    assert writing.korean_front("학교에 간다", "", "학교", "學校").startswith("<b>학교</b>에 간다")
    assert writing.korean_front("", "", "학교", "學校") == '<b>학교</b><div class="mc-boxes">□□</div>'


def test_a_korean_sentence_written_in_hanja_is_read_in_hangul():
    front = lambda sentence, hangul, hanja: writing.korean_front(sentence, "", hangul, hanja).split("<div")[0]
    assert front("<b>學校</b>에 간다", "학교", "學校") == "<b>학교</b>에 간다"
    assert front("學校에 간다", "학교", "學校") == "<b>학교</b>에 간다"
    # The word keeps its form, and the other hanja of the sentence stay hidden.
    assert front("親舊를 <b>紹介했다</b>", "소개하다", "紹介하다") == "＿＿를 <b>소개했다</b>"
    # A form with other hanja than the note's still says which word it is.
    assert front("<b>砂果</b>", "사과", "沙果") == "<b>사과</b>"


def test_a_japanese_word_without_any_reading_has_a_gap():
    assert writing.japanese_gap("饂飩麺麭", "饂飩麺麭", "") == '<span class="mc-gap">＿＿＿＿</span>'


def test_the_hanja_are_aligned_with_their_hangul():
    parts = lambda written, hangul: [(part.text, part.hangul) for part in hanja.segments(written, hangul)]
    assert parts("學校", "학교") == [("學校", "학교")]
    assert parts("紹介하다", "소개하다") == [("紹介", "소개"), ("하다", "하다")]
    assert parts("漢字한글漢字", "한자한글한자") == [("漢字", "한자"), ("한글", "한글"), ("漢字", "한자")]
    assert parts("먼東", "먼동") == [("먼", "먼"), ("東", "동")]
    # The dictionary writes the hanja without the spaces of the hangul.
    assert hanja.hanja_field("社會還元", "사회 환원") == "社會[사회] 還元[환원]"
    assert hanja.hanja_field("紹介하다", "소개하다") == "紹介[소개]하다"
    # The word stays whole when both forms don't match, even with the same length.
    assert parts("市內bus", "시내버스") == [("市內bus", "시내버스")]
    assert hanja.hanja_field("現金引出card", "현금 인출 카드") == "現金引出card"


def test_the_form_a_dictionary_gives_of_the_hanja():
    assert hanja.written_form("學校") == "學校"
    assert hanja.written_form("納付/納附되다") == "納付되다"
    assert hanja.written_form("沙果/砂果") == "沙果"
    assert hanja.written_form("盟誓▽하다") == "盟誓하다"
    assert hanja.written_form("") == hanja.written_form("shuttlecock") == hanja.written_form("oden[御田]") == ""
