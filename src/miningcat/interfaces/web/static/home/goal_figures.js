// This tells what the vocabulary goals take, in the tiles of the goal's details and the news of its banner.
"use strict";

window.MiningCatGoalFigures = (() => {
  const { DAY_MS, isoDay, dayMs, longDate, number, plural } = MiningCatFormat;
  const { currentGoal } = MiningCatGoalCharts;

  // A goal tile shows a label, a value, a sentence when there is something to tell (else ""), and its figures as [label, value] rows.
  // A row without a value is not shown.
  function statTile(label, value, note, rows = []) {
    const col = Object.assign(document.createElement("div"), { className: "col" });
    const tile = Object.assign(document.createElement("div"), { className: "mc-inset h-100 vstack gap-1" });
    tile.append(
      Object.assign(document.createElement("span"), { className: "small text-body-secondary", textContent: label }),
      Object.assign(document.createElement("strong"), { className: "fs-4 lh-sm", textContent: value }),
    );
    if (note) tile.append(Object.assign(document.createElement("span"), { className: "small", textContent: note }));
    const shown = rows.filter(([, value]) => value !== null && value !== undefined && value !== "");
    if (shown.length) {
      const list = Object.assign(document.createElement("dl"), { className: "small m-0 mt-1 vstack gap-1" });
      for (const [term, value] of shown) {
        const row = Object.assign(document.createElement("div"), {
          className: "d-flex justify-content-between align-items-baseline gap-3 border-top pt-1",
        });
        row.append(
          Object.assign(document.createElement("dt"), {
            className: "fw-normal text-body-secondary",
            textContent: term,
          }),
          Object.assign(document.createElement("dd"), {
            className: "m-0 text-end text-nowrap fw-semibold",
            textContent: value,
          }),
        );
        list.append(row);
      }
      tile.append(list);
    }
    col.append(tile);
    return col;
  }

  // With several goals to come, the daily counts are those of the most demanding goal, so they reach them all.
  // Goals too late for new cards are left out and said so, rather than hidden behind "enough".
  function goalStats(goals) {
    const [firstPlan] = goals.plans,
      anki = goals.anki,
      needs = goals.needs,
      several = goals.plans.length > 1;
    const goalName = (plan) => `${plural(plan.goal.words, "word")} by ${longDate(plan.goal.by)}`;
    const forGoal = (planIndex) => (several ? `For your goal of ${goalName(goals.plans[planIndex])}.` : "");
    const shortName = (plan) => `${number(plan.goal.words)} by ${longDate(plan.goal.by)}`;
    const late = needs.too_late.map((planIndex) => goals.plans[planIndex]);
    const enough = late.length ? "your other goals" : several ? "all your goals" : "your goal";
    const sentence = (...parts) => parts.filter(Boolean).join(" ");
    // Each unreached goal has its own daily count (`key` of its plan), and the highest one is shown.
    const perGoal = (key) =>
      several
        ? goals.plans
            .filter((plan) => !plan.reached)
            .map((plan) => [
              `For ${shortName(plan)}`,
              plan.too_late ? "too late" : plan[key] === null ? null : number(plan[key]),
            ])
        : [];
    const lateDates = late.map((plan) => longDate(plan.goal.by)).join(", ");
    const tooLate = late.length
      ? `A card takes about ${plural(firstPlan.lag, "day")} to be known: new cards won't be by ${lateDates}.`
      : "";

    // The forecast comes from Anki when available (words in learning and the decks' new card limit), else from the current pace.
    // It is for the nearest unreached goal, since a reached one stays active while Anki is closed.
    const forecast = Boolean(goals.forecast);
    const etaOf = (plan) => (forecast ? plan.deck_eta : plan.eta);
    const next = goals.plans.find((plan) => !plan.reached);
    const paceRows = [
      ...goals.plans
        .filter((plan) => plan !== next)
        .map((plan) => [
          `${number(plan.goal.words)} words`,
          etaOf(plan) ? longDate(etaOf(plan)) : plan.reached ? "already known" : "not yet",
        ]),
      ["Words known a day (last 30 days)", firstPlan.pace.toLocaleString(UI_LOCALE)],
      [
        `Words to know a day for ${shortName(goals.plans[needs.pace_for ?? 0])}`,
        needs.needed_pace !== null ? needs.needed_pace.toLocaleString(UI_LOCALE) : null,
      ],
    ];
    const assuming = forecast
      ? `If you see ${plural(firstPlan.deck_new_per_day, "new card")} a day, your decks' limit.`
      : "";
    const title = forecast ? "Forecast" : "At your current pace";
    let eta;
    if (!next) eta = statTile(title, "Reached", `You already know enough words for ${enough}.`, paceRows);
    else {
      const which = next !== firstPlan ? `For ${goalName(next)}.` : "";
      const why = etaOf(next)
        ? ""
        : forecast
          ? "More than a century that way."
          : firstPlan.pace > 0
            ? "More than a century at this pace."
            : "No word became known in the last 30 days.";
      eta = statTile(title, etaOf(next) ? longDate(etaOf(next)) : "Not yet", sentence(which, why, assuming), paceRows);
    }

    let cards;
    const deckRows =
      firstPlan.deck_new_per_day !== null
        ? [
            ["Your decks' limit", number(firstPlan.deck_new_per_day)],
            [
              "Seen a day (last 30 days)",
              firstPlan.seen_per_day !== null ? firstPlan.seen_per_day.toLocaleString(UI_LOCALE) : null,
            ],
          ]
        : [];
    const noDeck =
      firstPlan.deck_new_per_day === null
        ? `To compare with your decks, ${anki.linked ? "open Anki." : "link them in Settings › Anki."}`
        : "";
    if (needs.new_per_day === null) {
      cards = statTile(
        "New cards a day",
        late.length ? "Too late" : "–",
        tooLate || `You already know enough words for ${enough}.`,
        deckRows,
      );
    } else {
      const plan = goals.plans[needs.new_for];
      const raise = needs.raise_limit ? "More than your decks' limit: raise it in Anki." : "";
      const note =
        needs.new_per_day === 0
          ? `Your cards in learning are enough for ${enough}.`
          : several
            ? `For ${goalName(plan)}, from tomorrow on.`
            : "From tomorrow on.";
      cards = statTile("New cards a day", number(needs.new_per_day), sentence(note, raise, tooLate, noDeck), [
        ...perGoal("new_per_day"),
        // The count relies on the words in learning, and the hard and recent ones will not all be known by then.
        [`Words in learning known by ${longDate(plan.goal.by)}`, number(plan.learning)],
        ["Words in learning known later", plan.learning_later ? number(plan.learning_later) : null],
        ...deckRows,
      ]);
    }

    let mine;
    if (firstPlan.backlog === null) {
      mine = statTile(
        "Cards to mine a day",
        "–",
        anki.linked
          ? "Open Anki (with AnkiConnect) to count the new cards waiting."
          : "Link your decks in Settings › Anki to count the new cards waiting.",
      );
    } else {
      const lateFor = late.length ? `Too late for new cards by ${lateDates}.` : "";
      const why =
        needs.mine_per_day === null
          ? lateFor || "You already know enough words."
          : sentence(needs.mine_per_day === 0 ? `Enough for ${enough}.` : forGoal(needs.mine_for), lateFor);
      mine = statTile("Cards to mine a day", needs.mine_per_day === null ? "–" : number(needs.mine_per_day), why, [
        ...perGoal("mine_per_day"),
        ["New cards waiting", number(firstPlan.backlog)],
        ["Days of them at your decks' limit", firstPlan.backlog_days !== null ? number(firstPlan.backlog_days) : null],
      ]);
    }
    return [eta, cards, mine];
  }

  // The banner tells the news of the goals on that day only, as the confetti do, while the chart and Settings keep the past.
  // It shows a goal reached today, one missed yesterday (its last day), or that none is in progress any more.
  function goalBanner(goals, known) {
    const today = dayMs(goals.today),
      nearestGoal = currentGoal(goals);
    const news = (goal) =>
      goal.status === "reached"
        ? goal.reached_on === goals.today
        : goal.status === "missed" && today - dayMs(goal.by) === DAY_MS;
    const recent = goals.goals
      .filter(news)
      .sort((left, right) => (right.status === "reached") - (left.status === "reached"))[0];
    const next = nearestGoal ? ` Next: ${plural(nearestGoal.words, "word")} by ${longDate(nearestGoal.by)}.` : null;
    const link = (text) =>
      Object.assign(document.createElement("a"), {
        href: "/settings/#goals",
        className: "alert-link",
        textContent: text,
      });
    if (recent && recent.status === "reached") {
      const early = Math.round((dayMs(recent.by) - dayMs(recent.reached_on)) / DAY_MS);
      return [
        "alert-success",
        "trophy",
        [
          `You reached your goal of ${plural(recent.words, "word")} today${early > 0 ? `, ${plural(early, "day")} early` : ""}! `,
          next || link("Set your next goal"),
        ],
      ];
    }
    if (recent) {
      const share = Math.round((100 * recent.missed_known) / recent.words);
      const since =
        known >= recent.words
          ? "You've got there since."
          : goals.pace > 0
            ? `At your current pace, you'll get there around ${longDate(isoDay(today + Math.ceil((recent.words - known) / goals.pace) * DAY_MS))}.`
            : "";
      return [
        "alert-secondary",
        "hourglass-bottom",
        [
          `Your goal of ${plural(recent.words, "word")} by ${longDate(recent.by)} wasn't reached: you knew ${number(recent.missed_known)} that day (${share}%). ${since} `,
          next || link("Set a new goal"),
        ],
      ];
    }
    if (!nearestGoal) return ["alert-secondary", "flag", ["No goal in progress. ", link("Set your next goal")]];
    return null;
  }

  return { goalStats, goalBanner };
})();
