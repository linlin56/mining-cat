from datetime import date, datetime

import pytest

from miningcat.domain import achievements
from miningcat.domain.achievements import counts
from miningcat.domain.achievements.catalog import ACHIEVEMENTS, BY_KEY, CATEGORIES


def test_the_catalog_is_consistent():
    assert len(BY_KEY) == len(ACHIEVEMENTS)  # Each key is unique.
    for achievement in ACHIEVEMENTS:
        assert achievement.category in CATEGORIES
        assert list(achievement.goals) == sorted(set(achievement.goals)), achievement.key
        assert len(achievement.goals) <= len(achievements.TIERS)


@pytest.mark.parametrize(("value", "tiers"), [(0, 0), (1, 1), (99, 1), (100, 2), (20_000, 5), (10**9, 5)])
def test_tiers_reached(value, tiers):
    assert BY_KEY["cards"].reached(value) == tiers


def test_tier_text_and_points():
    miner = BY_KEY["cards"]
    assert miner.text(1) == "Make 1 card"  # Each word agrees with its goal.
    assert miner.text(2) == "Make 100 cards"
    assert BY_KEY["dictionaries"].text(1) == "Import 1 dictionary"
    assert BY_KEY["voices"].text(1) == "Hear 1 voice"
    for achievement in ACHIEVEMENTS:  # No "{singular|plural}" left unreplaced.
        for tier in range(1, len(achievement.goals) + 1):
            assert "{" not in achievement.text(tier), achievement.key
    assert miner.tier_name(3) == "Gold"
    assert miner.points(0) == 0
    assert miner.points(3) == 1 + 2 + 4


def test_rank():
    assert achievements.rank(0)["name"] == "Curious cat"
    middle = achievements.rank(70)
    assert (middle["name"], middle["floor"], middle["next"]) == ("Miner", 60, "Prospector")
    assert achievements.rank(10_000)["next"] is None


def test_counts_of_days():
    days = [date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 4)]
    assert counts.best_day(days) == 2
    assert counts.longest_run(set(days)) == 2
    assert counts.longest_run(set()) == 0


def test_best_gain_in_a_week():
    history = {date(2026, 1, 1): 100, date(2026, 1, 5): 150, date(2026, 1, 20): 160}
    assert counts.best_gain(history) == 50


def test_comeback_and_hours():
    moments = [datetime(2026, 1, 1, 3), datetime(2026, 3, 1, 12)]
    assert counts.comeback(moments)
    assert not counts.comeback(moments[:1])
    assert counts.at_hours(moments, 2, 5)
    assert not counts.at_hours(moments[1:], 2, 5)
