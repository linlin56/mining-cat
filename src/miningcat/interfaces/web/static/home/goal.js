// This is the vocabulary goal of the home page (Settings › Goals), with the known words, the chart and its details.
"use strict";

window.MiningCatGoal = (() => {
  const { $, api } = MiningCatHome;
  const { longDate, number, plural } = MiningCatFormat;
  const { legendLine, legendPoint, responsive } = MiningCatCharts;
  const { LINE, NEEDED, FORECAST, SUSPENDED, DOTTED, DOTTED_WIDTH, INK, SURFACE } = MiningCatGoalCharts;
  const DETAILS_KEY = "miningcat.goal-details";

  // The browser remembers whether the details are folded.
  function showDetails(shown) {
    const button = $("goal-details");
    $("goal-more").hidden = !shown;
    button.setAttribute("aria-expanded", String(shown));
    button.querySelector("i").className = `bi bi-chevron-${shown ? "up" : "down"}`;
    button.querySelector("span").textContent = shown ? "Hide details" : "Show details";
    try {
      localStorage.setItem(DETAILS_KEY, shown ? "1" : "0");
    } catch {
      // When storage is blocked, the details are folded next time.
    }
  }

  function showBanner(goals, known) {
    const news = MiningCatGoalFigures.goalBanner(goals, known);
    $("goal-banner").hidden = !news;
    if (!news) return;
    const [kind, icon, content] = news;
    const text = document.createElement("span");
    text.append(...content.filter(Boolean));
    $("goal-banner").className = `alert ${kind} d-flex align-items-start gap-2 small m-0`;
    $("goal-banner").replaceChildren(MiningCatUI.icon(icon), text);
  }

  // This tells when the nearest goal will be reached, with the decks' new cards when Anki answered, else at the current pace.
  function forecastText(goals) {
    const [plan] = goals.plans;
    const words = number(plan.goal.words);
    const day = goals.forecast ? plan.deck_eta : plan.eta;
    if (plan.reached) return `${words} reached`;
    return day ? `${words} around ${longDate(day)}` : `${words} not in sight yet`;
  }

  function showFigures(goals, known) {
    const { study } = MiningCatHome;
    const nearestGoal = MiningCatGoalCharts.currentGoal(goals);
    const share = nearestGoal ? Math.min(100, Math.round((100 * known) / nearestGoal.words)) : null;
    $("goal-title").textContent = `${study.name} words known${share === null ? "" : `, ${share}% of your goal`}`;
    $("goal-known").textContent = number(known);
    $("goal-forecast").textContent = nearestGoal ? forecastText(goals) : "";
    $("goal-week").textContent = `${plural(MiningCatWeek.total(goals), "new word")} in the last 7 days`;
  }

  function legend(goals, { statuses, deck, suspended }) {
    const items = [legendLine("Known words", { stroke: LINE })];
    if (goals.plans.length) {
      const forecast = { stroke: FORECAST, "stroke-dasharray": "4 3" };
      const newCards = goals.forecast ? plural(goals.plans[0].deck_new_per_day, "new card") : "";
      items.push(legendLine(newCards ? `Forecast at ${newCards} a day` : "At your current pace", forecast));
      if (deck) items.push(legendLine("Then the rest of your decks' cards", { ...forecast, "stroke-opacity": 0.45 }));
      if (suspended)
        items.push(
          legendLine(`With your ${plural(suspended, "suspended new card")} too`, {
            stroke: SUSPENDED,
            "stroke-dasharray": DOTTED,
            "stroke-width": DOTTED_WIDTH,
          }),
        );
      items.push(
        legendLine(goals.plans.length > 1 ? "The pace your goals take" : "The pace your goal takes", {
          stroke: NEEDED,
        }),
      );
    }
    if (statuses.has("reached")) items.push(legendPoint("Goal reached", { fill: LINE }));
    if (statuses.has("missed")) items.push(legendPoint("Goal missed", { fill: SURFACE, stroke: INK }));
    if (statuses.has("active")) items.push(legendPoint("Next goal", { fill: SURFACE, stroke: LINE }));
    return items;
  }

  // This tells whether the figures come from the user's own cards or from usual values.
  function noteText(goals) {
    const share = (fraction) => `${Math.round(fraction * 100)}%`;
    const [plan] = goals.plans,
      maturity = goals.maturity;
    const measure = maturity
      ? `Of your new cards, ${share(maturity.at_once)} are known at once (answered Easy), ${share(maturity.week)} within a week, ${share(maturity.month)} within a month and ${share(maturity.final)} in the end: measured on your Anki cards of the last year.`
      : `A new card takes about ${plural(plan.lag, "day")} to be known (shaded before the goal's date), and ${share(plan.success)} of them get there: ${
          plan.measured ? "measured on your Anki cards." : "usual values, until you've reviewed enough cards in Anki."
        }`;
    return `${measure} Known words are counted from your words and your Anki reviews.`;
  }

  function show(goals) {
    const known = goals.history[goals.history.length - 1][1];
    const inProgress = goals.plans.length > 0;
    showBanner(goals, known);
    showFigures(goals, known);
    MiningCatWeek.show(goals);
    $("goal-stats").hidden = $("goal-note").hidden = !inProgress;
    if (inProgress) {
      $("goal-stats").replaceChildren(...MiningCatGoalFigures.goalStats(goals));
      $("goal-note").textContent = noteText(goals);
    }
    $("goal").hidden = false;
    responsive($("goal-chart"), (width) => {
      const drawn = MiningCatGoalCharts.goalChart($("goal-chart"), goals, width);
      $("goal-legend").replaceChildren(...legend(goals, drawn));
    });
    // The weeks are drawn once the details are unfolded, since a hidden box has no width.
    responsive($("goal-weeks"), (width) => MiningCatGoalCharts.weeksChart($("goal-weeks"), goals, width));
  }

  // With `cached`, the last plan is shown at once, because a new one takes seconds to read from Anki.
  async function load(cached = false) {
    const language = MiningCatHome.study.id;
    let goals;
    try {
      goals = await api(`/api/goals/plan?language=${encodeURIComponent(language)}${cached ? "&cached=1" : ""}`);
    } catch {
      return;
    } finally {
      $("goal-loading").hidden = true;
    }
    const empty = !goals.goals.length;
    $("goal-intro").hidden = !empty;
    if (empty) {
      $("goal").hidden = $("week").hidden = true;
      return;
    }
    show(goals);
    if (!cached) MiningCatConfetti.celebrate(goals);
  }

  const setUpdating = (updating) => {
    $("goal-updating").hidden = !updating || $("goal").hidden;
  };

  function init() {
    $("goal-details").addEventListener("click", () => showDetails($("goal-more").hidden));
    try {
      showDetails(localStorage.getItem(DETAILS_KEY) === "1");
    } catch {
      // When storage is blocked, the details stay folded.
    }
  }

  return { init, load, setUpdating };
})();
