import pytest

from miningcat.domain.languages import Language
from miningcat.domain.text.name_replacements import PRONOUNS, cleaned, replace_names

NAMES = {"小美": "她", "阿明": "他", "Alex": "妳"}


def test_cleaned_keeps_the_pairs_with_a_name():
    pairs = [
        {"name": " 小美 ", "replacement": "她 "},
        {"name": "", "replacement": "他"},
        {"name": "阿明"},
        "not a pair",
    ]
    assert cleaned(pairs) == {"小美": "她"}  # The name 阿明 has nothing to replace it with.
    assert cleaned("not a list") == {}


def test_every_language_has_its_pronouns():
    assert set(PRONOUNS) == set(Language.ids())


@pytest.mark.parametrize(
    "text, expected",
    [
        ("小美，妳今天來社團嗎？", "她，妳今天來社團嗎？"),
        ("小美和阿明在聊天。", "她和他在聊天。"),
        ("Alex，早安！", "妳，早安！"),
        ("Alex說：「好啊。」", "妳說：「好啊。」"),
        ("沒有名字的句子。", "沒有名字的句子。"),
    ],
)
def test_replace_names(text, expected):
    assert replace_names(text, NAMES) == expected


def test_the_longest_name_is_replaced_first():
    assert replace_names("小美美和小美", {"小美": "她", "小美美": "X"}) == "X和她"


def test_a_name_in_latin_letters_is_only_replaced_as_a_whole_word():
    assert replace_names("Ann met Anna and Hann.", {"Ann": "she"}) == "She met Anna and Hann."


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Ann is here.", "She is here."),
        ("I saw Ann.", "I saw she."),
        ("Hi! Ann is here.", "Hi! She is here."),
        ("“Ann!” Ann is here.", "“She!” She is here."),
        ("« Ann arrive », dit-il.", "« She arrive », dit-il."),
    ],
)
def test_a_pronoun_starting_a_sentence_takes_a_capital(text, expected):
    assert replace_names(text, {"Ann": "she"}) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Tuấn đến rồi.", "Tuấn đến rồi."),  # This letter is from Latin Extended Additional.
        ("Tu đến rồi.", "Nó đến rồi."),
        ("Tu\u0301 đến.", "Tu\u0301 đến."),  # This is a combining accent.
    ],
)
def test_a_vietnamese_name_is_only_replaced_as_a_whole_word(text, expected):
    assert replace_names(text, {"Tu": "nó"}) == expected


def test_nothing_to_replace():
    assert replace_names("小美", {}) == "小美"
    assert replace_names("", NAMES) == ""
