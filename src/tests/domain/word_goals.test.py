from dataclasses import replace
from datetime import date, timedelta

from pytest import approx

from miningcat.domain.words import goals
from miningcat.domain.words.goals import Goal, Pipeline

TODAY = date(2026, 10, 19)


def days_ago(count: int) -> date:
    return TODAY - timedelta(days=count)


def test_maturity_uses_defaults_with_few_cards():
    assert goals.maturity({1: days_ago(100)}, {1: days_ago(60)}, TODAY) == (goals.DEFAULT_LAG, goals.DEFAULT_SUCCESS, 1)


def test_maturity_from_the_cards():
    # Of 40 cards first seen 200 days ago, 30 were known 50 days later.
    first_seen = {card: days_ago(200) for card in range(40)}
    matured = {card: days_ago(150) for card in range(30)}
    # Cards seen too recently to tell whether they'll be known stay out of the success rate.
    first_seen.update({card: days_ago(10) for card in range(100, 150)})
    assert goals.maturity(first_seen, matured, TODAY) == (50, 0.75, 30)


def test_known_curve_counts_the_words():
    curve = goals.known_curve([days_ago(3), days_ago(3), days_ago(1)], {}, TODAY)
    assert list(curve.values()) == [2, 2, 3, 3] and min(curve) == days_ago(3) and max(curve) == TODAY


def test_known_curve_goes_through_the_records():
    # There are 10 words known from 10 days ago on, 30 known 6 days ago (20 forgotten since), and 12 today.
    dates = [days_ago(days) for days in range(10)]
    curve = goals.known_curve(dates, {days_ago(6): 30, days_ago(2): 14, TODAY: 12}, TODAY)
    assert curve[days_ago(6)] == 30 and curve[days_ago(2)] == 14 and curve[TODAY] == 12
    assert curve[days_ago(9)] == 8 and curve[days_ago(8)] == 15  # The curve takes the dates' shape, scaled to reach 30.
    assert [curve[days_ago(days)] for days in (5, 4, 3)] == [26, 22, 18]  # It goes straight from 30 to 14.
    # After the last record, the dates from it on are used.
    assert goals.known_curve(dates, {days_ago(2): 20}, TODAY)[TODAY] == 22


def test_known_curve_without_any_word():
    assert goals.known_curve([], {}, TODAY) == {TODAY: 0}


def test_pace():
    curve = {days_ago(day): 1000 - 10 * day for day in range(60)}
    assert goals.pace(curve, TODAY) == 10
    young = {days_ago(day): 100 - 5 * day for day in range(5)}
    assert goals.pace(young, TODAY) == 5
    assert goals.pace({TODAY: 3}, TODAY) == 0


def test_plan():
    pipeline = Pipeline(known=1000, learning=200, backlog=300, new_per_day=20, lag=30, success=0.8)
    plan = goals.plan(Goal(3000, TODAY + timedelta(days=130)), pipeline, 10.0, TODAY)
    assert plan["remaining"] == 2000 and plan["eta"] == TODAY + timedelta(days=200)
    assert plan["needed_pace"] == round(2000 / 130, 2)
    # Of 200 learning words, 0.8 become known, so 1840 must come from 2300 new cards over 130 - 30 days.
    assert plan["cards_needed"] == 2300 and plan["new_per_day"] == 23
    # There are 1800 words not in the decks yet, over 130 days.
    assert plan["mine_per_day"] == 14
    assert plan["raise_limit"] is True and plan["backlog_days"] == 15
    assert plan["deck_eta"] == TODAY + timedelta(days=30 + 115)


def test_plan_with_enough_cards_waiting():
    # There are 1000 words in learning, none of their cards seen yet.
    pipeline = Pipeline(known=100, learning=1000, backlog=1000, new_per_day=20, lag=30, success=1.0, learning_ages=())
    plan = goals.plan(Goal(500, TODAY + timedelta(days=100)), pipeline, 0.0, TODAY)
    assert plan["eta"] is None and plan["mine_per_day"] == 0 and plan["new_per_day"] == 6 and not plan["raise_limit"]


def test_plan_too_late():
    pipeline = Pipeline(known=100, learning=0, lag=30)
    plan = goals.plan(Goal(500, TODAY + timedelta(days=20)), pipeline, 5.0, TODAY)
    assert plan["too_late"] is True and plan["new_per_day"] is None
    assert plan["mine_per_day"] is None and plan["backlog_days"] is None  # This is without Anki.


def test_plan_with_enough_learning_words_close_to_the_date():
    pipeline = Pipeline(known=900, learning=200, backlog=0, lag=35, success=1.0)
    plan = goals.plan(Goal(1000, TODAY + timedelta(days=20)), pipeline, 5.0, TODAY)
    # It is too close for new cards, but none is needed, so it is neither "too late" nor "nothing to tell".
    assert not plan["reached"] and not plan["too_late"] and plan["new_per_day"] == 0 and plan["mine_per_day"] == 0


