// MiningCat home page: choose the language you study, then a screen.
"use strict";

const $ = (id) => document.getElementById(id);

async function api(path, body) {
  const init =
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
          body: JSON.stringify(body),
        };
  const res = await fetch(path, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok)
    throw Object.assign(new Error(data.error || `Request failed (${res.status})`), { title: data.title || "Error" });
  return data;
}

const showError = (err) => MiningCatUI.dialog(err.title || "Error", err.message || String(err));

// The page that sent the user here to choose a language first (see application/study_language.py).
function nextPage() {
  const next = new URLSearchParams(location.search).get("next") || "";
  return /^\/[a-z]+\/[^\s]*$/.test(next) ? next : null;
}

function renderHub(current) {
  $("hub").hidden = false;
  $("picker").hidden = true;
  $("hub-native").textContent = current.native;
  $("hub-native").lang = current.tag;
  $("hub-name").textContent = current.name;
  const converter = $("tile-converter");
  converter.classList.toggle("opacity-50", !current.converter);
  converter.querySelector(".card-text").textContent = current.converter
    ? "Audiobooks, ebooks, videos and games: subtitles, audio, frequency lists."
    : `Not available for ${current.name} yet.`;
  study = current;
  loadInbox();
  syncThenLoadGoal(loadReviews());
  // A language not set up yet (no dictionary or no deck) opens its guided setup (static/onboarding.js).
  MiningCatOnboarding.open(current, { closed: afterOnboarding });
}

// The guided setup may have linked a deck or opened Anki: the reviews and the goal follow.
function afterOnboarding() {
  loadReviews();
  loadGoal();
}

// Word statuses come from Anki and are synced first, so the known words are today's, or the last ones when Anki is closed.
// Only the statuses are synced, and the cards waiting for Anki keep waiting until the user sends them.
// The last plan is shown at once and the new one after the sync, because Anki answers one request at a time.
// The reviews come first, since the sync's many requests would make them wait.
async function syncThenLoadGoal(reviewsLoaded) {
  const shown = loadGoal(true);
  await Promise.all([reviewsLoaded, shown]);
  $("goal-updating").hidden = $("goal").hidden;
  try {
    await api("/api/anki/auto-sync", {});
  } catch {
    // Anki is closed or not set up, so there is nothing to sync.
  }
  await loadGoal();
  $("goal-updating").hidden = true;
  askDeletedWords();
}

// The words whose Anki note was deleted (they lost their status): which ones does the user know?
async function askDeletedWords() {
  if (MiningCatUI.isModalOpen()) return; // During the guided setup, the question waits for next time.
  let words;
  try {
    ({ words } = await api(`/api/anki/deleted-words?language=${encodeURIComponent(study.id)}`));
  } catch {
    return;
  }
  if (!words.length) return;
  $("deleted-all").checked = false;
  $("deleted-list").replaceChildren(
    ...words.map((listedWord) => {
      const item = Object.assign(document.createElement("label"), {
        className: "list-group-item d-flex align-items-center gap-3",
      });
      const box = Object.assign(document.createElement("input"), {
        type: "checkbox",
        className: "form-check-input m-0 flex-shrink-0",
        value: listedWord.id,
      });
      const word = Object.assign(document.createElement("span"), {
        className: "fs-5",
        lang: study.tag,
        textContent: listedWord.expression,
      });
      const detail = Object.assign(document.createElement("span"), {
        className: "small text-body-secondary flex-grow-1",
        textContent: [listedWord.reading, `was ${listedWord.status}`].filter(Boolean).join(" · "),
      });
      item.append(box, word, detail);
      return item;
    }),
  );
  MiningCatUI.showModal($("deleted-modal"));
}

async function saveDeletedWords() {
  const boxes = [...$("deleted-list").querySelectorAll("input")];
  const shown = boxes.map((box) => box.value),
    known = boxes.filter((box) => box.checked).map((box) => box.value);
  try {
    await api("/api/anki/deleted-words", { language: study.id, shown, known });
    MiningCatUI.hideModal($("deleted-modal"));
    loadGoal();
  } catch (err) {
    showError(err);
  }
}

// The words sent from the e-reader, waiting for a card.
async function loadInbox() {
  let counts;
  try {
    ({ counts } = await api("/api/inbox"));
  } catch {
    return;
  }
  const count = counts[study.id] || 0;
  $("inbox-count").textContent = count;
  $("inbox-count").title = `${count} word${count === 1 ? "" : "s"} waiting`;
  $("inbox-count").hidden = !count;
}

// This section handles Anki reviews.

const plural = (count, word) => `${count.toLocaleString(UI_LOCALE)} ${word}${count === 1 ? "" : "s"}`;

// `name`: the language studied, whose decks count.
function reviewsMessage(reviews, name) {
  switch (reviews.state) {
    case "not_started":
      return [
        "alarm",
        `You haven't started your ${name} reviews in Anki yet: ${plural(reviews.due, "card")} due today.`,
      ];
    case "in_progress":
      return [
        "hourglass-split",
        `Keep going: ${plural(reviews.due, "card")} left in your ${name} decks (${reviews.reviewed.toLocaleString(UI_LOCALE)} reviewed today).`,
      ];
    case "done":
      return [
        "check-circle",
        `You're done with your ${name} reviews in Anki for today! ${plural(reviews.reviewed, "card")} reviewed.`,
      ];
    default:
      return ["cup-hot", `Nothing to review in your ${name} decks today.`];
  }
}

