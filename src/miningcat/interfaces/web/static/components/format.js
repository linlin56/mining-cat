// This writes the numbers and the dates of the interface.
// Days are "YYYY-MM-DD" and computed in UTC, so that no time zone shifts one.
"use strict";

window.MiningCatFormat = (() => {
  const DAY_MS = 86_400_000;
  const isoDay = (time) => new Date(time).toISOString().slice(0, 10);
  const dayMs = (iso) => Date.parse(`${iso}T00:00:00Z`);
  const dateText = (time, options) => new Date(time).toLocaleDateString(UI_LOCALE, { timeZone: "UTC", ...options });
  const longDate = (iso) => dateText(dayMs(iso), { day: "numeric", month: "short", year: "numeric" });
  const number = (value) => Math.round(value).toLocaleString(UI_LOCALE);
  const plural = (count, word) => `${count.toLocaleString(UI_LOCALE)} ${word}${count === 1 ? "" : "s"}`;

  return { DAY_MS, isoDay, dayMs, dateText, longDate, number, plural };
})();
