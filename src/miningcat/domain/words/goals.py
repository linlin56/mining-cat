"""Vocabulary goals: "I want to know N words by a date". When it will happen at the current pace, how many new cards a
day it takes, and how many cards to mine a day to always have enough new cards waiting in Anki.

A card shown for the first time today only becomes known (mature) days or weeks later, and some never do. With Anki,
the plan counts with the user's own share of new cards known within each number of days (`known_within`, read from
their review log): some are known at once (a word already known, answered Easy), most after weeks. Without it, with a
usual delay (`lag`) and share of the cards that become known (`success`)."""

import math
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise
from statistics import median

# Without enough of the user's own cards, a usual delay before a card is mature and a usual success share are used.
# A card usually reaches the 21 days of interval of a mature card after a few weeks of reviews.
DEFAULT_LAG = 35
DEFAULT_SUCCESS = 0.85
# The fewest cards from which the user's own lag and success are used.
MIN_SAMPLE = 20
# The current pace counts the words that became known in the last PACE_DAYS days.
PACE_DAYS = 30
# A card first seen less than this many days ago may still become known, so the success rate leaves it out.
SUCCESS_MARGIN = 30
# The success rate is measured on the cards first seen in the last year.
SUCCESS_WINDOW = 365
# The decks' forecast goes on until the last cards seen are known as much as that share of the ones that ever will be.
SETTLED = 0.98


@dataclass(frozen=True)
class Goal:
    words: int
    by: date


@dataclass(frozen=True)
class Pipeline:
    """Where the user's words stand. `backlog`, `new_per_day`, `learning_ages` and `seen_per_day` are None when Anki
    doesn't tell them, `known_within` when there are too few cards to measure it."""

    known: int
    # Words in learning have cards seen or still new, and without Anki they all count since their timing is unknown.
    learning: int
    backlog: int | None = None  # New cards not seen yet are in Anki, or made in MiningCat and not sent yet.
    new_per_day: int | None = None  # This is the decks' limit of new cards a day.
    # A word whose cards are all new is in the backlog, so only the words whose cards were seen have an age.
    learning_ages: tuple[int, ...] | None = None
    # Each item is the share of new cards known within that many days of their first review, the last for any later day.
    known_within: tuple[float, ...] | None = None
    seen_per_day: float | None = None  # This counts the new cards first seen a day over the last PACE_DAYS days.
    lag: int = DEFAULT_LAG
    success: float = DEFAULT_SUCCESS


def maturity(first_seen: dict[int, date], matured: dict[int, date], today: date) -> tuple[int, float, int]:
    """(lag, success, sample) from the cards' first review day and the day they became known (cards never known
    aren't in `matured`). The defaults when there are too few cards."""
    delays = [(matured[card] - first).days for card, first in first_seen.items() if card in matured]
    lag = round(median(delays)) if len(delays) >= MIN_SAMPLE else DEFAULT_LAG
    # The cards that had the time to become known: first seen in the last year, but at least lag + a margin ago.
    oldest, newest = today - timedelta(days=SUCCESS_WINDOW), today - timedelta(days=lag + SUCCESS_MARGIN)
    cohort = [card for card, first in first_seen.items() if oldest <= first <= newest]
    success = sum(card in matured for card in cohort) / len(cohort) if len(cohort) >= MIN_SAMPLE else DEFAULT_SUCCESS
    return max(1, lag), max(0.05, success), len(delays)


def known_within(first_seen: dict[int, date], matured: dict[int, date], today: date) -> tuple[float, ...] | None:
    """[k]: the share of the new cards known within k days of their first review, from the cards first seen in the
    last year (None with too few cards known). A card not known yet only tells that it takes it more than its age: the
    shares are made like a survival curve (Kaplan-Meier), so that the recent cards, many not known yet, don't make it
    look slower or faster than it is. It stops where too few cards are old enough to tell more."""
    oldest = today - timedelta(days=SUCCESS_WINDOW)
    # Both counters are by days after the first review, for the cards known and the cards leaving the count.
    known, leaving = Counter(), Counter()
    at_risk = 0
    for card, first in first_seen.items():
        if first < oldest:
            continue
        at_risk += 1
        days = (matured[card] - first).days if card in matured else (today - first).days
        leaving[days] += 1
        if card in matured:
            known[days] += 1
    if sum(known.values()) < MIN_SAMPLE:
        return None
    shares, unknown = [], 1.0
    for days in range(max(leaving) + 1):
        if at_risk < MIN_SAMPLE:
            break
        unknown *= 1 - known[days] / at_risk
        shares.append(1 - unknown)
        at_risk -= leaving[days]
    return tuple(shares)


