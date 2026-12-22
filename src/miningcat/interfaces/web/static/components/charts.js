// These are the building blocks of the charts, styled by charts.css: SVG nodes, gradients, tooltips, legends, a ball, jellies and a heatmap.
"use strict";

window.MiningCatCharts = (() => {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"].map((month) =>
    translate(`charts.${month}`),
  );
  const { DAY_MS, isoDay, number } = MiningCatFormat;

  function svg(tag, attrs, ...children) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    node.append(...children);
    return node;
  }

  function element(tag, className, ...children) {
    const node = Object.assign(document.createElement(tag), { className });
    node.append(...children);
    return node;
  }

  // This makes the gradient of the charts' lines, in the user's colours, from one point to another of the drawing.
  function lineGradient(id, { x1 = 0, y1 = 0, x2 = 0, y2 = 0 }) {
    return svg(
      "linearGradient",
      { id, gradientUnits: "userSpaceOnUse", x1, y1, x2, y2 },
      svg("stop", { offset: 0, class: "mc-chart-from" }),
      svg("stop", { offset: 0.55, class: "mc-chart-through" }),
      svg("stop", { offset: 1, class: "mc-chart-to" }),
    );
  }

  // The gradient under a line fades down to nothing.
  function areaGradient(id) {
    return svg(
      "linearGradient",
      { id, x1: 0, y1: 0, x2: 0, y2: 1 },
      svg("stop", { offset: 0, class: "mc-chart-through", "stop-opacity": 0.32 }),
      svg("stop", { offset: 0.6, class: "mc-chart-from", "stop-opacity": 0.16 }),
      svg("stop", { offset: 1, class: "mc-chart-from", "stop-opacity": 0 }),
    );
  }

  // This gives a round step for an axis going up to `max`, with about `ticks` lines.
  function niceStep(max, ticks = 4) {
    const raw = Math.max(1, max / ticks),
      power = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 2.5, 5, 10].map((multiplier) => multiplier * power).find((step) => step >= raw);
  }

  function tooltip(box) {
    const tip = element("div", "mc-chart-tip");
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

  // This calls `draw(width)` now and each time the width of the box changes, so that the texts keep their size.
  const observers = new WeakMap();
  function responsive(box, draw) {
    observers.get(box)?.disconnect();
    let width = 0;
    const observer = new ResizeObserver(() => {
      if (!box.clientWidth || box.clientWidth === width) return;
      width = box.clientWidth;
      draw(width);
    });
    observers.set(box, observer);
    observer.observe(box);
  }

  function legendItem(text, width, ...shapes) {
    return element("span", "", svg("svg", { width, height: 12, "aria-hidden": "true" }, ...shapes), text);
  }

  const legendLine = (text, attrs) =>
    legendItem(
      text,
      18,
      svg("line", { x1: 1, x2: 17, y1: 6, y2: 6, "stroke-width": 2, "stroke-linecap": "round", ...attrs }),
    );
  const legendPoint = (text, attrs) =>
    legendItem(text, 12, svg("circle", { cx: 6, cy: 6, r: 4.5, "stroke-width": 1.8, stroke: "none", ...attrs }));

  // This draws a glass ball filled with syrup up to `share` (0 to 1), with a value and a label inside.
  function ball(box, { share, value, label }) {
    const SIZE = 148,
      CENTER = SIZE / 2,
      INSIDE = 67;
    const filled = Math.min(1, share);
    const circle = { cx: CENTER, cy: CENTER };
    const surface = CENTER + INSIDE - filled * INSIDE * 2;
    const wave = filled < 1 ? 8 : 0; // A full ball has no waves, which would leave a gap at the top.
    const syrup = `M0 ${surface}Q${SIZE / 4} ${surface - wave} ${CENTER} ${surface}T${SIZE} ${surface}V${SIZE}H0Z`;
    const drawing = svg(
      "svg",
      { viewBox: `0 0 ${SIZE} ${SIZE}`, "aria-hidden": "true" },
      svg(
        "defs",
        {},
        lineGradient("mc-ball-gradient", { x1: SIZE, y1: SIZE }),
        svg("clipPath", { id: "mc-ball-inside" }, svg("circle", { ...circle, r: INSIDE })),
      ),
      svg("circle", { ...circle, r: 71, class: "mc-ball-glass" }),
    );
    if (share > 0) {
      const bubbles = [
        [38, 118, 3],
        [108, 112, 2.2],
        [97, 124, 3.4],
        [62, 130, 1.8],
      ].filter(([, top]) => top > surface + 8);
      drawing.append(
        svg(
          "g",
          { "clip-path": "url(#mc-ball-inside)", fill: "url(#mc-ball-gradient)" },
          // A second wave behind, the other way round, gives the syrup some depth.
          svg("path", { d: syrup, class: "mc-ball-back", transform: `translate(${SIZE} -3) scale(-1 1)` }),
          svg("path", { d: syrup, class: "mc-ball-syrup" }),
          ...bubbles.map(([cx, cy, radius]) => svg("circle", { cx, cy, r: radius, class: "mc-ball-bubble" })),
        ),
      );
    }
    drawing.append(
      svg("circle", { ...circle, r: INSIDE, class: "mc-ball-line" }),
      svg("path", { d: "M17.45 50.95A61 61 0 0 1 41.67 22.27", class: "mc-ball-gleam" }),
    );
    box.classList.add("mc-ball");
    box.replaceChildren(
      drawing,
      element("div", "mc-ball-label", element("strong", "", value), element("span", "", label)),
    );
  }

  // The better the day, the deeper the colour of its jelly, with the levels of the heatmap.
  const MOOD_LEVELS = { meh: 1, good: 2, great: 4 };

  // This draws the face of a jelly 40 wide, whose eyes are at `top`.
  function jellyFace(mood, top) {
    const line = (path) => svg("path", { d: path, class: "mc-jelly-line" });
    const dots = svg("path", { d: `M14 ${top}v.8M26 ${top}v.8`, class: "mc-jelly-line mc-jelly-eyes" });
    const cheeks = [10, 30].map((center) =>
      svg("ellipse", { cx: center, cy: top + 4, rx: 2.3, ry: 1.4, class: "mc-jelly-cheek" }),
    );
    switch (mood) {
      case "asleep":
        return [line(`M12 ${top}q2 2 4 0M24 ${top}q2 2 4 0`), ...cheeks];
      case "meh":
        return [dots, line(`M17.4 ${top + 4.2}h5.2`)];
      case "great":
        return [
          line(`M11.4 ${top + 1.2}l2.4 -2.6l2.4 2.6M23.8 ${top + 1.2}l2.4 -2.6l2.4 2.6`),
          svg("path", { d: `M15.8 ${top + 3.2}h8.4q0 5.4 -4.2 5.4t-4.2 -5.4z`, class: "mc-jelly-mouth" }),
          svg("ellipse", { cx: 20, cy: top + 7.1, rx: 2, ry: 1.1, class: "mc-jelly-tongue" }),
          ...cheeks,
        ];
      default:
        return [dots, line(`M17.2 ${top + 3}q2.8 3 5.6 0`), ...cheeks];
    }
  }

  // This draws a jelly filled up to `share` (0 to 1) of the tallest one.
  function jelly(share, mood, week) {
    const height = share ? Math.max(30, share * 98) : 18;
    const dome = Math.min(17, height * 0.52),
      curve = Math.min(11, height * 0.35),
      bottom = height - 1,
      flare = Math.min(1.5, Math.max(0, bottom - curve - dome) * 0.06),
      left = 3.5 - flare,
      right = 36.5 + flare;
    const outline = [
      `M20 1C30 1 36.5 ${dome * 0.45} 36.5 ${dome}L${right} ${bottom - curve}Q${right} ${bottom} ${right - curve} ${bottom}`,
      `H${left + curve}Q${left} ${bottom} ${left} ${bottom - curve}L3.5 ${dome}C3.5 ${dome * 0.45} 10 1 20 1Z`,
    ].join("");
    const drawing = svg("svg", { width: 40, height, viewBox: `0 0 40 ${height}`, "aria-hidden": "true" });
    if (!share) {
      drawing.append(svg("path", { d: outline, class: "mc-jelly-empty" }), ...jellyFace(mood, 9.5));
      return drawing;
    }
    const body = svg(
      "g",
      { class: "mc-heatmap-cell", "data-level": MOOD_LEVELS[mood] },
      svg("path", { d: outline, class: "mc-jelly-body" }),
      svg("path", { d: outline, fill: "url(#mc-jelly-light)" }),
      svg("path", { d: outline, class: "mc-jelly-rim" }),
    );
    if (height > 46) body.append(svg("path", { d: "M8.5 16V13Q8.5 9.5 12 7", class: "mc-jelly-gleam" }));
    // The face stays near the top, so that it rises with the jelly.
    body.append(...jellyFace(mood, Math.min(19, height * 0.43)));
    body.style.setProperty("--mc-week", week);
    drawing.append(body);
    return drawing;
  }

  // This draws a jelly for each of [{label, value, title, mood}], the last one in a colour of its own.
  // The mood is "asleep", "meh", "good" or "great".
  function jellies(box, items) {
    const highest = Math.max(1, ...items.map((item) => item.value));
    const white = (offset, opacity) => svg("stop", { offset, "stop-color": "#fff", "stop-opacity": opacity });
    box.classList.add("mc-jellies");
    box.replaceChildren(
      ...items.map((item, index) => {
        const column = element(
          "li",
          "mc-jelly",
          element("span", "mc-jelly-value", item.value.toLocaleString(UI_LOCALE)),
          // The rainbow stops at green, so that no day looks like the last one, in blue.
          jelly(item.value / highest, item.mood, index * 4),
          element("span", "mc-jelly-label", item.label),
        );
        column.title = item.title;
        return column;
      }),
    );
    // The light of the glass is shared by the jellies.
    box
      .querySelector("svg")
      .prepend(
        svg(
          "linearGradient",
          { id: "mc-jelly-light", x1: 0, y1: 0, x2: 0, y2: 1 },
          white(0, 0.5),
          white(0.45, 0.05),
          white(1, 0.5),
        ),
      );
  }

  // This gives each count of a year a level from 1 to 4, cut at the quartiles of its days with reviews, and 0 without any.
  function levels(counts) {
    const sorted = counts.filter((count) => count > 0).sort((left, right) => left - right);
    const quartile = (fraction) => sorted[Math.min(sorted.length - 1, Math.floor(fraction * sorted.length))] || 0;
    const limits = [quartile(0.25), quartile(0.5), quartile(0.75)];
    return (count) => (count <= 0 ? 0 : 1 + limits.filter((limit) => count > limit).length);
  }

  // This is an emerald cut in a cell of 11 x 11: its outline, and the table inside.
  const EMERALD =
    "M2.58 .52Q3 .1 3.6 .1H7.4Q8 .1 8.42 .52L9.88 1.98Q10.3 2.4 10.3 3V8Q10.3 8.6 9.88 9.02L8.42 10.48Q8 10.9 7.4 10.9H3.6Q3 10.9 2.58 10.48L1.12 9.02Q.7 8.6 .7 8V3Q.7 2.4 1.12 1.98Z";
  const EMERALD_TABLE = "M4.44 2.37H6.56L7.71 3.52V7.48L6.56 8.63H4.44L3.29 7.48V3.52Z";

  // Each day of the heatmap only refers to these drawings, so that a year stays light.
  function emeraldDrawings() {
    const white = (offset, opacity) => svg("stop", { offset, "stop-color": "#fff", "stop-opacity": opacity });
    const outline = (attrs) => svg("path", { d: EMERALD, ...attrs });
    return svg(
      "defs",
      {},
      svg("radialGradient", { id: "mc-emerald-glow", cx: 0.5, cy: 0.82, r: 0.62 }, white(0, 0.62), white(1, 0)),
      svg("linearGradient", { id: "mc-emerald-shine", x1: 0, y1: 0, x2: 0, y2: 1 }, white(0, 0.88), white(1, 0.12)),
      svg("clipPath", { id: "mc-emerald-inside" }, outline({ transform: "translate(.88 .8) scale(.84)" })),
      outline({ id: "mc-emerald-outline" }),
      svg(
        "g",
        { id: "mc-emerald-gloss" },
        svg("path", {
          d: "M0 .3H11V4.1Q5.5 5.3 0 4.1Z",
          fill: "url(#mc-emerald-shine)",
          "clip-path": "url(#mc-emerald-inside)",
        }),
        svg("ellipse", {
          cx: 3.1,
          cy: 1.83,
          rx: 1.1,
          ry: 0.52,
          transform: "rotate(-28 3.1 1.83)",
          fill: "#fff",
          "fill-opacity": 0.95,
        }),
      ),
      svg(
        "g",
        { id: "mc-emerald" },
        outline({ class: "mc-emerald-body" }),
        outline({ fill: "url(#mc-emerald-glow)" }),
        svg("path", { d: EMERALD_TABLE, class: "mc-emerald-table" }),
        outline({ class: "mc-emerald-edge" }),
        svg("use", { href: "#mc-emerald-gloss" }),
      ),
      svg(
        "g",
        { id: "mc-emerald-clear" },
        outline({ fill: "url(#mc-emerald-glow)" }),
        svg("use", { href: "#mc-emerald-gloss" }),
      ),
    );
  }

  // This draws the reviews of each day of a year ({ISO date: count}), one column per week with Monday on top.
  // The days after today are only outlined.
  function heatmap(box, { days, today: todayIso, year }) {
    const STEP = 14.6,
      TOP = 15;
    const today = Date.parse(`${todayIso}T00:00:00Z`);
    const first = Date.UTC(year, 0, 1),
      last = Date.UTC(year, 11, 31);
    const start = first - ((new Date(first).getUTCDay() + 6) % 7) * DAY_MS; // This is the Monday of the week of January 1st.
    const weeks = Math.floor((last - start) / DAY_MS / 7) + 1; // A year spans 53 or 54 weeks.
    const inYear = Object.entries(days).filter(([day]) => day.startsWith(`${year}-`));
    const level = levels(inYear.map(([, count]) => count));

    const root = svg("svg", {
      viewBox: `-0.5 0 ${weeks * STEP - 2.6} ${TOP + 7 * STEP - 2.6}`,
      role: "img",
      "aria-label": translate("charts.reviews_per_day", { year }),
    });
    root.append(emeraldDrawings());
    for (let time = first; time <= last; time += DAY_MS) {
      const index = Math.round((time - start) / DAY_MS),
        week = Math.floor(index / 7),
        date = new Date(time);
      const place = { x: week * STEP, y: TOP + (index % 7) * STEP };
      if (date.getUTCDate() === 1) root.append(svg("text", { x: place.x, y: 8 }, MONTHS[date.getUTCMonth()]));
      if (time > today) {
        root.append(svg("use", { ...place, href: "#mc-emerald-outline", class: "mc-heatmap-future" }));
        continue;
      }
      const count = days[isoDay(time)] || 0;
      const dayLevel = level(count);
      const cell = svg("use", {
        ...place,
        href: dayLevel ? "#mc-emerald" : "#mc-emerald-outline",
        class: dayLevel ? "mc-heatmap-cell" : "mc-heatmap-empty",
      });
      if (dayLevel) {
        cell.dataset.level = dayLevel;
        // The rainbow's hue (theme.css) goes from 0 in January to 52 in December.
        cell.style.setProperty("--mc-week", Math.round((week * 52) / (weeks - 1)));
      }
      const name = date.toLocaleDateString(UI_LOCALE, {
        weekday: "short",
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "UTC",
      });
      cell.append(
        svg(
          "title",
          {},
          `${count ? translate("charts.reviews_count", { count: number(count), s: count === 1 ? "" : "s" }) : translate("charts.no_review")} · ${name}`,
        ),
      );
      root.append(cell);
      if (!dayLevel) root.append(svg("use", { ...place, href: "#mc-emerald-clear", class: "mc-heatmap-clear" }));
    }
    box.classList.add("mc-heatmap");
    box.replaceChildren(root);
  }

  return {
    svg,
    element,
    lineGradient,
    areaGradient,
    niceStep,
    tooltip,
    responsive,
    legendLine,
    legendPoint,
    ball,
    jellies,
    heatmap,
  };
})();
