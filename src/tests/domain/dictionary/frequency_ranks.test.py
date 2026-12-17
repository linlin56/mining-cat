import json

from miningcat.domain.dictionary.frequency_ranks import combine, ranks_from_rows


def rows(*pairs):
    return [(expression, json.dumps(data)) for expression, data in pairs]


def test_numbers_and_objects_are_ranks():
    table = ranks_from_rows(
        rows(("的", 1), ("是", {"value": 2, "displayValue": "2㋕"}), ("我", {"reading": "wo3", "frequency": 3})),
        occurrences=False,
    )
    assert table == {"的": 1, "是": 2, "我": 3}


def test_ranks_written_as_text_are_read():
    # The Sinica list writes ["了", "freq", "1"].
    table = ranks_from_rows(rows(("了", "1"), ("的", "2"), ("道", {"value": "4"}), ("?", "n/a")), occurrences=False)
    assert table == {"了": 1, "的": 2, "道": 4}


def test_occurrence_counts_are_ordered():
    table = ranks_from_rows(rows(("的", "500"), ("了", 900)), occurrences=True)
    assert table == {"了": 1, "的": 2}


def test_levels_rank_the_easiest_level_first():
    # The yomitan-jlpt-vocab lists use -5 for N5 down to -1 for N1.
    def level(number):
        return {"reading": "", "frequency": {"value": -number, "displayValue": f"N{number}"}}

    table = ranks_from_rows(
        rows(("相", level(1)), ("会う", level(5)), ("青", level(5)), ("愛", level(4))), occurrences=False
    )
    assert table == {"会う": 1, "青": 1, "愛": 3, "相": 4}


def test_combined_lists_rank_words_by_their_best_rank():
    first_ranks = {"的": 1, "是": 2, "說": 3}
    second_ranks = {"是": 1, "我": 2, "的": 3}
    # The best ranks are 的 1, 是 1, 我 2 and 說 3, and 是 (1, 2) is ahead of 的 (1, 3) in the average.
    assert combine([first_ranks, second_ranks]) == {"是": 1, "的": 2, "我": 3, "說": 4}


def test_a_single_list_is_kept():
    first_ranks = {"的": 1, "是": 5}
    assert combine([first_ranks]) is first_ranks


def test_combined_lists_share_their_words_once_respelled():
    simplified = {"的": 1, "说": 2}
    traditional = {"說": 1, "的": 2}
    spell = lambda word: word.replace("说", "說")
    # Without respelling, 说 and 說 would be two words.
    assert combine([simplified, traditional], spell) == {"的": 1, "說": 2}
