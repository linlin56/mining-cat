// This is the vocabulary goal of the home page (Settings › Goals), with the known words, the chart and its details.
"use strict";

window.MiningCatGoal = (() => {
  const { $, translate, api } = MiningCatHome;
  const { longDate, number } = MiningCatFormat;
  const { legendLine, legendPoint, responsive } = MiningCatCharts;
  const { LINE, NEEDED, FORECAST, SUSPENDED, DOTTED, DOTTED_WIDTH, INK, SURFACE } = MiningCatGoalCharts;
  const DETAILS_KEY = "miningcat.goal-details";

  // This builds a counted noun phrase ("5 words", "1 day") with its plural mark translated.
  const countPhrase = (key, count) => translate(key, { count: number(count), s: count === 1 ? "" : "s" });

  // The browser remembers whether the details are folded.
  function showDetails(shown) {
    const button = $("goal-details");
    $("goal-more").hidden = !shown;
    button.setAttribute("aria-expanded", String(shown));
    button.querySelector("i").className = `bi bi-chevron-${shown ? "up" : "down"}`;
    button.querySelector("span").textContent = shown
      ? translate("common.hide_details")
      : translate("common.show_details");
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
    if (plan.reached) return translate("home_goal.words_reached", { words });
    return day
      ? translate("home_goal.words_around", { words, date: longDate(day) })
      : translate("home_goal.words_not_in_sight", { words });
  }

  function showFigures(goals, known) {
    const { study } = MiningCatHome;
    const nearestGoal = MiningCatGoalCharts.currentGoal(goals);
    const share = nearestGoal ? Math.min(100, Math.round((100 * known) / nearestGoal.words)) : null;
    $("goal-title").textContent = translate("home_goal.words_known_title", {
      name: study.name,
      share: share === null ? "" : translate("home_goal.of_your_goal", { share }),
    });
    $("goal-known").textContent = number(known);
    $("goal-forecast").textContent = nearestGoal ? forecastText(goals) : "";
    $("goal-week").textContent = translate("home_goal.new_words_last_7_days", {
      count: countPhrase("home_goal.count_new_words", MiningCatWeek.total(goals)),
    });
  }

  function legend(goals, { statuses, deck, suspended }) {
    const items = [legendLine(translate("home_goal.known_words"), { stroke: LINE })];
    if (goals.plans.length) {
      const forecast = { stroke: FORECAST, "stroke-dasharray": "4 3" };
      const newCards = goals.forecast ? countPhrase("home_goal.count_new_cards", goals.plans[0].deck_new_per_day) : "";
      items.push(
        legendLine(
          newCards ? translate("home_goal.forecast_at", { count: newCards }) : translate("home_goal.at_current_pace"),
          forecast,
        ),
      );
      if (deck)
        items.push(legendLine(translate("home_goal.then_rest_of_decks"), { ...forecast, "stroke-opacity": 0.45 }));
      if (suspended)
        items.push(
          legendLine(
            translate("home_goal.with_suspended", {
              count: countPhrase("home_goal.count_suspended_new_cards", suspended),
            }),
            {
              stroke: SUSPENDED,
              "stroke-dasharray": DOTTED,
              "stroke-width": DOTTED_WIDTH,
            },
          ),
        );
      items.push(
        legendLine(
          goals.plans.length > 1 ? translate("home_goal.pace_goals_take") : translate("home_goal.pace_goal_takes"),
          {
            stroke: NEEDED,
          },
        ),
      );
    }
    if (statuses.has("reached")) items.push(legendPoint(translate("home_goal.goal_reached"), { fill: LINE }));
    if (statuses.has("missed"))
      items.push(legendPoint(translate("home_goal.goal_missed"), { fill: SURFACE, stroke: INK }));
    if (statuses.has("active"))
      items.push(legendPoint(translate("home_goal.next_goal"), { fill: SURFACE, stroke: LINE }));
    return items;
  }

  // This tells whether the figures come from the user's own cards or from usual values.
  function noteText(goals) {
    const share = (fraction) => `${Math.round(fraction * 100)}%`;
    const [plan] = goals.plans,
      maturity = goals.maturity;
    const measure = maturity
      ? translate("home_goal.maturity_measure", {
          at_once: share(maturity.at_once),
          week: share(maturity.week),
          month: share(maturity.month),
          final: share(maturity.final),
        })
      : translate("home_goal.lag_measure", {
          days: countPhrase("home_goal.count_days", plan.lag),
          success: share(plan.success),
          source: plan.measured ? translate("home_goal.measured_on_anki") : translate("home_goal.usual_values"),
        });
    return translate("home_goal.known_words_counted", { measure });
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