def known_curve(dates: list[date], snapshots: dict[date, int], today: date) -> dict[date, int]:
    """The number of known words at the end of each day, from the day each known word became known (`dates`, one per
    word known today) and the counts recorded on some days (`snapshots`, exact). The dates miss the words known then
    and forgotten since: so that the curve doesn't jump at each record, it goes through the records, straight from
    one to the next, the dates giving its shape before the first record (scaled to reach it) and after the last one
    (from it on)."""
    first = min([*dates, *snapshots], default=today)
    per_day: dict[date, int] = {}
    for day in dates:
        per_day[day] = per_day.get(day, 0) + 1
    rebuilt, total, day = {}, 0, first
    while day <= today:
        total += per_day.get(day, 0)
        rebuilt[day] = total
        day += timedelta(days=1)
    records = sorted((day, known) for day, known in snapshots.items() if first <= day <= today)
    if not records:
        return rebuilt
    (first_record, first_known), (last_record, last_known) = records[0], records[-1]
    curve = {}
    for day, count in rebuilt.items():
        if day <= first_record:
            reference = rebuilt[first_record]
            curve[day] = round(count * first_known / reference) if reference else 0
        elif day >= last_record:
            curve[day] = max(0, last_known + count - rebuilt[last_record])
    for (start, start_known), (end, end_known) in pairwise(records):
        span = (end - start).days
        for offset in range(1, span):
            curve[start + timedelta(days=offset)] = round(start_known + (end_known - start_known) * offset / span)
    curve.update(records)
    return dict(sorted(curve.items()))


def pace(curve: dict[date, int], today: date, days: int = PACE_DAYS) -> float:
    """Words known per day over the last `days` days (or since the first day of the curve, when it's younger)."""
    if not curve:
        return 0.0
    start = max(min(curve), today - timedelta(days=days))
    span = (today - start).days
    if span <= 0:
        return 0.0
    return max(0.0, (curve.get(today, curve[max(curve)]) - curve[start]) / span)


def _after(today: date, days: float) -> date | None:
    return today + timedelta(days=math.ceil(days)) if days < 36_500 else None


def _known_within(pipeline: Pipeline, days: int) -> float:
    """The share of new cards known within `days` days of their first review."""
    if days < 0:
        return 0.0
    if pipeline.known_within is None:
        return pipeline.success if days >= pipeline.lag else 0.0
    return pipeline.known_within[min(days, len(pipeline.known_within) - 1)]


def _learning_known(pipeline: Pipeline, days: int) -> float:
    """The words in learning that should be known in `days` days: each one, from how long ago it was first seen
    (one seen long ago and not known yet is a hard one: it has less of a chance). Without Anki, all of them."""
    if pipeline.learning_ages is None:
        return pipeline.success * pipeline.learning
    total = 0.0
    for age, count in Counter(pipeline.learning_ages).items():
        known_by_now = _known_within(pipeline, age)
        if known_by_now < 1:
            total += count * (_known_within(pipeline, age + days) - known_by_now) / (1 - known_by_now)
    return total


def _new_known(pipeline: Pipeline, days: int) -> float:
    """The words known in `days` days for each new card a day seen from tomorrow on."""
    return sum(_known_within(pipeline, day) for day in range(days))


def _runs(phases: list[tuple[int, int]]) -> list[tuple[int, int, int]]:
    """The days new cards are seen, from tomorrow (day 1) on: (first day, days, cards a day), from `phases`, each (new cards, seen a day) seen after the previous ones.
    A phase that can't be seen (no new card a day) ends them."""
    runs, day = [], 1
    for cards, per_day in phases:
        if per_day <= 0:
            break
        full, rest = divmod(cards, per_day)
        if full:
            runs.append((day, full, per_day))
            day += full
        if rest:
            runs.append((day, 1, rest))
            day += 1
    return runs


