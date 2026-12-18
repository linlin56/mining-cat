// Settings › Goals tells how many words to know, and by when (the home page shows the way to the nearest goal).
"use strict";

(() => {
  const { $, study, api, el, showError, confirmBox } = MiningCatPage;
  const { EMPTY, done, plain, row } = MiningCatSettings;
  const { number, plural } = MiningCatFormat;

  let known = null; // This is the number of words known, from the plan of the goals.

  const goalDate = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(UI_LOCALE, { dateStyle: "long" });

  function goalHint(goal) {
    if (goal.status === "reached") {
      const early = Math.round((Date.parse(goal.by) - Date.parse(goal.reached_on)) / 86_400_000);
      return `Reached on ${goalDate(goal.reached_on)}${early > 0 ? `, ${plural(early, "day")} early` : ""}`;
    }
    if (goal.status === "missed")
      return `It was for ${goalDate(goal.by)}: ${number(goal.missed_known)} words were known that day`;
    return `By ${goalDate(goal.by)}`;
  }

  // A missed goal stays at the words known that day.
  function goalShare(goal) {
    if (goal.status === "reached") return 100;
    const words = goal.status === "missed" ? goal.missed_known : known;
    return words === null ? null : Math.min(100, Math.floor((100 * words) / goal.words));
  }

  function goalRow(goal) {
    const share = goalShare(goal);
    const status = {
      reached: () => done("Reached"),
      missed: () => el("span", { class: "mc-size", text: "Missed" }),
      active: () => el("span", { class: "mc-size", text: share === null ? "" : `${share}%` }),
    }[goal.status]();
    const bar = el("div", { class: "progress-bar" });
    bar.style.width = `${share ?? 0}%`;
    const name = `${number(goal.words)} words`;
    return row(
      name,
      goalHint(goal),
      [status, plain("trash", `Delete the goal of ${name}`, () => deleteGoal(goal))],
      el(
        "div",
        {
          class: "progress mc-progress-row",
          role: "progressbar",
          "aria-label": name,
          "aria-valuemin": "0",
          "aria-valuemax": "100",
          "aria-valuenow": String(share ?? 0),
        },
        bar,
      ),
    );
  }

  async function deleteGoal(goal) {
    const sure = await confirmBox(
      "Delete the goal",
      `Delete the goal of ${number(goal.words)} words by ${goalDate(goal.by)}?`,
      "Delete",
    );
    if (!sure) return;
    try {
      await goalsChanged((await api(`/api/goals/${goal.id}/delete`, { language: study.id })).goals);
    } catch (err) {
      showError(err);
    }
  }

  function renderGoals(goals) {
    // Goals in progress come first, then the past ones, latest first.
    const ordered = [
      ...goals.filter((goal) => goal.status === "active"),
      ...goals.filter((goal) => goal.status !== "active").reverse(),
    ];
    $("goal-list").replaceChildren(
      ...(ordered.length
        ? ordered.map(goalRow)
        : [el("p", { class: `${EMPTY} py-3`, text: `No goal for ${study.name} yet. Add one below.` })]),
    );
  }

  // The nearest goal has the same forecast as on the home page, from the decks' new cards when Anki answered, else from the current pace.
  function renderNext(plan) {
    const next = plan.plans.find((goalPlan) => !goalPlan.reached);
    $("goal-next").hidden = !next;
    if (!next) return;
    const { words, by } = next.goal;
    const day = plan.forecast ? next.deck_eta : next.eta;
    const share = Math.min(100, (100 * known) / words);
    $("goal-next-words").textContent = `${number(words)} words`;
    $("goal-next-day").textContent = day ? `Around ${goalDate(day)} at your pace` : "Not in sight yet at your pace";
    $("goal-next-by").textContent = `You wanted ${goalDate(by)}`;
    $("goal-next-bar").style.width = `${share}%`;
    $("goal-next-progress").setAttribute("aria-valuenow", Math.round(share));
    $("goal-next-known").textContent = `${number(known)} words known`;
    $("goal-next-left").textContent = `${number(Math.max(0, words - known))} to go`;
  }

  function renderPlan(plan) {
    known = plan.history.length ? plan.history[plan.history.length - 1][1] : 0;
    renderGoals(plan.goals);
    renderNext(plan);
  }

  // The last plan is shown at once, because a new one takes seconds to read from Anki.
  async function goalsChanged(goals) {
    renderGoals(goals);
    if (!goals.length) {
      $("goal-next").hidden = true;
      return;
    }
    const language = encodeURIComponent(study.id);
    renderPlan(await api(`/api/goals/plan?language=${language}&cached=1`));
    renderPlan(await api(`/api/goals/plan?language=${language}`));
  }

  function init() {
    // Tomorrow is in local time, since the server compares with the local day.
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    $("goal-by").min = [tomorrow.getFullYear(), tomorrow.getMonth() + 1, tomorrow.getDate()]
      .map((value) => String(value).padStart(2, "0"))
      .join("-");
    $("goal-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        const { goals } = await api("/api/goals", {
          language: study.id,
          words: $("goal-words").value,
          by: $("goal-by").value,
        });
        $("goal-form").reset();
        await goalsChanged(goals);
      } catch (err) {
        showError(err);
      }
    });
  }

  const show = async () => goalsChanged((await api(`/api/goals?language=${study.id}`)).goals);

  MiningCatSettings.tab("goals", { init, show });
})();
