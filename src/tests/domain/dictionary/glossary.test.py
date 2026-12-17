from miningcat.domain.dictionary.glossary import has_content, origin, plain_text, split_senses, structure
from miningcat.domain.dictionary.meanings import meaning_keys, new_senses


def test_plain_gloss_is_kept():
    assert split_senses("to walk", "行") is None
    assert structure(["to walk"], "行") == ["to walk"]


def test_numbered_senses_and_translated_examples():
    item = split_senses(
        "1。only if\n2。only when \n例: 这家公司要破产了，除非业务好转。\nThe firm will go under. ", "除非"
    )
    assert [sense["text"] for sense in item["senses"]] == ["only if", "only when"]
    assert item["examples"] == [{"text": "这家公司要破产了，除非业务好转。", "translation": "The firm will go under."}]


def test_header_parts_of_speech_inline_examples_and_sub_senses():
    item = split_senses("【好】 [11] 1.連詞。容易。[例]這事～辦│～看。\n2.▲〈書〉嘆詞：\n(1)表示稱賞。[例]～！", "好")
    first, second = item["senses"]
    assert first == {
        "text": "容易。",
        "tags": ["連詞"],
        "examples": [{"text": "這事好辦"}, {"text": "好看"}],
        "subs": [],
    }
    assert second["tags"] == ["Taiwan", "書", "嘆詞"]
    assert second["subs"][0]["examples"] == [{"text": "好！"}]


def test_reading_lines_start_another_pronunciation():
    item = split_senses("1。good\nhào \n2。to be fond of ", "好")
    assert item["senses"][1] == {"reading": "hào"}


def test_meaning_keys_ignore_parentheses_and_to():
    assert meaning_keys("only if (..., or otherwise, ...)") == {"only if"}
    assert meaning_keys("to walk; to go") == {"walk", "go"}


def test_senses_already_given_are_dropped():
    seen = {"only if", "unless"}
    item = new_senses(split_senses("1。only if\n2。unless\n3。except", "除非"), seen)
    assert [sense["text"] for sense in item["senses"]] == ["except"]
    assert "except" in seen
    assert new_senses(split_senses("1。only if\n2。unless", "除非"), seen) is None


def test_structured_content_headword_line_is_removed():
    content = [
        {
            "tag": "div",
            "content": [
                {"tag": "div", "content": ["【", [{"tag": "span", "content": "除非"}], "】"]},
                {"tag": "ul", "content": [{"tag": "li", "content": "unless"}]},
            ],
        }
    ]
    [item] = structure([{"type": "structured-content", "content": content}], "除非")
    assert item["content"][0]["content"] == [{"tag": "ul", "content": [{"tag": "li", "content": "unless"}]}]


def ruby(text, reading):
    return {"tag": "ruby", "content": [text, {"tag": "rt", "content": reading}]}


# In words.hk, the headword and its reading come first, then each sense with its box of examples.
# A box has the 例句 header, then the Cantonese sentence with its jyutping, then its English translation.
def test_words_hk_examples_go_to_the_examples():
    example = {
        "tag": "li",
        "data": {"wordshk": "example"},
        "content": [
            {
                "tag": "ul",
                "content": {
                    "tag": "li",
                    "lang": "yue",
                    "content": [[ruby("你", "nei5"), ruby("好", "hou2"), ruby("。", "")]],
                },
            },
            {"tag": "ul", "content": {"tag": "li", "lang": "en", "content": ["Hi."]}},
        ],
    }
    phrase = {
        "tag": "li",
        "data": {"wordshk": "example"},
        "content": {"tag": "ul", "content": {"tag": "li", "lang": "yue", "content": "你好嗎"}},
    }
    sense = {
        "tag": "li",
        "data": {"wordshk": "sense"},
        "content": [
            {"tag": "div", "data": {"wordshk": "explanation"}, "content": "打招呼"},
            {
                "tag": "div",
                "data": {"wordshk": "examples"},
                "content": [
                    {"tag": "li", "data": {"wordshk": "example-type-header"}, "content": "例句"},
                    example,
                    phrase,
                ],
            },
        ],
    }
    content = [
        {"tag": "div", "data": {"wordshk": "headword"}, "content": ["【", ruby("你好", "nei5 hou2"), "】"]},
        {"tag": "ul", "content": [sense]},
    ]
    item, examples = structure([{"type": "structured-content", "content": content}], "你好")
    assert item["content"] == [{"tag": "ul", "content": [{**sense, "content": [sense["content"][0]]}]}]
    assert examples == {
        "type": "senses",
        "senses": [],
        "examples": [{"text": "你好。", "translation": "Hi."}, {"text": "你好嗎"}],
    }