def test_known_within():
    # Of 100 cards first seen 100 days ago, 20 were known at once, 40 after 10 days, 20 after 30 days, and 20 never.
    first_seen = {card: days_ago(100) for card in range(100)}
    matured = {card: days_ago(100) for card in range(20)}
    matured.update({card: days_ago(90) for card in range(20, 60)})
    matured.update({card: days_ago(70) for card in range(60, 80)})
    shares = goals.known_within(first_seen, matured, TODAY)
    assert [shares[age] for age in (0, 9, 10, 30, -1)] == approx([0.2, 0.2, 0.6, 0.8, 0.8])
    # Another 100 cards were seen 5 days ago, none known yet, so 10% of all the cards are known at once.
    # The rest only tell that it takes more than 5 days, giving 0.1 + 0.9 x (1 - 0.5 x 0.5) instead of 80 of 200 (40%).
    first_seen.update({card: days_ago(5) for card in range(100, 200)})
    shares = goals.known_within(first_seen, matured, TODAY)
    assert shares[0] == approx(0.1) and shares[30] == approx(0.775)
    assert goals.known_within({1: days_ago(10)}, {1: days_ago(5)}, TODAY) is None  # There are too few cards.


def test_plan_counts_the_learning_words_known_by_the_date():
    in_days = lambda days: TODAY + timedelta(days=days)
    # Half of the new cards are known within 10 days, and all of them within 20.
    within = (0.0,) * 10 + (0.5,) * 10 + (1.0,)
    pipeline = Pipeline(
        known=1000,
        learning=300,
        backlog=0,
        new_per_day=10,
        lag=10,
        success=1.0,
        learning_ages=(0,) * 100 + (15,) * 100 + (100,) * 100,
        known_within=within,
        seen_per_day=12.0,
    )
    plan = goals.plan(Goal(1200, in_days(10)), pipeline, 5.0, TODAY)
    # In 10 days, the cards seen today reach 10 days (half known) and those seen 15 days ago reach 25 (all known).
    # The cards seen 100 days ago and not known yet never will be, since all the others were by then.
    assert (plan["learning"], plan["learning_later"]) == (150, 50) and plan["seen_per_day"] == 12
    assert plan["too_late"] is True  # A new card seen from tomorrow on can't be known within 9 days.
    plan = goals.plan(Goal(1400, in_days(30)), pipeline, 5.0, TODAY)
    # There are 200 words in learning, and 200 more must come from new cards.
    # A new card a day for 30 days gives 10 x 0 + 10 x 0.5 + 10 x 1 = 15 words over 20 days, since the last 10 days' cards come too late.
    assert plan["learning"] == 200 and plan["cards_needed"] == 267 and plan["new_per_day"] == 14
    # With the decks as they are (10 new cards a day), there are 400 words on day 35.
    assert plan["deck_eta"] == in_days(35)
    points = goals.forecast(pipeline, TODAY, 30)
    assert points[0] == (TODAY, 1000) and points[30][1] == 1000 + 200 + 10 * 15
    # With only 125 new cards in the decks, there are 12 days of 10 then 5, all seen by day 13.
    capped = goals.forecast(pipeline, TODAY, 40, [(125, 10)])
    assert capped[:14] == goals.forecast(pipeline, TODAY, 13)
    # On day 40, the 12 whole days' cards are 28 to 39 days old and the last 5 are 27 days old, so all are known.
    assert capped[40][1] == approx(1000 + 200 + 125)
    end = goals.deck_end(replace(pipeline, backlog=125), TODAY, 365)
    # The last ones then take 20 days to be known, all of them from 20 days on.
    assert end["seen"] == in_days(13) and end["day"] == in_days(33) and end["complete"] is True
    assert end["points"] == goals.forecast(pipeline, TODAY, 33, [(125, 10)])
    cut = goals.deck_end(replace(pipeline, backlog=125), TODAY, 20)
    assert cut["day"] == in_days(20) and cut["complete"] is False
    assert goals.deck_end(pipeline, TODAY, 365) is None  # No new card is waiting.
    # Then 30 suspended cards at 3 a day are seen from day 14 to day 23.
    both = goals.deck_end(pipeline, TODAY, 365, [(125, 10), (30, 3)])
    assert both["seen"] == in_days(23) and both["day"] == in_days(43)
    assert both["points"][:14] == end["points"][:14]  # It is the same until the last of the others is seen.
    assert both["points"][43][1] == approx(1000 + 200 + 125 + 30)
    assert goals.deck_end(pipeline, TODAY, 365, [(125, 10), (30, 0)])["seen"] == in_days(13)  # These are never seen.


def test_plan_reached():
    plan = goals.plan(Goal(500, TODAY + timedelta(days=20)), Pipeline(known=600, learning=0), 5.0, TODAY)
    assert plan["reached"] is True and plan["remaining"] == 0 and plan["cards_needed"] is None


