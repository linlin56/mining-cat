// The home page shows the words known each of the last 7 days.
"use strict";

window.MiningCatWeek = (() => {
  const { $, translate } = MiningCatHome;
  const { DAY_MS, isoDay, dayMs, dateText, longDate, number } = MiningCatFormat;
  const DAYS = 7;

  // The known words are kept for every day, and a word forgotten since doesn't count below zero.
  function newWords(goals) {
    const known = new Map(goals.history);
    const today = dayMs(goals.today);
    return Array.from({ length: DAYS }, (_, index) => {
      const time = today - (DAYS - 1 - index) * DAY_MS;
      const day = isoDay(time);
      return { day, count: Math.max(0, (known.get(day) ?? 0) - (known.get(isoDay(time - DAY_MS)) ?? 0)) };
    });
  }

  function show(goals) {
    const days = newWords(goals);
    MiningCatCharts.columns(
      $("week-columns"),
      days.map(({ day, count }) => ({
        label: dateText(dayMs(day), { weekday: "short" }),
        value: count,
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