function streakText(reviews) {
  if (!reviews.streak)
    return reviews.longest
      ? `No streak right now · longest: ${plural(reviews.longest, "day")}`
      : "Review today to start a streak.";
  const longest = reviews.longest > reviews.streak ? ` · longest: ${plural(reviews.longest, "day")}` : "";
  return `${reviews.streak.toLocaleString(UI_LOCALE)}-day streak${longest}`;
}

// Dates as "YYYY-MM-DD", computed in UTC so that no time zone shifts a day.
const isoDay = (time) => new Date(time).toISOString().slice(0, 10);
const DAY_MS = 86_400_000;
const SVG_NS = "http://www.w3.org/2000/svg";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function svg(tag, attrs, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

// This draws the reviews of each day of a year, one column per week with Monday on top, darker with more reviews.
// Days after today are not drawn.
function heatmap(days, todayIso, year) {
  const CELL = 11,
    GAP = 3,
    STEP = CELL + GAP,
    TOP = 14;
  const today = Date.parse(`${todayIso}T00:00:00Z`);
  const first = Date.UTC(year, 0, 1),
    last = Date.UTC(year, 11, 31);
  const start = first - ((new Date(first).getUTCDay() + 6) % 7) * DAY_MS; // This is the Monday of the week of January 1st.
  const WEEKS = Math.floor((last - start) / DAY_MS / 7) + 1; // A year spans 53 or 54 weeks.
  // The four shades come from the quartiles of the year's days with reviews.
  const counts = Object.entries(days)
    .filter(([day, count]) => count > 0 && day.startsWith(`${year}-`))
    .map(([, item]) => item)
    .sort((left, right) => left - right);
  const quartile = (fraction) => counts[Math.min(counts.length - 1, Math.floor(fraction * counts.length))] || 0;
  const limits = [quartile(0.25), quartile(0.5), quartile(0.75)];
  const shade = (count) => (count <= 0 ? 0 : 1 + limits.filter((limit) => count > limit).length);
  const FILL = ["var(--bs-secondary-bg)", ".3", ".55", ".8", "1"];
  // The --mc-week hue (theme.css) goes from 0 to 52, from red in January to violet in December.
  const hue = (week) => Math.round((week * 52) / (WEEKS - 1));
  const style = (level, week) =>
    level ? `fill: var(--mc-heatmap-cell); fill-opacity: ${FILL[level]}; --mc-week: ${hue(week)}` : `fill: ${FILL[0]}`;

  const root = svg("svg", {
    viewBox: `0 0 ${WEEKS * STEP - GAP} ${TOP + 7 * STEP - GAP}`,
    role: "img",
    "aria-label": `Anki reviews per day in ${year}`,
    class: "d-block w-100 h-auto",
  });
  let month = null;
  for (let week = 0; week < WEEKS; week++) {
    // The month of the week's first day in the year is written over its first week.
    const monday = Math.max(start + week * 7 * DAY_MS, first);
    if (new Date(monday).getUTCMonth() !== month) {
      month = new Date(monday).getUTCMonth();
      if (week < WEEKS - 2)
        root.append(
          svg(
            "text",
            { x: week * STEP, y: 9, style: "fill: var(--bs-secondary-color); font-size: 9px" },
            MONTHS[month],
          ),
        );
    }
    for (let day = 0; day < 7; day++) {
      const time = start + (week * 7 + day) * DAY_MS;
      if (time > today || time > last) break;
      if (time < first) continue;
      const iso = isoDay(time);
      const count = days[iso] || 0;
      const date = new Date(time).toLocaleDateString(UI_LOCALE, {
        weekday: "short",
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "UTC",
      });
      root.append(
        svg(
          "rect",
          {
            x: week * STEP,
            y: TOP + day * STEP,
            width: CELL,
            height: CELL,
            rx: 2,
            class: "mc-heatmap-cell",
            style: style(shade(count), week),
          },
          svg("title", {}, `${count ? plural(count, "review") : "No review"} · ${date}`),
        ),
      );
    }
  }
  return root;
}

let study = null; // Only the decks of the studied language ({id, name...}) count.
let reviewsShown = null; // This keeps the last reviews read ({today, days...}) and the year of the heatmap.
let heatmapYear = null;

// The heatmap of a year, with its buttons: the year before when it has reviews, this year, the year after up to this one.
function showYear(year) {
  const reviews = reviewsShown;
  const thisYear = Number(reviews.today.slice(0, 4));
  heatmapYear = year;
  $("reviews-history-title").textContent = `Your ${study.name} reviews in ${year}`;
  $("reviews-heatmap").replaceChildren(heatmap(reviews.days, reviews.today, year));
  $("reviews-year-prev").disabled = !Object.keys(reviews.days).some((day) => day < `${year}-01-01`);
  $("reviews-year-current").disabled = year === thisYear;
  $("reviews-year-next").disabled = year >= thisYear;
}

function reviewsNotice(text) {
  const message = $("reviews-message");
  message.className = "small text-body-secondary m-0";
  message.textContent = text;
  $("reviews-streak").textContent = "";
  $("reviews").hidden = false;
  $("reviews-history").hidden = true;
}

async function loadReviews() {
  if (!study) return;
  $("reviews-loading").hidden = !$("reviews").hidden; // The loading note shows only the first time, when nothing is shown yet.
  let reviews;
  try {
    reviews = await api(`/api/anki/reviews?language=${encodeURIComponent(study.id)}`);
  } catch {
    return;
  } finally {
    $("reviews-loading").hidden = true;
  }
  if (!reviews.linked)
    return reviewsNotice(`Link your ${study.name} decks in Settings › Anki to see your reviews and your streak here.`);
  if (!reviews.connected)
    return reviewsNotice(`Open Anki (with AnkiConnect) to see your ${study.name} reviews and your streak here.`);
  const [icon, text] = reviewsMessage(reviews, study.name);
  const message = $("reviews-message");
  message.className = `m-0${reviews.state === "not_started" ? " fw-semibold" : ""}`;
  message.replaceChildren(MiningCatUI.icon(icon, "text-primary-emphasis me-2"), text);
  $("reviews-streak").replaceChildren(
    ...(reviews.streak ? [MiningCatUI.icon("fire", "me-1")] : []),
    streakText(reviews),
  );
  $("reviews").hidden = false;
  $("reviews-history-decks").textContent = reviews.decks.join(" · ");
  reviewsShown = reviews;
  showYear(heatmapYear ?? Number(reviews.today.slice(0, 4)));
  $("reviews-history").hidden = false;
}

// This section handles the vocabulary goal (Settings › User preferences).

const dayMs = (iso) => Date.parse(`${iso}T00:00:00Z`);
const longDate = (iso) =>
  new Date(dayMs(iso)).toLocaleDateString(UI_LOCALE, {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
const fmt = (value) => Math.round(value).toLocaleString(UI_LOCALE);

// A round step for an axis going up to `max`, with about `ticks` lines.
function niceStep(max, ticks = 4) {
  const raw = Math.max(1, max / ticks),
    power = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 2.5, 5, 10].map((multiplier) => multiplier * power).find((step) => step >= raw);
}

function tooltip(box) {
  const tip = Object.assign(document.createElement("div"), { className: "mc-chart-tip" });
  tip.hidden = true;
  box.append(tip);
  return (text, xRatio) => {
    tip.hidden = text === null;
    if (text === null) return;
    tip.textContent = text;
    const left = xRatio * box.clientWidth;
    tip.style.left = `${Math.min(Math.max(0, left - tip.offsetWidth / 2), box.clientWidth - tip.offsetWidth)}px`;
  };
}

const LINE = "var(--mc-heatmap)",
  NEEDED = "var(--bs-secondary-color)",
  // The decks' new cards suspended: a colour apart from LINE for every colour vision (theme.css).
  // Their line is dotted, not dashed, so as not to be told by its colour alone.
  SUSPENDED = "var(--mc-chart-more)",
  DOTTED = "0.1 4.5",
  DOTTED_WIDTH = 2.6,
  GRID = "var(--bs-border-color)",
  INK = "var(--bs-secondary-color)";

const currentGoal = (goals) => (goals.plans && goals.plans.length ? goals.plans[0].goal : null); // This returns the nearest goal to come.

// This charts the known words of each day, then the forecast and the pace needed (grey) to reach every goal to come.
// The forecast is dashed and comes from Anki (the words in learning and the decks' new card limit), else from the current pace.
// Without the user's own measure of card delay, the last `lag` days before the nearest goal are shaded, since cards first seen then come too late.
// Other goals are points, filled when reached, hollow when missed or still to come.
// When the decks hold more new cards than the goals need, the forecast goes on, fainter, past a tick where the last goal is reached.
// With the new cards suspended too, it goes on dotted, in the SUSPENDED colour.
function goalChart(box, goals) {
  const WIDTH = 640,
    HEIGHT = 220,
    LEFT = 46,
    RIGHT = 12,
    TOP = 10,
    BOTTOM = 22;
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
  // The same with the suspended new cards too, seen once the others are.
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
          text: `Goal missed: ${plural(goal.words, "word")} by ${longDate(goal.by)}, ${fmt(goal.missed_known)} known that day`,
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
    class: "d-block w-100 h-auto",
    role: "img",
    "aria-label": `Known words over time, ${fmt(known)} today${nearestGoal ? `, goal ${fmt(nearestGoal.words)} by ${longDate(nearestGoal.by)}` : ""}`,
  });
  for (let tick = 0; tick <= yMax; tick += step) {
    root.append(
      svg("line", { x1: LEFT, x2: WIDTH - RIGHT, y1: toY(tick), y2: toY(tick), stroke: GRID, "stroke-width": 1 }),
      svg(
        "text",
        { x: LEFT - 6, y: toY(tick) + 3, "text-anchor": "end", style: `fill: ${INK}; font-size: 10px` },
        fmt(tick),
      ),
    );
  }
  for (let index = 0; index <= 4; index++) {
    const time = start + ((end - start) * index) / 4;
    const label = new Date(time).toLocaleDateString(UI_LOCALE, { month: "short", year: "2-digit", timeZone: "UTC" });
    root.append(
      svg(
        "text",
        {
          x: toX(time),
          y: HEIGHT - 6,
          "text-anchor": index === 0 ? "start" : index === 4 ? "end" : "middle",
          style: `fill: ${INK}; font-size: 10px`,
        },
        label,
      ),
    );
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
          style: "fill: var(--bs-secondary-bg)",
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
        { x: LEFT + 4, y: toY(nearestGoal.words) - 4, style: `fill: ${INK}; font-size: 10px` },
        `Goal: ${fmt(nearestGoal.words)}`,
      ),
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
              stroke: "var(--bs-body-bg)",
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
          stroke: LINE,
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
      if (deck) root.append(extension(deck.points, projectionEnd, LINE, 0.45));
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
          stroke: LINE,
          "stroke-width": 2,
          "stroke-dasharray": "5 4",
          "stroke-linecap": "round",
        }),
      );
    }
  }
  root.append(
    svg("polyline", {
      points: shown.map(([time, count]) => `${toX(time).toFixed(1)},${toY(count).toFixed(1)}`).join(" "),
      fill: "none",
      stroke: LINE,
      "stroke-width": 2,
      "stroke-linejoin": "round",
    }),
    svg("circle", { cx: toX(today), cy: toY(known), r: 4, fill: LINE, stroke: "var(--bs-body-bg)", "stroke-width": 2 }),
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
          ? { cx, cy, r: 6, fill: LINE, stroke: "var(--bs-body-bg)", "stroke-width": 2 }
          : status === "deck" || status === "suspended"
            ? {
                cx,
                cy,
                r: 4,
                fill: "var(--bs-body-bg)",
                stroke: status === "deck" ? LINE : SUSPENDED,
                "stroke-opacity": status === "deck" ? 0.6 : 1,
                "stroke-width": 2,
              }
            : { cx, cy, r: 5, fill: "var(--bs-body-bg)", stroke: status === "missed" ? INK : LINE, "stroke-width": 2 },
      ),
    );
    if (status === "reached") {
      group.append(
        svg("path", {
          d: `M${cx - 2.5},${cy} l1.8,1.8 l3.4,-3.6`,
          fill: "none",
          stroke: "var(--bs-body-bg)",
          "stroke-width": 1.6,
          "stroke-linecap": "round",
          "stroke-linejoin": "round",
        }),
      );
    }
    const anchor = cx > WIDTH - RIGHT - 16 ? "end" : cx < LEFT + 16 ? "start" : "middle"; // The label is kept inside the chart.
    // The decks' end, too close to the end with the suspended cards: its label goes under its point.
    const crowded =
      status === "deck" && suspended && Math.abs(toX(dayMs(suspended.day)) - cx) < 90 && toY(suspended.words) > cy - 16;
    group.append(
      svg(
        "text",
        { x: cx, y: crowded ? cy + 16 : cy - 10, "text-anchor": anchor, style: `fill: ${INK}; font-size: 10px` },
        status === "deck"
          ? `All cards: ~${fmt(marker.goal.words)}`
          : status === "suspended"
            ? `With suspended: ~${fmt(marker.goal.words)}`
            : fmt(marker.goal.words),
      ),
    );
    group.append(svg("circle", { cx, cy, r: 11, fill: "transparent" })); // A bigger transparent circle is easier to reach with the pointer.
    return [group, marker];
  });
  const shownStatuses = new Set(markers.map((marker) => marker.goal.status));
  // On hover, a line marks the day under the pointer.
  const cursor = svg("line", { y1: TOP, y2: HEIGHT - BOTTOM, stroke: INK, "stroke-width": 1, visibility: "hidden" });
  const dot = svg("circle", { r: 4, fill: LINE, stroke: "var(--bs-body-bg)", "stroke-width": 2, visibility: "hidden" });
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
  for (const [group, markerNode] of markerNodes) {
    group.addEventListener("pointerenter", () => tip(markerNode.text, toX(markerNode.t) / WIDTH));
    group.addEventListener("pointerleave", () => tip(null));
  }
  hit.addEventListener("pointermove", (pointerEvent) => {
    const rect = root.getBoundingClientRect();
    const time =
      start +
      ((((pointerEvent.clientX - rect.left) / rect.width) * WIDTH - LEFT) / (WIDTH - LEFT - RIGHT)) * (end - start);
    const day = Math.round(time / DAY_MS) * DAY_MS;
    let count, text;
    if (day <= today) {
      const point = shown.reduce((best, pt) => (Math.abs(pt[0] - day) < Math.abs(best[0] - day) ? pt : best), shown[0]);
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
      if (beyond(deck)) parts.push(`with your decks' cards: ${fmt(along(deck))}`);
      if (beyond(suspended)) parts.push(`with the suspended ones too: ${fmt(along(suspended))}`);
      if (!parts.length) parts.push(`${forecast ? "forecast" : "current pace"}: ${fmt(count)}`);
      text = nearestGoal
        ? `${longDate(isoDay(day))} · ${parts.join(" · ")}${needed !== null ? ` · needed: ${fmt(needed)}` : ""}`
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

// The words that became known each week (Monday to Sunday) of the last 26, and the pace the goal takes.
function weeksChart(box, goals) {
  const WIDTH = 640,
    HEIGHT = 140,
    LEFT = 46,
    RIGHT = 12,
    TOP = 10,
    BOTTOM = 22,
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
    class: "d-block w-100 h-auto",
    role: "img",
    "aria-label": "Words known each week, the last 26 weeks",
  });
  for (let tick = 0; tick <= yMax; tick += step) {
    root.append(
      svg("line", { x1: LEFT, x2: WIDTH - RIGHT, y1: toY(tick), y2: toY(tick), stroke: GRID, "stroke-width": 1 }),
      svg(
        "text",
        { x: LEFT - 6, y: toY(tick) + 3, "text-anchor": "end", style: `fill: ${INK}; font-size: 10px` },
        fmt(tick),
      ),
    );
  }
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
          fill: LINE,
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
            style: `fill: ${INK}; font-size: 10px`,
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
      svg(
        "text",
        { x: WIDTH - RIGHT, y: toY(needed) - 4, "text-anchor": "end", style: `fill: ${INK}; font-size: 10px` },
        `needed: ${fmt(needed)} a week`,
      ),
    );
  }
  box.prepend(root);
}

