// This tells what the vocabulary goals take, in the tiles of the goal's details and the news of its banner.
"use strict";

window.MiningCatGoalFigures = (() => {
  const { translate } = MiningCatHome;
  const { DAY_MS, isoDay, dayMs, longDate, number } = MiningCatFormat;
  const { currentGoal } = MiningCatGoalCharts;

  // This builds a counted noun phrase ("5 words", "1 day") with its plural mark translated.
  const countPhrase = (key, count) => translate(key, { count: number(count), s: count === 1 ? "" : "s" });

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
    const goalName = (plan) =>
      translate("home_goal.words_by_date", {
        words: countPhrase("home_goal.count_words", plan.goal.words),
        date: longDate(plan.goal.by),
      });
    const forGoal = (planIndex) =>
      several ? translate("home_goal.for_your_goal", { goal: goalName(goals.plans[planIndex]) }) : "";
    const shortName = (plan) =>
      translate("home_goal.short_by_date", { words: number(plan.goal.words), date: longDate(plan.goal.by) });
    const late = needs.too_late.map((planIndex) => goals.plans[planIndex]);
    const enough = late.length
      ? translate("home_goal.your_other_goals")
      : several
        ? translate("home_goal.all_your_goals")
        : translate("home_goal.your_goal");
    const sentence = (...parts) => parts.filter(Boolean).join(" ");
    // Each unreached goal has its own daily count (`key` of its plan), and the highest one is shown.
    const perGoal = (key) =>
      several
        ? goals.plans
            .filter((plan) => !plan.reached)
            .map((plan) => [
              translate("home_goal.for_short", { name: shortName(plan) }),
              plan.too_late ? translate("home_goal.too_late") : plan[key] === null ? null : number(plan[key]),
            ])
        : [];
    const lateDates = late.map((plan) => longDate(plan.goal.by)).join(", ");
    const tooLate = late.length
      ? translate("home_goal.card_takes_days", {
          days: countPhrase("home_goal.count_days", firstPlan.lag),
          dates: lateDates,
        })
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
          translate("home_goal.words_count", { count: number(plan.goal.words) }),
          etaOf(plan)
            ? longDate(etaOf(plan))
            : plan.reached
              ? translate("home_goal.already_known")
              : translate("home_goal.not_yet"),
        ]),
      [translate("home_goal.words_known_a_day"), firstPlan.pace.toLocaleString(UI_LOCALE)],
      [
        translate("home_goal.words_to_know_a_day_for", { name: shortName(goals.plans[needs.pace_for ?? 0]) }),
        needs.needed_pace !== null ? needs.needed_pace.toLocaleString(UI_LOCALE) : null,
      ],
    ];
    const assuming = forecast
      ? translate("home_goal.if_you_see_cards", {
          count: countPhrase("home_goal.count_new_cards", firstPlan.deck_new_per_day),
        })
      : "";
    const title = forecast ? translate("home_goal.forecast") : translate("home_goal.at_current_pace");
    let eta;
    if (!next)
      eta = statTile(
        title,
        translate("home_goal.reached"),
        translate("home_goal.already_know_enough_for", { enough }),
        paceRows,
      );
    else {
      const which = next !== firstPlan ? translate("home_goal.for_goal", { goal: goalName(next) }) : "";
      const why = etaOf(next)
        ? ""
        : forecast
          ? translate("home_goal.more_than_century")
          : firstPlan.pace > 0
            ? translate("home_goal.more_than_century_pace")
            : translate("home_goal.no_word_became_known");
      eta = statTile(
        title,
        etaOf(next) ? longDate(etaOf(next)) : translate("home_goal.not_yet"),
        sentence(which, why, assuming),
        paceRows,
      );
    }

    let cards;
    const deckRows =
      firstPlan.deck_new_per_day !== null
        ? [
            [translate("home_goal.your_decks_limit"), number(firstPlan.deck_new_per_day)],
            [
              translate("home_goal.seen_a_day"),
              firstPlan.seen_per_day !== null ? firstPlan.seen_per_day.toLocaleString(UI_LOCALE) : null,
            ],
          ]
        : [];
    const noDeck =
      firstPlan.deck_new_per_day === null
        ? translate("home_goal.to_compare_decks", {
            action: anki.linked ? translate("home_goal.open_anki") : translate("home_goal.link_in_settings"),
          })
        : "";
    if (needs.new_per_day === null) {
      cards = statTile(
        translate("home_goal.new_cards_a_day"),
        late.length ? translate("home_goal.too_late") : "–",
        tooLate || translate("home_goal.already_know_enough_for", { enough }),
        deckRows,
      );
    } else {
      const plan = goals.plans[needs.new_for];
      const raise = needs.raise_limit ? translate("home_goal.more_than_decks_limit") : "";
      const note =
        needs.new_per_day === 0
          ? translate("home_goal.cards_in_learning_enough", { enough })
          : several
            ? translate("home_goal.for_goal_from_tomorrow", { goal: goalName(plan) })
            : translate("home_goal.from_tomorrow_on");
      cards = statTile(
        translate("home_goal.new_cards_a_day"),
        number(needs.new_per_day),
        sentence(note, raise, tooLate, noDeck),
        [
          ...perGoal("new_per_day"),
          // The count relies on the words in learning, and the hard and recent ones will not all be known by then.
          [translate("home_goal.words_in_learning_by", { date: longDate(plan.goal.by) }), number(plan.learning)],
          [
            translate("home_goal.words_in_learning_known_later"),
            plan.learning_later ? number(plan.learning_later) : null,
          ],
          ...deckRows,
        ],
      );
    }

    let mine;
    if (firstPlan.backlog === null) {
      mine = statTile(
        translate("home_goal.cards_to_mine_a_day"),
        "–",
        anki.linked ? translate("home_goal.open_anki_to_count") : translate("home_goal.link_decks_to_count"),
      );
    } else {
      const lateFor = late.length ? translate("home_goal.too_late_for_new_cards", { dates: lateDates }) : "";
      const why =
        needs.mine_per_day === null
          ? lateFor || translate("home_goal.already_know_enough")
          : sentence(
              needs.mine_per_day === 0 ? translate("home_goal.enough_for", { enough }) : forGoal(needs.mine_for),
              lateFor,
            );
      mine = statTile(
        translate("home_goal.cards_to_mine_a_day"),
        needs.mine_per_day === null ? "–" : number(needs.mine_per_day),
        why,
        [
          ...perGoal("mine_per_day"),
          [translate("home_goal.new_cards_waiting"), number(firstPlan.backlog)],
          [
            translate("home_goal.days_at_decks_limit"),
            firstPlan.backlog_days !== null ? number(firstPlan.backlog_days) : null,
          ],
        ],
      );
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
    const next = nearestGoal
      ? translate("home_goal.next_goal_banner", {
          words: countPhrase("home_goal.count_words", nearestGoal.words),
          date: longDate(nearestGoal.by),
        })
      : null;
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
          translate("home_goal.reached_goal_today", {
            words: countPhrase("home_goal.count_words", recent.words),
            early:
              early > 0 ? translate("home_goal.days_early", { days: countPhrase("home_goal.count_days", early) }) : "",
          }),
          next || link(translate("home_goal.set_next_goal")),
        ],
      ];
    }
    if (recent) {
      const share = Math.round((100 * recent.missed_known) / recent.words);
      const since =
        known >= recent.words
          ? translate("home_goal.got_there_since")
          : goals.pace > 0
            ? translate("home_goal.at_pace_get_there", {
                date: longDate(isoDay(today + Math.ceil((recent.words - known) / goals.pace) * DAY_MS)),
              })
            : "";
      return [
        "alert-secondary",
        "hourglass-bottom",
        [
          translate("home_goal.goal_wasnt_reached", {
            words: countPhrase("home_goal.count_words", recent.words),
            date: longDate(recent.by),
            known: number(recent.missed_known),
            share,
            since,
          }),
          next || link(translate("home_goal.set_new_goal")),
        ],
      ];
    }
    if (!nearestGoal)
      return [
        "alert-secondary",
        "flag",
        [translate("home_goal.no_goal_in_progress"), link(translate("home_goal.set_next_goal"))],
      ];
    return null;
  }

  return { goalStats, goalBanner };
})();