def forecast(
    pipeline: Pipeline, today: date, days: int, phases: list[tuple[int, int]] | None = None
) -> list[tuple[date, float]] | None:
    """The words that should be known each day of the next `days`, with the words in learning and the new cards (None without Anki).
    Without `phases`, the decks' limit of new cards a day keeps coming, as if the user kept mining.
    With them, only their cards are seen: each phase (new cards, seen a day) after the previous one."""
    if pipeline.learning_ages is None or pipeline.new_per_day is None:
        return None
    runs = [(1, days, pipeline.new_per_day)] if phases is None else _runs(phases)
    # Each item of seen sums the share of a day's new cards known within each number of days before its index.
    seen = [0.0]
    for age in range(days + 1):
        seen.append(seen[-1] + _known_within(pipeline, age))
    points = []
    for day in range(days + 1):
        # Each run of days (first, length, cards a day) counts its cards seen by now, each day's known from its age.
        new = sum(
            cards * (seen[day - first + 1] - seen[max(0, day - first - length + 1)])
            for first, length, cards in runs
            if day >= first
        )
        points.append((today + timedelta(days=day), pipeline.known + _learning_known(pipeline, day) + new))
    return points


def deck_end(
    pipeline: Pipeline, today: date, max_days: int, phases: list[tuple[int, int]] | None = None
) -> dict | None:
    """When all the new cards waiting in the decks are seen at the decks' limit a day (or the cards of `phases`, see forecast()), then known about as much as they ever will be (SETTLED, from the user's share of cards known within each number of days).
    {seen: the day the last one is seen, day: the day they're known, points: the forecast() until then, complete: False when it goes past `max_days` from today, cut there}.
    None without Anki, or without new cards or a limit to see them."""
    if pipeline.learning_ages is None or pipeline.new_per_day is None:
        return None
    phases = [(pipeline.backlog or 0, pipeline.new_per_day)] if phases is None else phases
    runs = _runs(phases)
    if not runs:
        return None
    first, length, _ = runs[-1]
    seen = today + timedelta(days=first + length - 1)
    final = _known_within(pipeline, 36_500)
    settled = next(day for day in range(36_500) if _known_within(pipeline, day) >= SETTLED * final - 1e-9)
    days = (seen - today).days + settled
    complete = days <= max_days
    days = min(days, max_days)
    return {
        "seen": seen,
        "day": today + timedelta(days=days),
        "points": forecast(pipeline, today, days, phases),
        "complete": complete,
    }


def _deck_eta(remaining: int, pipeline: Pipeline, today: date) -> date | None:
    """The day `remaining` more words are known with the words in learning and the decks' limit of new cards a day."""
    new = 0.0
    for day in range(36_500):
        # The small margin keeps a rounding error from missing the day.
        if _learning_known(pipeline, day) + pipeline.new_per_day * new >= remaining - 1e-9:
            return today + timedelta(days=day)
        new += _known_within(pipeline, day)
    return None


def plan(goal: Goal, pipeline: Pipeline, current_pace: float, today: date) -> dict:
    """What it takes to know `goal.words` words by `goal.by`. Counts are rounded up: a card can't be split."""
    remaining = max(0, goal.words - pipeline.known)
    days_left = (goal.by - today).days
    # Some words in learning should be known by the goal's date, and the others later.
    learning = _learning_known(pipeline, days_left)
    eventually = _learning_known(pipeline, 36_500)
    result = {
        "remaining": remaining,
        "days_left": days_left,
        "reached": remaining == 0,
        "pace": round(current_pace, 2),
        "needed_pace": round(remaining / days_left, 2) if days_left > 0 else None,
        "eta": None,
        "lag": pipeline.lag,
        "success": round(pipeline.success, 2),
        "learning": round(learning),
        "learning_later": round(eventually - learning),
        "cards_needed": None,
        "new_per_day": None,
        "mine_per_day": None,
        "too_late": False,
        "backlog": pipeline.backlog,
        "deck_new_per_day": pipeline.new_per_day,
        "backlog_days": None,
        "deck_eta": None,
        "seen_per_day": None if pipeline.seen_per_day is None else round(pipeline.seen_per_day, 1),
        "raise_limit": False,
    }
    if remaining == 0:
        return result
    if pipeline.backlog is not None:
        # The cards to make are the goal's words not in the decks yet, spread over the days left.
        # Seeing them in time depends on the new cards a day, not on mining.
        result["mine_per_day"] = math.ceil(max(0, goal.words - pipeline.known - pipeline.learning) / max(1, days_left))
    if current_pace > 0:
        result["eta"] = _after(today, remaining / current_pace)
    if pipeline.new_per_day:
        result["deck_eta"] = _deck_eta(remaining, pipeline, today)
        if pipeline.backlog is not None:
            result["backlog_days"] = math.floor(pipeline.backlog / pipeline.new_per_day)
    # New cards make up for what the learning words do not reach in time.
    # Each new card a day from tomorrow on gives that many words by the goal's date.
    missing = remaining - learning
    if missing <= 0:
        # The learning words are enough, so no new card needs to be seen.
        result.update(cards_needed=0, new_per_day=0)
        return result
    per_card = _new_known(pipeline, days_left)
    if per_card <= 0:
        # A new card seen from tomorrow on cannot be known by then.
        result["too_late"] = True
        return result
    # Only the days whose new cards can be known by the goal's date share the cards to see.
    useful = sum(_known_within(pipeline, day) > 0 for day in range(days_left))
    cards = math.ceil(missing * useful / per_card - 1e-9)
    new_per_day = math.ceil(cards / useful)
    result.update(cards_needed=cards, new_per_day=new_per_day)
    result["raise_limit"] = bool(pipeline.new_per_day is not None and new_per_day > pipeline.new_per_day)
    return result