// A goal tile shows a label, a value, a sentence when there is something to tell (else ""), and its figures as [label, value] rows.
// A row without a value is not shown.
function statTile(label, value, note, rows = []) {
  const col = Object.assign(document.createElement("div"), { className: "col" });
  const tile = Object.assign(document.createElement("div"), { className: "h-100 border rounded p-3 vstack gap-1" });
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
        Object.assign(document.createElement("dt"), { className: "fw-normal text-body-secondary", textContent: term }),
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

// A line of the legend: `dashed` is true for the dashes of the forecast, or a dash pattern (DOTTED).
function legendItem(color, dashed, text, opacity = 1) {
  const item = Object.assign(document.createElement("span"), { className: "d-inline-flex align-items-center gap-1" });
  item.append(
    svg(
      "svg",
      { width: 18, height: 6, "aria-hidden": "true" },
      svg("line", {
        x1: 1,
        x2: 17,
        y1: 3,
        y2: 3,
        stroke: color,
        "stroke-width": dashed === DOTTED ? DOTTED_WIDTH : 2,
        "stroke-linecap": "round",
        ...(dashed ? { "stroke-dasharray": dashed === true ? "4 3" : dashed } : {}),
        ...(opacity < 1 ? { "stroke-opacity": opacity } : {}),
      }),
    ),
    text,
  );
  return item;
}

function legendMarker(style, text) {
  const item = Object.assign(document.createElement("span"), { className: "d-inline-flex align-items-center gap-1" });
  item.append(
    svg(
      "svg",
      { width: 12, height: 12, "aria-hidden": "true" },
      svg("circle", { cx: 6, cy: 6, r: 4.5, "stroke-width": 1.8, stroke: "none", ...style }),
    ),
    text,
  );
  return item;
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
  const shortName = (plan) => `${fmt(plan.goal.words)} by ${longDate(plan.goal.by)}`;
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
            plan.too_late ? "too late" : plan[key] === null ? null : fmt(plan[key]),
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
        `${fmt(plan.goal.words)} words`,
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
          ["Your decks' limit", fmt(firstPlan.deck_new_per_day)],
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
    cards = statTile("New cards a day", fmt(needs.new_per_day), sentence(note, raise, tooLate, noDeck), [
      ...perGoal("new_per_day"),
      // The count relies on the words in learning, and the hard and recent ones will not all be known by then.
      [`Words in learning known by ${longDate(plan.goal.by)}`, fmt(plan.learning)],
      ["Words in learning known later", plan.learning_later ? fmt(plan.learning_later) : null],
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
    mine = statTile("Cards to mine a day", needs.mine_per_day === null ? "–" : fmt(needs.mine_per_day), why, [
      ...perGoal("mine_per_day"),
      ["New cards waiting", fmt(firstPlan.backlog)],
      ["Days of them at your decks' limit", firstPlan.backlog_days !== null ? fmt(firstPlan.backlog_days) : null],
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
      href: "/settings/#preferences",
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
        `Your goal of ${plural(recent.words, "word")} by ${longDate(recent.by)} wasn't reached: you knew ${fmt(recent.missed_known)} that day (${share}%). ${since} `,
        next || link("Set a new goal"),
      ],
    ];
  }
  if (!nearestGoal) return ["alert-secondary", "flag", ["No goal in progress. ", link("Set your next goal")]];
  return null;
}

// Confetti fall on the day a goal is reached, once per page and goal, and not with reduced motion.
// Only the new plan counts, since the cached one's today may be another day.
const celebrated = new Set();

function celebrate(goals) {
  const reached = goals.goals.filter(
    (goal) => goal.reached_on === goals.today && !celebrated.has(`${study.id}/${goal.id}`),
  );
  if (!reached.length) return;
  reached.forEach((goal) => {
    celebrated.add(`${study.id}/${goal.id}`);
  });
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  canvas.style.cssText = "position: fixed; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 2000";
  document.body.append(canvas);
  const ctx = canvas.getContext("2d");
  const fit = () => {
    // The canvas is sized for sharp Retina screens and covers the whole window even after a resize.
    canvas.width = Math.round(innerWidth * devicePixelRatio);
    canvas.height = Math.round(innerHeight * devicePixelRatio);
  };
  fit();
  addEventListener("resize", fit);
  const colors = ["#f94144", "#f8961e", "#f9c74f", "#90be6d", "#43aa8b", "#577590", "#c77dff"];
  const pieces = Array.from({ length: 180 }, () => ({
    x: innerWidth * (0.2 + Math.random() * 0.6),
    y: innerHeight * 0.3,
    vx: (Math.random() - 0.5) * 14,
    vy: -6 - Math.random() * 12,
    size: 6 + Math.random() * 6,
    angle: Math.random() * Math.PI,
    spin: (Math.random() - 0.5) * 0.3,
    color: colors[Math.floor(Math.random() * colors.length)],
  }));
  // Timing starts at the first frame, since a background tab has none, and moves by elapsed 60 Hz frames, at most 3.
  // This keeps the pieces from jumping after a pause, whatever the screen's refresh rate.
  const DURATION = 5000;
  let start, last;
  const frame = (now) => {
    start ??= now;
    const elapsed = now - start,
      step = Math.min(3, (now - (last ?? now - 1000 / 60)) / (1000 / 60));
    last = now;
    ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
    ctx.clearRect(0, 0, innerWidth, innerHeight);
    ctx.globalAlpha = Math.max(0, Math.min(1, (DURATION - elapsed) / 1000));
    for (const piece of pieces) {
      piece.vy += 0.3 * step;
      piece.vx *= 0.99 ** step;
      piece.x += piece.vx * step;
      piece.y += piece.vy * step;
      piece.angle += piece.spin * step;
      ctx.save();
      ctx.translate(piece.x, piece.y);
      ctx.rotate(piece.angle);
      ctx.fillStyle = piece.color;
      ctx.fillRect(-piece.size / 2, -piece.size / 4, piece.size, piece.size / 2);
      ctx.restore();
    }
    if (elapsed < DURATION) requestAnimationFrame(frame);
    else {
      canvas.remove();
      removeEventListener("resize", fit);
    }
  };
  requestAnimationFrame(frame);
}

// The figures under the goal's counts: folded or not, for all three at once, remembered in the browser.
const DETAILS_KEY = "miningcat.goal-details";

function showDetails(shown) {
  $("goal-stats").classList.toggle("mc-goal-folded", !shown);
  $("goal-details").setAttribute("aria-expanded", String(shown));
  $("goal-details").querySelector("i").className = `bi bi-chevron-${shown ? "up" : "down"}`;
  $("goal-details").querySelector("span").textContent = shown ? "Hide details" : "Show details";
  try {
    localStorage.setItem(DETAILS_KEY, shown ? "1" : "0");
  } catch {
    // When storage is blocked, the details are folded next time.
  }
}

// With `cached`, the last plan is shown at once, because a new one takes seconds to read from Anki.
async function loadGoal(cached = false) {
  if (!study) return;
  const language = study.id;
  $("goal-loading").hidden = !($("goal").hidden && $("goal-intro").hidden); // The loading note shows only the first time, when nothing is shown yet.
  let goals;
  try {
    goals = await api(`/api/goals/plan?language=${encodeURIComponent(language)}${cached ? "&cached=1" : ""}`);
  } catch {
    return;
  } finally {
    $("goal-loading").hidden = true;
  }
  if (!study || study.id !== language) return; // Another language was chosen meanwhile.
  $("goal-intro").hidden = goals.goals.length > 0;
  if (!goals.goals.length) {
    $("goal").hidden = true;
    return;
  }
  const nearestGoal = currentGoal(goals),
    firstPlan = goals.plans[0];
  const known = goals.history[goals.history.length - 1][1];
  const banner = goalBanner(goals, known);
  $("goal-banner").hidden = !banner;
  if (banner) {
    const [kind, icon, content] = banner;
    $("goal-banner").className = `alert ${kind} d-flex align-items-start gap-2 small m-0`;
    const iconNode = Object.assign(document.createElement("i"), { className: `bi bi-${icon}` });
    iconNode.setAttribute("aria-hidden", "true");
    const text = document.createElement("span");
    text.append(...content.filter(Boolean));
    $("goal-banner").replaceChildren(iconNode, text);
  }
  $("goal-current").hidden = !nearestGoal;
  if (nearestGoal) {
    const share = Math.min(100, Math.round((100 * known) / nearestGoal.words));
    $("goal-title").textContent =
      `Your goal: ${plural(nearestGoal.words, `${study.name} word`)} by ${longDate(nearestGoal.by)} · ${fmt(known)} known (${share}%)`;
    $("goal-progress").setAttribute("aria-valuenow", share);
    $("goal-progress").firstElementChild.style.width = `${share}%`;
    $("goal-stats").replaceChildren(...goalStats(goals));
  } else {
    $("goal-title").textContent = `Your ${study.name} words: ${fmt(known)} known`;
  }
  $("goal").hidden = false; // The chart is drawn once visible, since its tooltips need the box's width.
  const { statuses: shownStatuses, deck, suspended } = goalChart($("goal-chart"), goals);
  $("goal-weeks").replaceChildren();
  weeksChart($("goal-weeks"), goals);
  const legend = [legendItem(LINE, false, "Known words")];
  if (nearestGoal)
    legend.push(
      legendItem(
        LINE,
        true,
        goals.forecast ? `Forecast at ${plural(firstPlan.deck_new_per_day, "new card")} a day` : "At your current pace",
      ),
      ...(deck ? [legendItem(LINE, true, "Then the rest of your decks' cards", 0.45)] : []),
      ...(suspended ? [legendItem(SUSPENDED, DOTTED, `With your ${plural(suspended, "suspended new card")} too`)] : []),
      legendItem(NEEDED, false, goals.plans.length > 1 ? "The pace your goals take" : "The pace your goal takes"),
    );
  if (shownStatuses.has("reached")) legend.push(legendMarker({ fill: LINE }, "Goal reached"));
  if (shownStatuses.has("missed")) legend.push(legendMarker({ fill: "var(--bs-body-bg)", stroke: INK }, "Goal missed"));
  if (shownStatuses.has("active")) legend.push(legendMarker({ fill: "var(--bs-body-bg)", stroke: LINE }, "Next goal"));
  $("goal-legend").replaceChildren(...legend);
  $("goal-note").hidden = !nearestGoal;
  if (nearestGoal) {
    const share = (fraction) => `${Math.round(fraction * 100)}%`,
      maturity = goals.maturity;
    $("goal-note").textContent =
      (maturity
        ? `Of your new cards, ${share(maturity.at_once)} are known at once (answered Easy), ${share(maturity.week)} within a week, ${share(maturity.month)} within a month and ${share(maturity.final)} in the end: measured on your Anki cards of the last year.`
        : `A new card takes about ${plural(firstPlan.lag, "day")} to be known (shaded before the goal's date), and ${Math.round(firstPlan.success * 100)}% of them get there: ` +
          (firstPlan.measured
            ? "measured on your Anki cards."
            : "usual values, until you've reviewed enough cards in Anki.")) +
      " Known words are counted from your words and your Anki reviews.";
  }
  if (!cached) celebrate(goals);
}

function renderPicker(languages, current) {
  $("hub").hidden = true;
  $("picker").hidden = false;
  $("languages").replaceChildren(
    ...languages.map((language) => {
      // Each line covers one thing: the language's dictionaries, its frequency lists, or the user's words.
      const lines = [
        language.dictionaries ? `${language.dictionaries} dictionar${language.dictionaries > 1 ? "ies" : "y"}` : "",
        language.frequency_lists
          ? `${language.frequency_lists} frequency list${language.frequency_lists > 1 ? "s" : ""}`
          : "",
        language.words ? `${language.words.toLocaleString(UI_LOCALE)} words` : "",
      ];
      const button = document.createElement("button");
      button.type = "button";
      button.className = `btn btn-outline-primary w-100 h-100 text-start d-flex flex-column p-3${current && current.id === language.id ? " active" : ""}`;
      const native = Object.assign(document.createElement("span"), {
        className: "fs-4 lh-sm",
        lang: language.tag,
        textContent: language.native,
      });
      const name = Object.assign(document.createElement("strong"), { textContent: language.name });
      // A blank line keeps every card as tall as the others.
      const stats = lines.map((text) =>
        Object.assign(document.createElement("small"), { className: "opacity-75", textContent: text || " " }),
      );
      button.append(native, name, ...stats);
      button.addEventListener("click", () => choose(language.id));
      const col = Object.assign(document.createElement("div"), { className: "col" });
      col.append(button);
      return col;
    }),
  );
}

async function choose(id) {
  try {
    const { current } = await api("/api/profile", { language: id });
    const next = nextPage();
    if (next) {
      location.href = next;
      return;
    }
    history.replaceState(null, "", "/");
    renderHub(current);
  } catch (err) {
    showError(err);
  }
}

// This section handles updates (blueprints/updates.py).
const UPDATE_POLL_MS = 2000;
const UPDATE_WAIT_MS = 15 * 60 * 1000; // Pip can take minutes, but past this, something went wrong.

function showUpdateMessage(title, message) {
  $("update").hidden = false;
  $("update-title").textContent = title;
  $("update-message").textContent = message;
  $("update-details").hidden = true;
  $("update-button").hidden = true;
}

function setUpdating(updating) {
  const button = $("update-button");
  button.disabled = updating;
  button.querySelector(".spinner-border").hidden = !updating;
  button.querySelector(".bi").hidden = updating;
  button.querySelector("span:last-child").textContent = updating ? "Updating…" : "Update";
}

function showUpdate(update) {
  // The portable release tells its version (and its CHANGELOG's entries), a clone its new commits.
  $("update-title").textContent = update.release
    ? `MiningCat ${update.target} is available`
    : "A new version of MiningCat is available";
  $("update-message").textContent = update.release
    ? `You have ${update.current}. What's new:`
    : update.commits === 1
      ? "1 change since your version."
      : `${update.commits} changes since your version.`;
  $("update-changes").replaceChildren(
    ...update.changes.map((subject) => Object.assign(document.createElement("li"), { textContent: subject })),
  );
  if (!update.release && update.changes.length < update.commits) {
    $("update-changes").append(
      Object.assign(document.createElement("li"), { textContent: "…", className: "list-unstyled" }),
    );
  }
  $("update-details").hidden = false;
  $("update-button").hidden = false;
  setUpdating(false);
  $("update").hidden = false;
}

// This polls the update until it is over: the server stops, then a new one answers and the page reloads with its code.
// The `server` argument is the id of the server being updated.
async function followUpdate(server) {
  $("update").hidden = false;
  $("update-title").textContent = "Updating MiningCat…";
  $("update-message").textContent =
    "MiningCat then starts again (installing new packages can take a few minutes: see the terminal).";
  setUpdating(true);
  const until = Date.now() + UPDATE_WAIT_MS;
  while (Date.now() < until) {
    await new Promise((resolve) => setTimeout(resolve, UPDATE_POLL_MS));
    let update;
    try {
      update = await api("/api/update");
    } catch {
      continue; // The server stopped and is starting again.
    }
    if (update.server !== server) {
      location.reload();
      return;
    }
    if (update.status === "updating" || update.status === "restarting") continue;
    if (update.status === "failed") showError({ title: "Update failed", message: update.error });
    loadUpdate(); // The update failed, or it is over and another tab told the user.
    return;
  }
  showUpdateMessage(
    "MiningCat doesn't answer",
    "The update takes too long, or MiningCat didn't start again (installing its packages failed?): see its terminal.",
  );
}

async function loadUpdate() {
  let update;
  try {
    update = await api("/api/update");
  } catch {
    return; // Without an answer, no banner is shown.
  }
  if (update.status === "updating" || update.status === "restarting") followUpdate(update.server);
  else if (update.status === "failed") {
    showError({ title: "Update failed", message: update.error });
    loadUpdate();
  } else if (update.available) showUpdate(update);
  else $("update").hidden = true;
}

async function runUpdate() {
  try {
    const answer = await api("/api/update", {});
    followUpdate(answer.server);
  } catch (err) {
    showError(err);
  }
}

async function init() {
  $("update-button").addEventListener("click", runUpdate);
  loadUpdate();
  setupAchievementsOffer();
  $("deleted-save").addEventListener("click", saveDeletedWords);
  $("deleted-all").addEventListener("change", (event) => {
    for (const box of $("deleted-list").querySelectorAll("input")) box.checked = event.target.checked;
  });
  $("goal-details").addEventListener("click", () => showDetails($("goal-stats").classList.contains("mc-goal-folded")));
  try {
    if (localStorage.getItem(DETAILS_KEY) === "1") showDetails(true);
  } catch {
    // When storage is blocked, the details stay folded.
  }
  $("reviews-year-prev").addEventListener("click", () => showYear(heatmapYear - 1));
  $("reviews-year-current").addEventListener("click", () => showYear(Number(reviewsShown.today.slice(0, 4))));
  $("reviews-year-next").addEventListener("click", () => showYear(heatmapYear + 1));
  try {
    const { current, languages } = await api("/api/profile");
    if (current) renderHub(current);
    else renderPicker(languages, null);
    $("change-language").addEventListener("click", () => renderPicker(languages, study));
    $("open-onboarding").addEventListener("click", () =>
      MiningCatOnboarding.open(study, { force: true, closed: afterOnboarding }),
    );
  } catch (err) {
    showError(err);
  }
}

// The home page asks once whether the user wants achievements (application/achievements.py), off until then.
function setupAchievementsOffer() {
  for (const button of document.querySelectorAll("[data-mc-achievements-offer]")) {
    button.addEventListener("click", async () => {
      const choice = button.getAttribute("data-mc-achievements-offer");
      try {
        await api("/api/preferences", { achievements: choice });
      } catch (err) {
        showError(err);
        return;
      }
      $("achievements-offer").remove();
      document.documentElement.dataset.mcAchievements = choice;
      $("open-achievements").hidden = choice !== "on";
      if (choice === "on") MiningCatUI.checkAchievements();
    });
  }
}

document.addEventListener("DOMContentLoaded", init);
// Back from Anki: the reviews made meanwhile show up.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && !$("hub").hidden) {
    loadReviews();
    loadInbox();
    loadGoal();
  }
});
