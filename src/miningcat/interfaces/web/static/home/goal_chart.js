// These are the charts of the vocabulary goals on the home page: the known words over time, and the words known each week.
"use strict";

window.MiningCatGoalCharts = (() => {
  const { DAY_MS, isoDay, dayMs, dateText, longDate, number, plural } = MiningCatFormat;
  const { svg, lineGradient, areaGradient, niceStep, tooltip } = MiningCatCharts;

  const LINE = "var(--mc-heatmap)",
    NEEDED = "var(--bs-secondary-color)",
    // The decks' new cards suspended have a colour apart from LINE for every colour vision (theme.css).
    // Their line is dotted, not dashed, so as not to be told by its colour alone.
    SUSPENDED = "var(--mc-chart-more)",
    DOTTED = "0.1 4.5",
    DOTTED_WIDTH = 2.6,
    // The forecast goes on where the gradient of the known words ends.
    FORECAST = "var(--mc-chart-to)",
    SURFACE = "var(--bs-body-bg)",
    INK = "var(--bs-secondary-color)";

  const currentGoal = (goals) => (goals.plans && goals.plans.length ? goals.plans[0].goal : null); // This returns the nearest goal to come.

  // These are the first days of the months to write under the chart, far enough from each other, with the year in January.
  function monthLabels(start, end, toX) {
    const ROOM = 64;
    const labels = [];
    const first = new Date(start);
    for (let month = first.getUTCMonth(); ; month++) {
      const time = Math.max(start, Date.UTC(first.getUTCFullYear(), month, 1));
      if (time > end) return labels;
      const last = labels[labels.length - 1];
      if ((last && toX(time) - toX(last.time) < ROOM) || toX(end) - toX(time) < ROOM / 2) continue;
      const january = new Date(time).getUTCMonth() === 0;
      labels.push({ time, label: dateText(time, january ? { month: "short", year: "numeric" } : { month: "short" }) });
    }
  }

  // This charts the known words of each day, then the forecast and the pace needed (grey) to reach every goal to come.
  // The forecast is dashed and comes from Anki (the words in learning and the decks' new card limit), else from the current pace.
  // Without the user's own measure of card delay, the last `lag` days before the nearest goal are shaded, since cards first seen then come too late.
  // Other goals are points, filled when reached, hollow when missed or still to come.
  // When the decks hold more new cards than the goals need, the forecast goes on, fainter, past a tick where the last goal is reached.
  // With the new cards suspended too, it goes on dotted, in the SUSPENDED colour.
  // `WIDTH` is the box's width in pixels: the texts keep their size whatever the window's.
  function goalChart(box, goals, WIDTH) {
    const HEIGHT = 250,
      LEFT = 2,
      RIGHT = 50,
      TOP = 14,
      BOTTOM = 26;
    const history = goals.history.map(([day, count]) => [dayMs(day), count]);
    const today = dayMs(goals.today),
      nearestGoal = currentGoal(goals),
      firstPlan = goals.plans[0],
      by = nearestGoal ? dayMs(nearestGoal.by) : null;
    const known = history[history.length - 1][1];
    const start = Math.max(history[0][0], today - 730 * DAY_MS);
    const active = goals.goals.filter((goal) => goal.status === "active");
    const shown = history.filter(([time]) => time >= start);
    const forecast = goals.forecast ? goals.forecast.map(([day, count]) => [dayMs(day), count]) : null;
    const pointAt = (points, time) =>
      points[Math.min(points.length - 1, Math.max(0, Math.round((time - today) / DAY_MS)))][1];
    const projected = (time) => (forecast ? pointAt(forecast, time) : known + (goals.pace * (time - today)) / DAY_MS);
    const projecting = forecast ? true : goals.pace > 0;
    // The server computes the pace needed for every goal to come, and its first slope is needs.needed_pace.
    const steps = goals.steps.map(([day, count, id]) => [dayMs(day), count, id]);
    const onLine = new Set(steps.slice(1).map(([, , id]) => id));
    const neededAt = (time) => {
      if (steps.length > 1 && time === steps[0][0]) return steps[0][1];
      const stepIndex = steps.findIndex(([stepTime]) => stepTime >= time);
      if (stepIndex <= 0) return null;
      const [[t0, n0], [t1, n1]] = [steps[stepIndex - 1], steps[stepIndex]];
      return n0 + ((n1 - n0) * (time - t0)) / (t1 - t0);
    };
    // The forecast runs up to the last goal reached that way, or to the chart's end when none is too far.
    const ahead = goals.plans.filter((plan) => !plan.reached);
    const etaOf = (plan) => (forecast ? plan.deck_eta : plan.eta);
    const goalsEnd = Math.max(today + 14 * DAY_MS, ...active.map((goal) => dayMs(goal.by)));
    const projectionEnd =
      ahead.length && ahead.every(etaOf)
        ? Math.min(goalsEnd, Math.max(...ahead.map((plan) => dayMs(etaOf(plan)))))
        : goalsEnd;
    // The rest of the decks' cards are drawn only when they last past the goals, since until then the forecast is theirs.
    const deck =
      nearestGoal && forecast && goals.deck && ahead.length && dayMs(goals.deck.seen) > projectionEnd
        ? {
            points: goals.deck.points.map(([day, count]) => [dayMs(day), count]),
            seen: goals.deck.seen,
            day: goals.deck.day,
            complete: goals.deck.complete,
          }
        : null;
    // This is the same with the suspended new cards too, seen once the others are.
    // Its line starts the day before the last of the others is seen (where both still are the same), or past the goals.
    const suspended =
      nearestGoal && forecast && goals.suspended && ahead.length && dayMs(goals.suspended.seen) > projectionEnd
        ? {
            points: goals.suspended.points.map(([day, count]) => [dayMs(day), count]),
            from: Math.max(projectionEnd, goals.deck ? dayMs(goals.deck.seen) - DAY_MS : projectionEnd),
            seen: goals.suspended.seen,
            day: goals.suspended.day,
            complete: goals.suspended.complete,
            cards: goals.suspended.cards,
          }
        : null;
    const end = Math.max(goalsEnd, ...[deck, suspended].filter(Boolean).map((series) => dayMs(series.day)));
    for (const series of [deck, suspended]) if (series) series.words = pointAt(series.points, dayMs(series.day));
    // This places each other goal on the chart.
    const markers = goals.goals
      .filter((goal) => !nearestGoal || goal.id !== nearestGoal.id || !onLine.has(nearestGoal.id))
      .map((goal) => {
        if (goal.status === "reached") {
          const early = Math.round((dayMs(goal.by) - dayMs(goal.reached_on)) / DAY_MS);
          return {
            goal,
            t: dayMs(goal.reached_on),
            text: `Goal reached on ${longDate(goal.reached_on)}: ${plural(goal.words, "word")}${early > 0 ? `, ${plural(early, "day")} early` : ""}`,
          };
        }
        if (goal.status === "missed") {
          return {
            goal,
            t: dayMs(goal.by),
            text: `Goal missed: ${plural(goal.words, "word")} by ${longDate(goal.by)}, ${number(goal.missed_known)} known that day`,
          };
        }
        return { goal, t: dayMs(goal.by), text: `Next goal: ${plural(goal.words, "word")} by ${longDate(goal.by)}` };
      })
      .filter((marker) => marker.t >= start && marker.t <= end);
    if (deck) {
      markers.push({
        goal: { words: deck.words, status: "deck" },
        t: dayMs(deck.day),
        text: deck.complete
          ? `All your decks' new cards seen by ${longDate(deck.seen)}: about ${plural(deck.words, "known word")} by ${longDate(deck.day)}`
          : `Your decks' new cards, still being seen: about ${plural(deck.words, "known word")} by ${longDate(deck.day)}`,
      });
    }
    if (suspended) {
      const cards = plural(suspended.cards, "suspended new card");
      markers.push({
        goal: { words: suspended.words, status: "suspended" },
        t: dayMs(suspended.day),
        text: suspended.complete
          ? `With your ${cards} too, all seen by ${longDate(suspended.seen)}: about ${plural(suspended.words, "known word")} by ${longDate(suspended.day)}`
          : `With your ${cards} too, still being seen: about ${plural(suspended.words, "known word")} by ${longDate(suspended.day)}`,
      });
    }
    const top =
      Math.max(
        nearestGoal ? nearestGoal.words : 0,
        known,
        firstPlan && projecting ? projected(projectionEnd) : 0,
        deck ? deck.words : 0,
        suspended ? suspended.words : 0,
        ...markers.map((marker) => marker.goal.words),
      ) * 1.08;
    const step = niceStep(top, 5);
    const yMax = Math.ceil(top / step) * step;
    const toX = (time) => LEFT + ((WIDTH - LEFT - RIGHT) * (time - start)) / Math.max(DAY_MS, end - start);
    const toY = (count) => TOP + (HEIGHT - TOP - BOTTOM) * (1 - count / yMax);

    const root = svg("svg", {
      viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
      role: "img",
      "aria-label": `Known words over time, ${number(known)} today${nearestGoal ? `, goal ${number(nearestGoal.words)} by ${longDate(nearestGoal.by)}` : ""}`,
    });
    // A level too close to the goal's own line is left out.
    const hiddenByGoal = (tick) => nearestGoal && Math.abs(toY(tick) - toY(nearestGoal.words)) < 14;
    for (let tick = 0; tick <= yMax; tick += step) {
      if (hiddenByGoal(tick)) continue;
      root.append(
        svg("line", { x1: LEFT, x2: WIDTH - RIGHT, y1: toY(tick), y2: toY(tick), class: "mc-chart-grid" }),
        svg("text", { x: WIDTH, y: toY(tick) + 4, "text-anchor": "end" }, number(tick)),
      );
    }
    for (const { time, label } of monthLabels(start, end, toX)) {
      root.append(svg("text", { x: toX(time), y: HEIGHT - 4 }, label));
    }
    if (nearestGoal) {
      if (!goals.maturity) {
        // After this point, new cards come too late.
        const late = Math.max(start, by - firstPlan.lag * DAY_MS);
        root.append(
          svg("rect", {
            x: toX(late),
            y: TOP,
            width: Math.max(0, toX(by) - toX(late)),
            height: HEIGHT - TOP - BOTTOM,
            style: "fill: var(--mc-track); fill-opacity: 0.6",
          }),
        );
      }
      // This draws the goal.
      root.append(
        svg("line", {
          x1: LEFT,
          x2: WIDTH - RIGHT,
          y1: toY(nearestGoal.words),
          y2: toY(nearestGoal.words),
          stroke: INK,
          "stroke-width": 1,
          "stroke-dasharray": "2 3",
        }),
        svg(
          "text",
          { x: WIDTH, y: toY(nearestGoal.words) + 4, "text-anchor": "end", class: "mc-chart-strong" },
          number(nearestGoal.words),
        ),
        svg("text", { x: LEFT, y: toY(nearestGoal.words) + 18 }, `Your goal, by ${longDate(nearestGoal.by)}`),
      );
      root.append(
        svg("polyline", {
          points: steps.map(([time, count]) => `${toX(time).toFixed(1)},${toY(count).toFixed(1)}`).join(" "),
          fill: "none",
          stroke: NEEDED,
          "stroke-width": 2,
          "stroke-linejoin": "round",
          "stroke-linecap": "round",
        }),
        ...(onLine.has(nearestGoal.id)
          ? [
              svg("circle", {
                cx: toX(by),
                cy: toY(nearestGoal.words),
                r: 4,
                fill: NEEDED,
                stroke: SURFACE,
                "stroke-width": 2,
              }),
            ]
          : []),
      );
      if (forecast) {
        const points = forecast
          .filter(([time]) => time <= projectionEnd)
          .map(([time, count]) => `${toX(time).toFixed(1)},${toY(count).toFixed(1)}`)
          .join(" ");
        root.append(
          svg("polyline", {
            points,
            fill: "none",
            stroke: FORECAST,
            "stroke-width": 2,
            "stroke-dasharray": "5 4",
            "stroke-linejoin": "round",
            "stroke-linecap": "round",
          }),
        );
        const extension = (points, from, stroke, opacity, dashes = "5 4") =>
          svg("polyline", {
            points: points
              .filter(([time]) => time >= from)
              .map(([time, count]) => `${toX(time).toFixed(1)},${toY(count).toFixed(1)}`)
              .join(" "),
            fill: "none",
            stroke,
            "stroke-width": dashes === DOTTED ? DOTTED_WIDTH : 2,
            "stroke-dasharray": dashes,
            "stroke-linejoin": "round",
            "stroke-linecap": "round",
            "stroke-opacity": opacity,
          });
        if (deck) root.append(extension(deck.points, projectionEnd, FORECAST, 0.45));
        if (suspended) root.append(extension(suspended.points, suspended.from, SUSPENDED, 1, DOTTED));
        if (deck || suspended) {
          // The tick marks where the goals end and the decks go on.
          const [tx, ty] = [toX(projectionEnd), toY(projected(projectionEnd))];
          root.append(svg("line", { x1: tx, x2: tx, y1: ty - 7, y2: ty + 7, stroke: INK, "stroke-width": 1.5 }));
        }
      } else if (goals.pace > 0) {
        root.append(
          svg("line", {
            x1: toX(today),
            y1: toY(known),
            x2: toX(projectionEnd),
            y2: toY(projected(projectionEnd)),
            stroke: FORECAST,
            "stroke-width": 2,
            "stroke-dasharray": "5 4",
            "stroke-linecap": "round",
          }),
        );
      }
    }
    const line = shown.map(([time, count]) => `${toX(time).toFixed(1)} ${toY(count).toFixed(1)}`).join("L");
    root.append(
      svg("defs", {}, lineGradient("mc-goal-line", { x1: toX(start), x2: toX(today) }), areaGradient("mc-goal-area")),
      svg("path", { d: `M${line}V${toY(0)}H${toX(start)}Z`, fill: "url(#mc-goal-area)" }),
      svg("path", {
        d: `M${line}`,
        fill: "none",
        stroke: "url(#mc-goal-line)",
        "stroke-width": 2.6,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      }),
      svg("circle", { cx: toX(today), cy: toY(known), r: 13, fill: SURFACE, "fill-opacity": 0.6 }),
      svg("circle", { cx: toX(today), cy: toY(known), r: 6.5, fill: LINE }),
    );
    // A missed goal gets a dotted line down to the words known on its date.
    const markerNodes = markers.map((marker) => {
      const cx = toX(marker.t),
        cy = toY(marker.goal.words),
        status = marker.goal.status;
      const group = svg("g", {});
      if (status === "missed") {
        group.append(
          svg("line", {
            x1: cx,
            x2: cx,
            y1: cy,
            y2: toY(marker.goal.missed_known),
            stroke: INK,
            "stroke-width": 1,
            "stroke-dasharray": "2 3",
          }),
        );
      }
      group.append(
        svg(
          "circle",
          status === "reached"
            ? { cx, cy, r: 6, fill: LINE, stroke: SURFACE, "stroke-width": 2 }
            : status === "deck" || status === "suspended"
              ? {
                  cx,
                  cy,
                  r: 4,
                  fill: SURFACE,
                  stroke: status === "deck" ? LINE : SUSPENDED,
                  "stroke-opacity": status === "deck" ? 0.6 : 1,
                  "stroke-width": 2,
                }
              : { cx, cy, r: 5, fill: SURFACE, stroke: status === "missed" ? INK : LINE, "stroke-width": 2 },
        ),
      );
      if (status === "reached") {
        group.append(
          svg("path", {
            d: `M${cx - 2.5},${cy} l1.8,1.8 l3.4,-3.6`,
            fill: "none",
            stroke: SURFACE,
            "stroke-width": 1.6,
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
          }),
        );
      }
      const anchor = cx > WIDTH - RIGHT - 30 ? "end" : cx < LEFT + 30 ? "start" : "middle"; // The label is kept inside the chart.
      // The decks' end can be too close to the end with the suspended cards, so its label goes under its point.
      const crowded =
        status === "deck" &&
        suspended &&
        Math.abs(toX(dayMs(suspended.day)) - cx) < 90 &&
        toY(suspended.words) > cy - 16;
      group.append(
        svg(
          "text",
          { x: cx, y: crowded ? cy + 16 : cy - 10, "text-anchor": anchor },
          status === "deck"
            ? `All cards: ~${number(marker.goal.words)}`
            : status === "suspended"
              ? `With suspended: ~${number(marker.goal.words)}`
              : number(marker.goal.words),
        ),
      );
      group.append(svg("circle", { cx, cy, r: 11, fill: "transparent" })); // A bigger transparent circle is easier to reach with the pointer.
      return [group, marker];
    });
    const shownStatuses = new Set(markers.map((marker) => marker.goal.status));
    // On hover, a line marks the day under the pointer.
    const cursor = svg("line", { y1: TOP, y2: HEIGHT - BOTTOM, stroke: INK, "stroke-width": 1, visibility: "hidden" });
    const dot = svg("circle", { r: 4, fill: LINE, stroke: SURFACE, "stroke-width": 2, visibility: "hidden" });
    const hit = svg("rect", {
      x: LEFT,
      y: TOP,
      width: WIDTH - LEFT - RIGHT,
      height: HEIGHT - TOP - BOTTOM,
      fill: "transparent",
    });
    root.append(cursor, dot, hit, ...markerNodes.map(([group]) => group));
    box.replaceChildren(root);
    const tip = tooltip(box);
    let rootRect = null;
    new ResizeObserver(() => {
      rootRect = null;
    }).observe(root);
    for (const [group, markerNode] of markerNodes) {
      group.addEventListener("pointerenter", () => tip(markerNode.text, toX(markerNode.t) / WIDTH));
      group.addEventListener("pointerleave", () => tip(null));
    }
    hit.addEventListener("pointermove", (pointerEvent) => {
      if (!rootRect) rootRect = root.getBoundingClientRect();
      const rect = rootRect;
      const time =
        start +
        ((((pointerEvent.clientX - rect.left) / rect.width) * WIDTH - LEFT) / (WIDTH - LEFT - RIGHT)) * (end - start);
      const day = Math.round(time / DAY_MS) * DAY_MS;
      let count, text;
      if (day <= today) {
        const point = shown.reduce(
          (best, pt) => (Math.abs(pt[0] - day) < Math.abs(best[0] - day) ? pt : best),
          shown[0],
        );
        [count, text] = [point[1], `${longDate(isoDay(point[0]))} · ${plural(point[1], "known word")}`];
        dot.setAttribute("cx", toX(point[0]));
      } else {
        const beyond = (series) => series && day > (series === suspended ? suspended.from : projectionEnd);
        const along = (series) => pointAt(series.points, Math.min(day, dayMs(series.day)));
        count = beyond(suspended)
          ? along(suspended)
          : beyond(deck)
            ? along(deck)
            : nearestGoal && projecting
              ? Math.min(projected(day), projected(projectionEnd))
              : known;
        const needed = neededAt(day);
        const parts = [];
        if (beyond(deck)) parts.push(`with your decks' cards: ${number(along(deck))}`);
        if (beyond(suspended)) parts.push(`with the suspended ones too: ${number(along(suspended))}`);
        if (!parts.length) parts.push(`${forecast ? "forecast" : "current pace"}: ${number(count)}`);
        text = nearestGoal
          ? `${longDate(isoDay(day))} · ${parts.join(" · ")}${needed !== null ? ` · needed: ${number(needed)}` : ""}`
          : `${longDate(isoDay(day))} · no goal in progress`;
        dot.setAttribute("cx", toX(day));
      }
      dot.setAttribute("cy", toY(count));
      cursor.setAttribute("x1", dot.getAttribute("cx"));
      cursor.setAttribute("x2", dot.getAttribute("cx"));
      cursor.setAttribute("visibility", "visible");
      dot.setAttribute("visibility", "visible");
      tip(text, Number(dot.getAttribute("cx")) / WIDTH);
    });
    hit.addEventListener("pointerleave", () => {
      cursor.setAttribute("visibility", "hidden");
      dot.setAttribute("visibility", "hidden");
      tip(null);
    });
    return { statuses: shownStatuses, deck: Boolean(deck), suspended: suspended ? suspended.cards : 0 }; // The legend needs these.
  }

  // This charts the words that became known each week (Monday to Sunday) of the last 26, and the pace the goal takes.
  function weeksChart(box, goals, WIDTH) {
    const HEIGHT = 160,
      LEFT = 2,
      RIGHT = 50,
      TOP = 14,
      BOTTOM = 26,
      WEEKS = 26;
    const values = new Map(goals.history.map(([day, count]) => [dayMs(day), count]));
    const today = dayMs(goals.today);
    const monday = today - ((new Date(today).getUTCDay() + 6) % 7) * DAY_MS;
    const valueAt = (time) => values.get(time) ?? 0; // This gives the known words at the end of a day, since the history has every day.
    const weeks = [];
    for (let index = WEEKS - 1; index >= 0; index--) {
      const first = monday - index * 7 * DAY_MS,
        last = Math.min(first + 6 * DAY_MS, today);
      weeks.push([first, Math.max(0, valueAt(last) - valueAt(first - DAY_MS))]);
    }
    const needed = goals.needs && goals.needs.needed_pace ? goals.needs.needed_pace * 7 : 0;
    const top = Math.max(needed, ...weeks.map(([, count]) => count), 1) * 1.1;
    const step = niceStep(top, 3);
    const yMax = Math.ceil(top / step) * step;
    const toY = (count) => TOP + (HEIGHT - TOP - BOTTOM) * (1 - count / yMax);
    const slot = (WIDTH - LEFT - RIGHT) / WEEKS,
      bar = Math.max(2, slot - 4);
    const root = svg("svg", {
      viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
      role: "img",
      "aria-label": "Words known each week, the last 26 weeks",
    });
    for (let tick = 0; tick <= yMax; tick += step) {
      root.append(
        svg("line", { x1: LEFT, x2: WIDTH - RIGHT, y1: toY(tick), y2: toY(tick), class: "mc-chart-grid" }),
        svg("text", { x: WIDTH, y: toY(tick) + 4, "text-anchor": "end" }, number(tick)),
      );
    }
    root.append(svg("defs", {}, lineGradient("mc-weeks-bar", { y1: HEIGHT - BOTTOM, y2: TOP })));
    box.replaceChildren(root);
    const tip = tooltip(box);
    weeks.forEach(([first, count], index) => {
      const bx = LEFT + index * slot + (slot - bar) / 2;
      const text = `Week of ${longDate(isoDay(first))} · ${plural(count, "word")}`;
      if (count > 0) {
        const barHeight = HEIGHT - BOTTOM - toY(count),
          radius = Math.min(4, bar / 2, barHeight);
        root.append(
          svg("path", {
            d: `M${bx},${HEIGHT - BOTTOM} V${toY(count) + radius} Q${bx},${toY(count)} ${bx + radius},${toY(count)} H${bx + bar - radius} Q${bx + bar},${toY(count)} ${bx + bar},${toY(count) + radius} V${HEIGHT - BOTTOM} Z`,
            fill: "url(#mc-weeks-bar)",
          }),
        );
      }
      const hit = svg("rect", {
        x: LEFT + index * slot,
        y: TOP,
        width: slot,
        height: HEIGHT - TOP - BOTTOM,
        fill: "transparent",
      });
      hit.addEventListener("pointerenter", () => tip(text, (LEFT + (index + 0.5) * slot) / WIDTH));
      hit.addEventListener("pointerleave", () => tip(null));
      root.append(hit);
      if (index % 4 === 1) {
        root.append(
          svg(
            "text",
            {
              x: LEFT + (index + 0.5) * slot,
              y: HEIGHT - 6,
              "text-anchor": "middle",
            },
            new Date(first).toLocaleDateString(UI_LOCALE, { day: "numeric", month: "short", timeZone: "UTC" }),
          ),
        );
      }
    });
    if (needed) {
      root.append(
        svg("line", {
          x1: LEFT,
          x2: WIDTH - RIGHT,
          y1: toY(needed),
          y2: toY(needed),
          stroke: NEEDED,
          "stroke-width": 2,
          "stroke-linecap": "round",
          "pointer-events": "none",
        }),
        svg("text", { x: WIDTH - RIGHT, y: toY(needed) - 4, "text-anchor": "end" }, `needed: ${number(needed)} a week`),
      );
    }
  }

  return { LINE, NEEDED, FORECAST, SUSPENDED, DOTTED, DOTTED_WIDTH, INK, SURFACE, currentGoal, goalChart, weeksChart };
})();