def test_combine_takes_the_most_demanding_goal():
    pipeline = Pipeline(known=100, learning=500, backlog=50, new_per_day=20, lag=30, success=1.0)
    near = goals.plan(Goal(400, TODAY + timedelta(days=40)), pipeline, 5.0, TODAY)
    far = goals.plan(Goal(3100, TODAY + timedelta(days=130)), pipeline, 5.0, TODAY)
    # The learning words are enough for the nearest goal, but not for the farthest one.
    assert near["new_per_day"] == 0 and near["mine_per_day"] == 0
    needs = goals.combine([near, far])
    assert needs["new_per_day"] == far["new_per_day"] == 25 and needs["new_for"] == 1
    assert (
        needs["mine_per_day"] == far["mine_per_day"] == 20 and needs["mine_for"] == 1
    )  # That is 2500 words in 130 days.
    assert needs["needed_pace"] == far["needed_pace"] and needs["pace_for"] == 1 and needs["raise_limit"] is True


def test_combine_without_counts():
    pipeline = Pipeline(known=100, learning=0, lag=30)
    needs = goals.combine(
        [goals.plan(Goal(500, TODAY + timedelta(days=20)), pipeline, 5.0, TODAY)]
    )  # This goal is too late.
    assert needs["new_per_day"] is None and needs["new_for"] is None and needs["mine_per_day"] is None
    assert needs["too_late"] == [0] and needs["needed_pace"] == 20  # That is 400 words in 20 days.


def test_combine_leaves_out_the_goals_too_late():
    pipeline = Pipeline(known=100, learning=1000, backlog=1000, new_per_day=20, lag=30, success=1.0, learning_ages=())
    near = goals.plan(Goal(150, TODAY + timedelta(days=10)), pipeline, 5.0, TODAY)
    far = goals.plan(Goal(500, TODAY + timedelta(days=100)), pipeline, 5.0, TODAY)
    needs = goals.combine([near, far])
    # Enough cards wait for the far goal, but none can be known in time for the near one, so it is not "enough for all".
    assert needs["mine_per_day"] == 0 and needs["mine_for"] == 1 and needs["too_late"] == [0]
    # Words marked known by hand can still get there, so the near goal's higher pace counts.
    assert needs["needed_pace"] == near["needed_pace"] == 5 and needs["pace_for"] == 0


def test_needed_steps():
    in_days = lambda days: TODAY + timedelta(days=days)
    # The near goal is under the line to the far one, so it is reached on the way.
    targets = [Goal(400, in_days(40)), Goal(3100, in_days(130))]
    steps = goals.needed_steps(100, targets, TODAY)
    assert steps == [(TODAY, 100, None), (in_days(130), 3100, 1)]
    # Its first slope is the pace combine() tells.
    plans = [goals.plan(target, Pipeline(known=100, learning=0), 5.0, TODAY) for target in targets]
    assert goals.combine(plans)["needed_pace"] == round(3000 / 130, 2)
    # A steep near goal comes first, then the far one, and a goal already known isn't on the way.
    steps = goals.needed_steps(100, [Goal(90, in_days(10)), Goal(1000, in_days(20)), Goal(1500, in_days(130))], TODAY)
    assert [index for _, _, index in steps] == [None, 1, 2]


def goal(words: int, by: date, created: date = days_ago(60), **settled) -> dict:
    return {"id": 1, "words": words, "by": by.isoformat(), "created": created.isoformat(), **settled}


def test_settle_reached():
    curve = {days_ago(day): 100 - day for day in range(20)}  # There were 81 known words 19 days ago and 100 today.
    settled = goals.settle(goal(90, TODAY + timedelta(days=10)), curve, TODAY)
    assert settled["reached_on"] == days_ago(10).isoformat() and goals.status(settled) == goals.REACHED
    # A goal reached once stays reached.
    assert goals.settle(settled, {TODAY: 0}, TODAY) == settled


def test_settle_missed():
    curve = {days_ago(day): 100 - day for day in range(20)}
    settled = goals.settle(goal(500, days_ago(5)), curve, TODAY)
    assert settled["missed_known"] == 95 and goals.status(settled) == goals.MISSED
    # Known words reached after the goal's date don't count.
    assert goals.settle(goal(99, days_ago(5)), curve, TODAY)["missed_known"] == 95


def test_settle_active():
    curve = {days_ago(day): 100 - day for day in range(20)}
    assert goals.status(goals.settle(goal(500, TODAY), curve, TODAY)) == goals.ACTIVE
    # Known words before the goal was set don't reach it.
    assert (
        goals.status(goals.settle(goal(90, TODAY + timedelta(days=5), created=TODAY), {**curve, TODAY: 85}, TODAY))
        == goals.ACTIVE
    )


def test_active_goals():
    goals_ = [
        goal(500, TODAY + timedelta(days=90)),
        goal(300, TODAY + timedelta(days=30)),
        goal(200, days_ago(3), reached_on=days_ago(5).isoformat()),
    ]
    assert goals.active(goals_[2:]) == []
    assert [active_goal["words"] for active_goal in goals.active(goals_)] == [300, 500]
