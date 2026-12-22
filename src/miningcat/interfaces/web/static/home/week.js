// The home page shows the words known each of the last 7 days.
"use strict";

window.MiningCatWeek = (() => {
  const { $, translate } = MiningCatHome;
  const { DAY_MS, isoDay, dayMs, dateText, longDate, number } = MiningCatFormat;
  const DAYS = 7;
  const USUAL_DAYS = 30;

  // The known words are kept for every day, and a word forgotten since doesn't count below zero.
  function newWords(goals, days = DAYS) {
    const known = new Map(goals.history);
    const today = dayMs(goals.today);
    return Array.from({ length: days }, (_, index) => {
      const time = today - (days - 1 - index) * DAY_MS;
      const day = isoDay(time);
      return { day, count: Math.max(0, (known.get(day) ?? 0) - (known.get(isoDay(time - DAY_MS)) ?? 0)) };
    });
  }

  // This is the median of the last 30 days with new words, so that one exceptional day doesn't raise the bar.
  // Today is left out, since it isn't over.
  // So is the first day of the history, whose words may have been known for long.
  function usualDay(goals) {
    const counts = newWords(goals, USUAL_DAYS + 1)
      .slice(0, -1)
      .filter(({ day }) => day > goals.history[0][0])
      .map(({ count }) => count)
      .filter((count) => count > 0)
      .sort((left, right) => left - right);
    if (!counts.length) return null;
    const middle = Math.floor(counts.length / 2);
    return counts.length % 2 ? counts[middle] : (counts[middle - 1] + counts[middle]) / 2;
  }

  // A day is compared with the user's own pace, and any new word is good when there is no pace yet.
  function moodOf(count, usual) {
    if (!count) return "asleep";
    if (usual === null) return "good";
    if (count < usual / 2) return "meh";
    return count >= usual * 1.5 ? "great" : "good";
  }

  function show(goals) {
    const days = newWords(goals);
    const usual = usualDay(goals);
    MiningCatCharts.jellies(
      $("week-columns"),
      days.map(({ day, count }) => ({
        label: dateText(dayMs(day), { weekday: "short" }),
        value: count,
        mood: moodOf(count, usual),
        title: translate("home_week.day_title", {
          date: longDate(day),
          count: number(count),
          s: count === 1 ? "" : "s",
        }),
      })),
    );
    $("week").hidden = false;
  }

  const total = (goals) => newWords(goals).reduce((sum, { count }) => sum + count, 0);

  return { show, total };
})();
