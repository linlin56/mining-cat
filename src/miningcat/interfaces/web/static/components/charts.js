// These are the building blocks of the charts, styled by charts.css: SVG nodes, gradients, tooltips, legends, a ring, columns and a heatmap.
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

  // This draws a ring filled by `share` (0 to 1), with a value and a label inside.
  function ring(box, { share, value, label }) {
    const SIZE = 122,
      RADIUS = 55.5,
      LENGTH = 2 * Math.PI * RADIUS;
    const circle = { cx: SIZE / 2, cy: SIZE / 2, r: RADIUS };
    const drawing = svg(
      "svg",
      { viewBox: `0 0 ${SIZE} ${SIZE}`, "aria-hidden": "true" },
      svg("defs", {}, lineGradient("mc-ring-gradient", { x1: SIZE, y1: SIZE })),
      svg("circle", { ...circle, class: "mc-ring-track" }),
    );
    if (share > 0)
      drawing.append(
        svg("circle", {
          ...circle,
          stroke: "url(#mc-ring-gradient)",
          "stroke-dasharray": `${LENGTH * Math.min(1, share)} ${LENGTH}`,
        }),
      );
    box.classList.add("mc-ring");
    box.replaceChildren(
      drawing,
      element("div", "mc-ring-label", element("strong", "", value), element("span", "", label)),
    );
  }

  // This draws columns for [{label, value, title}], the last one in colour.
  function columns(box, items) {
    const highest = Math.max(1, ...items.map((item) => item.value));
    box.classList.add("mc-columns");
    box.replaceChildren(
      ...items.map((item) => {
        const bar = element("span", "mc-column-bar");
        bar.style.setProperty("--mc-share", item.value / highest);
        const column = element(
          "li",
          "mc-column",
          element("span", "mc-column-value", item.value.toLocaleString(UI_LOCALE)),
          bar,
          element("span", "", item.label),
        );
        column.title = item.title;
        return column;
      }),
    );
  }

  // This gives each count of a year a level from 1 to 4, cut at the quartiles of its days with reviews, and 0 without any.
  function levels(counts) {
    const sorted = counts.filter((count) => count > 0).sort((left, right) => left - right);
    const quartile = (fraction) => sorted[Math.min(sorted.length - 1, Math.floor(fraction * sorted.length))] || 0;
    const limits = [quartile(0.25), quartile(0.5), quartile(0.75)];
    return (count) => (count <= 0 ? 0 : 1 + limits.filter((limit) => count > limit).length);
  }

  // This draws the reviews of each day of a year ({ISO date: count}), one column per week with Monday on top.
  // The days after today are only outlined.
  function heatmap(box, { days, today: todayIso, year }) {
    const CELL = 11,
      STEP = CELL + 3.6,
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
    for (let time = first; time <= last; time += DAY_MS) {
      const index = Math.round((time - start) / DAY_MS),
        week = Math.floor(index / 7),
        date = new Date(time);
      const place = { x: week * STEP, y: TOP + (index % 7) * STEP, width: CELL, height: CELL, rx: 3.2 };
      if (date.getUTCDate() === 1) root.append(svg("text", { x: place.x, y: 8 }, MONTHS[date.getUTCMonth()]));
      if (time > today) {
        root.append(svg("rect", { ...place, class: "mc-heatmap-future" }));
        continue;
      }
      const count = days[isoDay(time)] || 0;
      const dayLevel = level(count);
      const cell = svg("rect", { ...place, class: dayLevel ? "mc-heatmap-cell" : "mc-heatmap-empty" });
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
      if (dayLevel)
        root.append(
          svg("rect", {
            x: place.x + 1,
            y: place.y + 1,
            width: CELL - 2,
            height: 4.2,
            rx: 2.1,
            class: "mc-heatmap-gloss",
          }),
        );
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
    ring,
    columns,
    heatmap,
  };
})();
