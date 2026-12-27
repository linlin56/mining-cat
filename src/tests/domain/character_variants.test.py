from miningcat.domain.dictionary.character_variants import forms_named


def test_the_forms_named_by_the_definitions():
    assert forms_named(["variant of 裡|里[lǐ]", "【裏】 「裡」的異體字。"]) == ["裡", "里"]
    assert forms_named(["old variant of 床[chuáng]", "variant of 歲|岁[suì], year"]) == ["床", "歲", "岁"]


def test_the_simplified_forms_come_first_for_their_learners():
    assert forms_named(["variant of 國|国[guo2]"]) == ["國", "国"]
    assert forms_named(["variant of 國|国[guo2]"], simplified=True) == ["国", "國"]


def test_a_form_may_be_followed_by_punctuation():
    for text in ("(variant of 裡)", "variant of 裡.", '"variant of 裡"', "variant of 裡"):
        assert forms_named([text]) == ["裡"]


def test_a_variant_of_a_word_names_no_character():
    assert forms_named(["variant of 這裡|这里[zhè lǐ]", "to shine on", "「這裡」的異體字"]) == []
