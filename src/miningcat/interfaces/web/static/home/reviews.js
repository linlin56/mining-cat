// The home page shows today's Anki reviews in a glass ball, the streak, and the heatmap of a year.
"use strict";

window.MiningCatReviews = (() => {
  const { $, translate, api } = MiningCatHome;
  const { number } = MiningCatFormat;
  const { element, ball, heatmap } = MiningCatCharts;

  // This builds a counted noun phrase ("5 cards", "1 day") with its plural mark translated.
  const countPhrase = (key, count) => translate(key, { count: number(count), s: count === 1 ? "" : "s" });

  let shown = null; // This keeps the last reviews read ({today, days...}).
  let shownYear = null; // This is the year of the heatmap.

  // This is the sentence next to the ball, in bold.
  function stateText(reviews) {
    switch (reviews.state) {
      case "not_started":
        return translate("home_reviews.not_started");
      case "in_progress":
        return translate("home_reviews.done_count", { count: number(reviews.reviewed) });
      case "done":
        return translate("home_reviews.all_done", { count: countPhrase("home_reviews.count_cards", reviews.reviewed) });
      default:
        return translate("home_reviews.nothing_to_review");
    }
  }

  function streakText(reviews) {
    if (!reviews.streak)
      return reviews.longest ? translate("home_reviews.no_streak") : translate("home_reviews.review_to_start");
    return translate("home_reviews.days_in_a_row", { count: countPhrase("home_reviews.count_days", reviews.streak) });
  }

  function showToday(reviews) {
    const total = reviews.reviewed + reviews.due;
    ball($("reviews-ball"), {
      share: total ? reviews.reviewed / total : 0,
      value: number(reviews.due),
      label: reviews.due === 1 ? translate("home_reviews.card_left") : translate("home_reviews.cards_left"),
    });
    const longest =
      reviews.longest > reviews.streak
        ? translate("home_reviews.longest", { count: countPhrase("home_reviews.count_days", reviews.longest) })
        : "";
    $("reviews-state").replaceChildren(
      element("strong", "d-block fw-semibold", stateText(reviews)),
      element("span", "d-block text-body-secondary", streakText(reviews)),
      ...(longest ? [element("span", "d-block small text-body-secondary", longest)] : []),
    );
    $("reviews-done").hidden = reviews.state !== "done";
  }

  // The heatmap of a year goes back as far as there are reviews, and up to this year.
  function showYear(year) {
    const thisYear = Number(shown.today.slice(0, 4));
    shownYear = year;
    $("reviews-history-title").textContent = translate("home_reviews.reviews_in_year", { year });
    heatmap($("reviews-heatmap"), { days: shown.days, today: shown.today, year });
    $("reviews-year-prev").disabled = !Object.keys(shown.days).some((day) => day < `${year}-01-01`);
    $("reviews-year-current").disabled = year === thisYear;
    $("reviews-year-next").disabled = year >= thisYear;
  }

  // Without reviews to show, a sentence tells how to get them, or the mascot sleeps while Anki is closed.
  function showNotice(text) {
    $("reviews-notice").textContent = text;
    $("reviews-notice").hidden = !text;
    $("reviews-asleep").hidden = Boolean(text);
    $("reviews-today").hidden = true;
    $("reviews-history").hidden = true;
  }

  async function load() {
    const { study } = MiningCatHome;
    let reviews;
    try {
      reviews = await api(`/api/anki/reviews?language=${encodeURIComponent(study.id)}`);
    } catch {
      if (!shown) showNotice(translate("home_reviews.reviews_couldnt_be_read"));
      return;
    } finally {
      $("reviews-loading").hidden = true;
    }
    if (!reviews.linked) {
      showNotice(translate("home_reviews.link_decks", { name: study.name }));
      return;
    }
    if (!reviews.connected) {
      showNotice("");
      return;
    }
    shown = reviews;
    showToday(reviews);
    $("reviews-notice").hidden = true;
    $("reviews-asleep").hidden = true;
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
