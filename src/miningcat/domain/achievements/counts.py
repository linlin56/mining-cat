"""Counts of achievements computed from dates: the best day, the longest run of days, the best week."""

import itertools
from collections import Counter
from datetime import date, datetime, timedelta

ONE_DAY = timedelta(days=1)


def best_day(days: list[date]) -> int:
    """The most things done on a single day, each thing given by its day."""
    return max(Counter(days).values(), default=0)


def longest_run(days: set[date]) -> int:
    """The most days in a row of a set of days."""
    longest = 0
    for day in days:
        if day - ONE_DAY in days:
            continue  # Only the first day of a run counts it.
        length = 1
        while day + length * ONE_DAY in days:
            length += 1
        longest = max(longest, length)
    return longest


def best_gain(history: dict[date, int], window: int = 7) -> int:
    """The most a count grew over `window` days, from its history of {day: count} (days missing keep the count
    before them)."""
    if not history:
        return 0
    days = sorted(history)
    best = 0
    for end in days:
        start = end - window * ONE_DAY
        before = [day for day in days if day <= start]
        base = history[before[-1]] if before else history[days[0]]
        best = max(best, history[end] - base)
    return best


def full_year(days: set[date]) -> bool:
    """Whether some calendar year has every one of its days in `days`."""
    for year in {day.year for day in days}:
        first, last = date(year, 1, 1), date(year, 12, 31)
        if all(first + offset * ONE_DAY in days for offset in range((last - first).days + 1)):
            return True
    return False


def comeback(moments: list[datetime], gap_days: int = 30) -> bool:
    """Whether something was done again after `gap_days` days or more without it."""
    ordered = sorted(moments)
    return any(later - earlier >= timedelta(days=gap_days) for earlier, later in itertools.pairwise(ordered))


def at_hours(moments: list[datetime], start: int, end: int) -> bool:
    """Whether something was done between `start` o'clock and `end` o'clock (local time)."""
    return any(start <= moment.hour < end for moment in moments)