def combine(plans: list[dict]) -> dict:
    """What it takes to reach all the active goals (`plans`, one per goal, by date): each count a day is the highest
    of the goals' (a count kept every day from today that reaches one goal reaches those that need less a day), with
    the goal it's for (its index in `plans`). Each count is None when no goal tells it: reached, too late, or without
    Anki. The goals
    too late for new cards to be known by their date (`too_late`, indexes) aren't in the counts of cards, but are in
    the pace of known words: words marked known by hand can still get there."""

    def highest(key: str, cards: bool) -> tuple[float | None, int | None]:
        known = [
            (plan[key], index)
            for index, plan in enumerate(plans)
            if plan[key] is not None and not (cards and plan["too_late"])
        ]
        # On a tie, the farthest goal wins because it takes the longest.
        return max(known) if known else (None, None)

    new_per_day, new_for = highest("new_per_day", cards=True)
    mine_per_day, mine_for = highest("mine_per_day", cards=True)
    needed_pace, pace_for = highest("needed_pace", cards=False)
    deck = plans[0]["deck_new_per_day"] if plans else None  # Every goal has the same deck limit.
    return {
        "new_per_day": new_per_day,
        "new_for": new_for,
        "mine_per_day": mine_per_day,
        "mine_for": mine_for,
        "needed_pace": needed_pace,
        "pace_for": pace_for,
        "too_late": [index for index, plan in enumerate(plans) if plan["too_late"]],
        "raise_limit": bool(deck is not None and new_per_day is not None and new_per_day > deck),
    }


def needed_steps(known: int, goals: list[Goal], today: date) -> list[tuple[date, int, int | None]]:
    """The pace it takes to reach all the goals (by date), as points (day, words, index of the goal in `goals`) from
    today's known words: the steepest goal from today, then the steepest one from there, and so on. The goals under it
    are reached on the way. Its first slope is the highest needed pace of the goals (combine())."""
    steps: list[tuple[date, int, int | None]] = [(today, known, None)]
    rest = [(goal.by, goal.words, index) for index, goal in enumerate(goals) if goal.by > today and goal.words > known]
    while rest:
        day, words = steps[-1][:2]
        slope = lambda step: (step[1] - words) / (step[0] - day).days  # noqa: B023 (only used in this iteration)
        step = max(rest, key=lambda step: (slope(step), step[0]))  # On a tie, the farthest goal wins.
        if slope(step) <= 0:
            break
        steps.append(step)
        rest = [later for later in rest if later[0] > step[0]]
    return steps


# A goal stays reached or missed for good, so that it is kept as the history of the user's goals.
ACTIVE, REACHED, MISSED = "active", "reached", "missed"


def status(goal: dict) -> str:
    if goal.get("reached_on"):
        return REACHED
    return MISSED if goal.get("missed_known") is not None else ACTIVE


def settle(goal: dict, curve: dict[date, int], today: date) -> dict:
    """The goal, reached on the first day from its creation to its date with enough known words, or missed once its
    date has passed (with the words known that day). Unchanged when it was already settled or is still going."""
    if status(goal) != ACTIVE:
        return goal
    created, by = date.fromisoformat(goal["created"]), date.fromisoformat(goal["by"])
    days = sorted(curve)
    reached = next((day for day in days if created <= day <= by and curve[day] >= goal["words"]), None)
    if reached is not None:
        return {**goal, "reached_on": reached.isoformat()}
    if by < today:
        before = [curve[day] for day in days if day <= by]
        return {**goal, "missed_known": before[-1] if before else 0}
    return goal


def active(goals: list[dict]) -> list[dict]:
    """The goals still to come, the nearest first."""
    return sorted((goal for goal in goals if status(goal) == ACTIVE), key=lambda goal: (goal["by"], goal["words"]))
