import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from miningcat.domain.text import sentences
from miningcat.domain.text.sentences import sentence_around, sentence_spans, split_sentences

SCRIPT = Path(sentences.__file__).parents[2] / "interfaces/web/static/components/sentences.js"

# Each text is written as the list of its sentences, separated by a space.
CUT_TEXTS = [
    ["M. Dupont est là.", "Il attend Mme. Martin."],
    ["Mr. Smith met Dr. J. K. Jones.", "They left."],
    ["Obst, z. B. Äpfel, ist gut.", "Das heißt, d.h. Birnen auch."],
    ["We saw apples, pears, etc. and left.", "We ate bread, etc.", "Then we slept."],
    ["He woke at 5 a.m. on Monday.", "She woke at 6 a.m.", "They met."],
    ["See vol. 3 and p. 12 of it.", "He said no.", "Then he left."],
    ["Well... maybe.", "I wait…", "He left."],
    ["Je… je ne sais pas.", "“Well…” he said.", "Oui."],
    ["It was I.", "He knew.", "Allons-y.", "Il l'a.", "Puis rien."],
    ["А. С. Пушкин жил на ул. Мойка.", "Это я.", "Я сказал им.", "Он ушёл."],
    ["It costs 3.5 euros!", "Really?", "Yes."],
    ["Vâng ạ.", "Em đi."],
    ["Oui, il y en a.", "Puis il part.", "Voici M. Dupont."],
    ["We chose plan B.", "Then we left the U.S.", "They stayed.", "George W. Bush spoke."],
    ["Так, є.", "Він тут."],
    ["C'est mon prof.", "Il est gentil."],
    ["I live on Main St.", "She lives in St. Louis."],
    ["Un fruit, p. ex. Une pomme.", "Un livre de J. K. Rowling.", "И т. д.", "Он ушёл."],
]
# These texts have no space between their sentences, or cut at a line break.
OTHER_TEXTS = ["他走了。她說：「好……」我不知道。", "Mr.\nSmith left", "  Hello.  World  ", "", "Dr. ", "Wait...\nmaybe"]


@pytest.mark.parametrize("expected", CUT_TEXTS)
def test_sentences_are_not_cut_at_abbreviations(expected):
    text = " ".join(expected)
    assert [text[start:end] for start, end in sentence_spans(text)] == expected
    assert split_sentences(text) == expected


def test_a_line_break_ends_a_sentence_even_after_an_abbreviation():
    assert sentence_spans("Mr.\nSmith") == [(0, 3), (4, 9)]


def test_the_page_has_the_same_abbreviations():
    script = SCRIPT.read_text(encoding="utf-8")
    for name in ("ABBREVIATIONS", "FINAL_ABBREVIATIONS", "NUMBER_ABBREVIATIONS"):
        listed = re.search(rf"const {name} = new Set\(\s*[\"`]([^\"`]+)[\"`]", script)
        assert set(listed[1].split()) == getattr(sentences, name)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_the_page_cuts_the_same_sentences():
    texts = [" ".join(expected) for expected in CUT_TEXTS] + OTHER_TEXTS
    program = (
        f"globalThis.window = globalThis; {SCRIPT.read_text(encoding='utf-8')};"
        f"console.log(JSON.stringify({json.dumps(texts)}.map(window.MiningCatSentences.spans)));"
    )
    result = subprocess.run(["node", "-"], input=program, capture_output=True, encoding="utf-8", check=True)
    assert json.loads(result.stdout) == [[list(span) for span in sentence_spans(text)] for text in texts]


def test_the_sentence_of_the_word_is_cut_from_the_text_around_it():
    assert sentence_around("前の文だ。「吾輩は", "猫", "である」と言った。次の文。") == "「吾輩は猫である」と言った。"
    assert sentence_around("He left. Then she ", "smiled", " at him. The end") == "Then she smiled at him."


def test_a_paragraph_ends_a_sentence():
    assert sentence_around("第一章\n他一邊走一邊", "說話", "，聲音很小\n第二段") == "他一邊走一邊說話，聲音很小"


def test_without_text_around_the_word_is_the_sentence():
    assert sentence_around("", " 猫 ", "") == "猫"
    assert sentence_around("終わり。", "猫", "") == "猫"
