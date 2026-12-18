// The home page shows today's Anki reviews in a ring, the streak, and the heatmap of a year.
"use strict";

window.MiningCatReviews = (() => {
  const { $, api } = MiningCatHome;
  const { number, plural } = MiningCatFormat;
  const { element, ring, heatmap } = MiningCatCharts;

  let shown = null; // This keeps the last reviews read ({today, days...}).
  let shownYear = null; // This is the year of the heatmap.

  // This is the sentence next to the ring, in bold.
  function stateText(reviews) {
    switch (reviews.state) {
      case "not_started":
        return "Not started yet";
      case "in_progress":
        return `${number(reviews.reviewed)} done`;
      case "done":
        return `All done, ${plural(reviews.reviewed, "card")}`;
      default:
        return "Nothing to review";
    }
  }

  function streakText(reviews) {
    if (!reviews.streak) return reviews.longest ? "No streak right now" : "Review today to start a streak";
    return `${plural(reviews.streak, "day")} in a row`;
  }

  function showToday(reviews) {
    const total = reviews.reviewed + reviews.due;
    ring($("reviews-ring"), {
      share: total ? reviews.reviewed / total : 0,
      value: number(reviews.due),
      label: reviews.due === 1 ? "card left" : "cards left",
    });
    const longest = reviews.longest > reviews.streak ? `Longest: ${plural(reviews.longest, "day")}` : "";
    $("reviews-state").replaceChildren(
      element("strong", "d-block fw-semibold", stateText(reviews)),
      element("span", "d-block text-body-secondary", streakText(reviews)),
      ...(longest ? [element("span", "d-block small text-body-secondary", longest)] : []),
    );
  }

  // The heatmap of a year goes back as far as there are reviews, and up to this year.
  function showYear(year) {
    const thisYear = Number(shown.today.slice(0, 4));
    shownYear = year;
    $("reviews-history-title").textContent = `Reviews in ${year}`;
    heatmap($("reviews-heatmap"), { days: shown.days, today: shown.today, year });
    $("reviews-year-prev").disabled = !Object.keys(shown.days).some((day) => day < `${year}-01-01`);
    $("reviews-year-current").disabled = year === thisYear;
    $("reviews-year-next").disabled = year >= thisYear;
  }

  // Without reviews to show, a sentence tells how to get them.
  function showNotice(text) {
    $("reviews-notice").textContent = text;
    $("reviews-notice").hidden = false;
    $("reviews-today").hidden = true;
    $("reviews-history").hidden = true;
  }

  async function load() {
    const { study } = MiningCatHome;
    let reviews;
    try {
      reviews = await api(`/api/anki/reviews?language=${encodeURIComponent(study.id)}`);
    } catch {
      if (!shown) showNotice("Your reviews couldn't be read from Anki.");
      return;
    } finally {
      $("reviews-loading").hidden = true;
    }
    if (!reviews.linked) {
      showNotice(`Link your ${study.name} decks in Settings › Anki to see your reviews and your streak here.`);
      return;
    }
    if (!reviews.connected) {
      showNotice(`Open Anki (with AnkiConnect) to see your ${study.name} reviews and your streak here.`);
      return;
    }
    shown = reviews;
    showToday(reviews);
    $("reviews-notice").hidden = true;
    $("reviews-today").hidden = false;
    $("reviews-history-decks").textContent = reviews.decks.join(" · ");
    showYear(shownYear ?? Number(reviews.today.slice(0, 4)));
    $("reviews-history").hidden = false;
  }

  function init() {
    $("reviews-year-prev").addEventListener("click", () => showYear(shownYear - 1));
    $("reviews-year-current").addEventListener("click", () => showYear(Number(shown.today.slice(0, 4))));
    $("reviews-year-next").addEventListener("click", () => showYear(shownYear + 1));
  }

  return { init, load };
})();
