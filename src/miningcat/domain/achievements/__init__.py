"""Achievements: goals reached by counting what the user did (cards made, words known, books read…), each in up to
five tiers, Bronze to Diamond. Their points add up to the user's rank. The counts themselves (the metrics) are measured
by application/achievements.py; this only says what each count unlocks."""

import re
from dataclasses import dataclass

TIERS = ("Bronze", "Silver", "Gold", "Platinum", "Diamond")
# Each tier is worth twice the one before it, so the last tiers weigh most in the rank.
TIER_POINTS = (1, 2, 4, 8, 16)
# An achievement with a single goal (set something up, a secret…) has no tier and is worth this.
SINGLE_POINTS = 2
# A word agreeing with the goal in a description: "{singular|plural}" (see Achievement.description).
_FORMS = re.compile(r"\{([^{}|]*)\|([^{}|]*)\}")

# The user's rank, from the points of every tier unlocked: (points needed, name).
RANKS = (
    (0, "Curious cat"),
    (15, "Apprentice"),
    (60, "Miner"),
    (180, "Prospector"),
    (450, "Master miner"),
    (900, "Legend"),
)


@dataclass(frozen=True)
class Achievement:
    key: str
    category: str
    title: str
    # This says what to do for a goal, "{n}" being replaced by the goal and "{singular|plural}" by the form agreeing.
    # For instance, "Make {n} card{|s}" gives "Make 1 card" or "Make 100 cards".
    description: str
    # This names the count it follows, measured by application/achievements.py.
    metric: str
    # These are the goals of each tier, in increasing order; a single one makes an achievement without tiers.
    goals: tuple[int, ...] = (1,)
    icon: str = "trophy"
    # A secret achievement shows only once it's unlocked.
    secret: bool = False

    @property
    def tiered(self) -> bool:
        return len(self.goals) > 1

    def reached(self, value: int) -> int:
        """How many tiers a count unlocks (0 before the first goal)."""
        return sum(1 for goal in self.goals if value >= goal)

    def text(self, tier: int) -> str:
        """What to do for a tier (from 1), its goal written out and each "{singular|plural}" agreed with it."""
        goal = self.goals[min(tier, len(self.goals)) - 1]
        text = _FORMS.sub(lambda match: match[1] if goal == 1 else match[2], self.description)
        return text.replace("{n}", f"{goal:,}")

    def tier_name(self, tier: int) -> str:
        return TIERS[tier - 1] if self.tiered else ""

    def points(self, tiers: int) -> int:
        """The points of the first `tiers` tiers."""
        return sum(TIER_POINTS[:tiers]) if self.tiered else SINGLE_POINTS * min(tiers, 1)


def rank(points: int) -> dict:
    """The rank of a number of points: {"name", "points", "next": the next rank's name or None, "next_points"}."""
    index = max(position for position, (needed, _name) in enumerate(RANKS) if points >= needed)
    following = RANKS[index + 1] if index + 1 < len(RANKS) else None
    return {
        "name": RANKS[index][1],
        "level": index + 1,
        "points": points,
        "floor": RANKS[index][0],
        "next": following[1] if following else None,
        "next_points": following[0] if following else None,
    }