def test_example_sentences_of_jitendex_and_kaikki():
    example = {
        "tag": "div",
        "data": {"content": "example-sentence"},
        "content": [
            {"tag": "div", "data": {"content": "example-sentence-a"}, "content": [ruby("猫", "ねこ"), "がいる。"]},
            {"tag": "div", "data": {"content": "example-sentence-b"}, "content": "There's a cat."},
        ],
    }
    item, examples = structure([{"type": "structured-content", "content": ["cat", example]}], "猫")
    assert item["content"] == ["cat"]
    assert examples["examples"] == [{"text": "猫がいる。", "translation": "There's a cat."}]
    assert structure([{"type": "structured-content", "content": ["cat"]}], "猫") == [
        {"type": "structured-content", "content": ["cat"]}
    ]


# Each words.hk sense has a Cantonese explanation and its English translation, plus the link to the entry.
def test_parts_in_different_languages_and_the_source_are_split():
    sense = {
        "tag": "li",
        "content": [
            {"tag": "ul", "content": {"tag": "li", "lang": "yue", "content": "打招呼"}},
            {"tag": "ul", "content": {"tag": "li", "lang": "en", "content": "hello"}},
        ],
    }
    link = {
        "tag": "div",
        "data": {"wordshk": "attribution"},
        "content": {"tag": "a", "href": "https://words.hk/", "content": "粵典"},
    }
    content = [{"tag": "div", "lang": "yue", "content": [{"tag": "ul", "content": [sense, " "]}, link]}]
    cantonese, english, source = structure([{"type": "structured-content", "content": content}], "你好")
    assert cantonese["lang"] == "yue" and plain_text(cantonese["content"]).strip() == "打招呼"
    assert english["lang"] == "en" and plain_text(english["content"]).strip() == "hello"
    assert source == {"type": "structured-content", "content": [link], "role": "source"}


def test_a_language_over_a_whole_entry_isnt_trusted():
    # CC-CEDICT puts a "zh" over the whole entry, its English definitions included.
    content = {"tag": "div", "lang": "zh", "content": [{"tag": "span", "lang": "zh-Hant", "content": "你好"}, "hello"]}
    assert structure([{"type": "structured-content", "content": content}], "您好") == [
        {"type": "structured-content", "content": content}
    ]


def test_an_item_that_is_only_notes_leaves_no_empty_definition():
    etymology = {"tag": "div", "data": {"content": "details-entry-Etymology"}, "content": "From Latin."}
    assert structure([{"type": "structured-content", "content": etymology}], "a") == [
        {"type": "structured-content", "content": [etymology], "role": "notes"}
    ]


def test_wrappers_emptied_of_their_notes_are_dropped():
    # The kaikki preamble holds the grammar, and without it the list of senses is the whole definition.
    preamble = {
        "tag": "div",
        "content": [
            {
                "tag": "div",
                "data": {"content": "preamble"},
                "content": [{"tag": "details", "data": {"content": "details-entry-Grammar"}, "content": "chat m"}],
            }
        ],
    }
    senses = {"tag": "ol", "content": [{"tag": "li", "content": "cat"}]}
    definition, notes = structure([{"type": "structured-content", "content": [preamble, senses]}], "chat")
    assert definition["content"] == [senses] and notes["role"] == "notes"


def test_images_and_line_breaks_stay_with_their_language():
    image = {"tag": "img", "path": "cat.png"}
    content = [
        {"tag": "div", "lang": "yue", "content": ["貓", image]},
        {"tag": "br"},
        {"tag": "div", "lang": "en", "content": "cat"},
    ]
    cantonese, english = structure([{"type": "structured-content", "content": content}], "貓")
    assert cantonese["content"] == [{"tag": "div", "lang": "yue", "content": ["貓", image]}, {"tag": "br"}]
    assert english["content"] == [{"tag": "div", "lang": "en", "content": "cat"}]


def test_a_sense_naming_another_spelling_goes_and_leaves_nothing_to_show():
    # The Japanese Wiktionary's 食べる says "the kanji spelling of たべる", with its link.
    pointer = {
        "tag": "ol",
        "data": {"content": "glosses"},
        "content": [{"tag": "li", "content": [{"tag": "div", "content": ["たべるの漢字表記。"]}]}],
    }
    link = {
        "tag": "div",
        "data": {"content": "backlink"},
        "content": [{"tag": "a", "href": "https://ja.wiktionary.org/", "content": "Wiktionary"}],
    }
    glossary = structure([{"type": "structured-content", "content": [pointer, link]}], "食べる")
    assert [item.get("role") for item in glossary] == ["source"]
    assert not has_content(glossary)
    # A real definition stays.
    eat = {"tag": "ol", "content": [{"tag": "li", "content": "食物を口に入れて噛み、飲み込む。"}]}
    assert has_content(structure([{"type": "structured-content", "content": [eat, link]}], "たべる"))
    assert has_content([["たべる", ["kanji"]]]) and has_content(["to eat"])
    assert has_content(["", "to eat"])  # Every item counts, not only the first one.


def test_origin():
    head = {
        "tag": "div",
        "data": {"class": "head"},
        "content": [{"tag": "span", "data": {"class": "origin"}, "content": "學校"}],
    }
    assert origin([{"type": "structured-content", "content": [head, "school"]}]) == "學校"
    assert origin(["school", {"type": "structured-content", "content": "school"}]) == ""
