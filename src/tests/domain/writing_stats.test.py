from datetime import date, datetime, timedelta

from miningcat.domain.cards import writing_stats
from miningcat.domain.cards.writing_stats import KNOWN, LEARNING, NEW, SOLID, STARTED, Review

TODAY = date(2026, 12, 27)


def review(card, days_ago, button=3, minute=0, kind=1):
    moment = datetime(2026, 12, 27, 12, minute) - timedelta(days=days_ago)
    return Review(int(moment.timestamp() * 1000), card, button, kind)


def stats(words, intervals=None, reviews=(), set_aside=()):
    return writing_stats.summary(words, intervals or {}, set(set_aside), reviews, 21, TODAY)


def test_the_levels_follow_the_interval_of_a_known_word():
    assert [writing_stats.level(days, 21) for days in (0, 6, 7, 20, 21, 83, 84)] == [
        STARTED,
        STARTED,
        LEARNING,
        LEARNING,
        KNOWN,
        KNOWN,
        SOLID,
    ]


def test_without_any_review():
    result = stats({1: "電影", 2: "電話"})
    assert result["words"] == {"total": 2, "known": 0, "learning": 0, "new": 2}
    assert result["characters"] == {"total": 3, "known": 0, "learning": 0, "new": 3}
    assert result["success"] is None and result["reviewed"] == 0
    assert result["grid"][0] == {
        "character": "電",
        "level": NEW,
        "interval": 0,
        "failures": 0,
        "words": ["電影", "電話"],
    }


def test_a_character_has_the_level_of_its_best_word():
    result = stats({1: "電影", 2: "電話"}, {1: 30, 2: 2})
    levels = {entry["character"]: entry["level"] for entry in result["grid"]}
    assert levels == {"電": KNOWN, "影": KNOWN, "話": STARTED}
    assert result["words"] == {"total": 2, "known": 1, "learning": 1, "new": 0}


def test_a_card_being_learned_has_no_interval_yet():
    assert stats({1: "電"}, {1: 0}, [review(1, 0, kind=0)])["grid"][0]["level"] == STARTED


def test_a_card_forgotten_is_new_again_but_keeps_its_failures():
    entry = stats({1: "電"}, {}, [review(1, 5), review(1, 3, button=1)])["grid"][0]
    assert (entry["level"], entry["failures"]) == (NEW, 1)


def test_a_card_suspended_while_new_is_known():
    result = stats({1: "電", 2: "影"}, {2: 1}, set_aside=[1])
    assert result["words"] == {"total": 2, "known": 1, "learning": 1, "new": 0}


def test_success_counts_the_first_answer_of_each_day_after_the_first_one():
    reviews = [
        review(1, 40),  # The day the card was new says nothing.
        review(1, 35, button=1),  # This failure is too old for the success.
        review(1, 3, button=1),
        review(1, 3, button=3, minute=10),
        review(1, 0, button=3),
        review(9, 0, button=1),  # This card is not a writing card.
    ]
    result = stats({1: "電"}, {1: 1}, reviews)
    assert result["success"] == 0.5
    assert result["grid"][0]["failures"] == 2
    assert result["reviewed"] == 1
