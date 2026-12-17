from miningcat.application.anki.note_fields import derived_fields, note_fields
from miningcat.domain.cards import note_type
from miningcat.domain.cards.fields import guess_field_templates
from miningcat.domain.text import pitch_accent


def test_morae_keep_small_kana_with_the_one_before():
    assert pitch_accent.morae("きょう") == ["きょ", "う"]
    assert pitch_accent.morae("しゃしん") == ["しゃ", "し", "ん"]
    assert pitch_accent.morae("コーヒー") == ["コ", "ー", "ヒ", "ー"]


def test_patterns_of_the_downstep_position():
    assert pitch_accent.pattern("さくら", 0) == "heiban"
    assert pitch_accent.pattern("いのち", 1) == "atamadaka"
    assert pitch_accent.pattern("おかし", 2) == "nakadaka"
    assert pitch_accent.pattern("おとこ", 3) == "odaka"
    assert pitch_accent.pattern("き", 1) == "atamadaka"  # With one mora, its drop is the head's.
    # Verbs and i-adjectives with a drop are kifuku wherever it is, and heiban without one.
    assert pitch_accent.pattern("たべる", 2, True) == "kifuku"
    assert pitch_accent.pattern("あそぶ", 0, True) == "heiban"
    assert pitch_accent.pattern("さくら", 5) == ""  # This position is past its last mora.


def test_conjugated_parts_of_speech():
    assert pitch_accent.conjugated(["v1"]) and pitch_accent.conjugated(["v5k"]) and pitch_accent.conjugated(["adj-i"])
    assert pitch_accent.conjugated(["vs-s"]) and pitch_accent.conjugated(["vk"])
    assert not pitch_accent.conjugated(["vs"])  # A する noun such as 料理 takes the noun's accent.
    assert not pitch_accent.conjugated(["adj-na"]) and not pitch_accent.conjugated([])


def test_markers():
    assert pitch_accent.marker(2, True) == "k2" and pitch_accent.marker(0, True) == "0"
    assert pitch_accent.marker(3) == "3"
    assert pitch_accent.parse_marker("k2") == (2, True) and pitch_accent.parse_marker(" 0 ") == (0, False)
    assert pitch_accent.parse_marker("h") is None and pitch_accent.parse_marker("") is None


def test_the_accent_goes_in_the_first_brackets():
    assert pitch_accent.with_pitch("食[た]べる", "k2") == "食[た;k2]べる"
    assert pitch_accent.with_pitch("取[と]り扱[あつか]い", "0") == "取[と;0]り扱[あつか]い"
    assert pitch_accent.with_pitch("ここ", "0") == "ここ[ここ;0]"  # A word in kana only gets brackets of its own.
    assert pitch_accent.with_pitch("日本", "2") == "日本"  # Without a reading, there is nowhere to write it.
    assert pitch_accent.with_pitch("食[た]べる", "") == pitch_accent.with_pitch("食[た]べる", "x") == "食[た]べる"


def test_japanese_cards_get_their_pitch_accent():
    card = {"word": "食べる", "reading": "たべる", "pitch": "k2"}
    assert derived_fields("ja", card) == {"word_readings": "食[た]べる", "pitch": "2"}
    # MiningCat's note type reads the accent in the brackets, while another one would take it for the reading.
    miningcat = {"fields": note_type.field_templates("ja")}
    assert note_fields(miningcat, card, {}, "ja")["Word with reading"] == "食[た;k2]べる"
    assert note_fields(miningcat, {**card, "pitch": ""}, {}, "ja")["Word with reading"] == "食[た]べる"
    own = {"fields": {"Furigana": "{word_readings}"}}
    assert note_fields(own, card, {}, "ja") == {"Furigana": "食[た]べる"}
    # Another note type's pitch field gets the downstep position alone.
    setup = {"fields": {"Expression": "{word}", "PitchPosition": "{pitch}"}}
    assert note_fields(setup, {"word": "食べる", "reading": "たべる", "pitch": "k2"}, {}, "ja") == {
        "Expression": "食べる",
        "PitchPosition": "2",
    }
    lapis = guess_field_templates(["Expression", "PitchCategories", "PitchPosition", "Audio"])
    assert lapis["PitchPosition"] == "{pitch}" and lapis["PitchCategories"] != "{pitch}"
