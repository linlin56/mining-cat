// The home page shows how many words and characters the user can write, and a grid of the characters coloured by strength.
"use strict";

window.MiningCatWritingStats = (() => {
  const { $, translate, api } = MiningCatHome;
  const { number } = MiningCatFormat;
  const { element } = MiningCatCharts;
  const LEVELS = [0, 1, 2, 3, 4];
  const KNOWN = 3; // A character counts as known from this level (domain/cards/writing_stats.py).
  const ORDER_KEY = "miningcat.writing-order";
  const KNOWN_ONLY_KEY = "miningcat.writing-known-only";

  let characters = []; // These are all the characters, those of the most words first.
  let shown = []; // These are the characters of the grid, in its order.
  let tiles = []; // These are the buttons of the characters shown, in the same order.
  let chosen = null; // This is the character whose words are shown.

  function figure(title, value, note, share = null) {
    const parts = [
      element("p", "small text-body-secondary mb-1", title),
      element("p", "fs-5 fw-semibold m-0", value),
      element("p", "small text-body-secondary m-0", note),
    ];
    if (share !== null) {
      const bar = element("div", "progress-bar");
      bar.style.width = `${share * 100}%`;
      const progress = element("div", "progress my-1", bar);
      progress.setAttribute("aria-hidden", "true");
      parts.splice(2, 0, progress);
    }
    return element("div", "col", ...parts);
  }

  function countFigure(title, { known, learning, total }) {
    return figure(
      title,
      translate("home_writing.share", { known: number(known), total: number(total) }),
      translate("home_writing.learning", { count: number(learning) }),
      total ? known / total : 0,
    );
  }

  function showFigures({ words, characters: counts, reviewed, due, new: fresh, success }) {
    $("writing-figures").replaceChildren(
      countFigure(translate("home_writing.words"), words),
      countFigure(translate("home_writing.characters"), counts),
      figure(
        translate("home_writing.today"),
        translate("home_writing.reviewed", { count: number(reviewed) }),
        translate("home_writing.left", { due: number(due), new: number(fresh) }),
      ),
      success === null
        ? figure(translate("home_writing.success"), "–", translate("home_writing.no_success"))
        : figure(
            translate("home_writing.success"),
            success.toLocaleString(UI_LOCALE, { style: "percent" }),
            translate("home_writing.success_hint"),
          ),
    );
  }

  function tile(tag, level, text) {
    const node = element(tag, `mc-writing-tile${level ? " mc-heatmap-cell" : ""}`, text);
    if (level) node.dataset.level = level;
    return node;
  }

  const byLevel = () => $("writing-order").value === "level";
  const levelsShown = () => ($("writing-known-only").checked ? LEVELS.filter((level) => level >= KNOWN) : LEVELS);

  // The titles of the levels replace the legend when the characters are grouped.
  function showLegend() {
    $("writing-legend").hidden = byLevel();
    $("writing-legend").replaceChildren(
      ...levelsShown().map((level) =>
        element("span", "", tile("i", level, ""), ` ${translate(`home_writing.level_${level}`)}`),
      ),
    );
  }

  // Only one tile is in the tab order, and the arrows go to the others.
  function choose(index, focus = false) {
    const entry = shown[index];
    if (!entry) return;
    for (const pressed of $("writing-grid").querySelectorAll("[aria-pressed=true]")) {
      pressed.setAttribute("aria-pressed", "false");
      pressed.tabIndex = -1;
    }
    tiles[0].tabIndex = -1;
    tiles[index].setAttribute("aria-pressed", "true");
    tiles[index].tabIndex = 0;
    if (focus) tiles[index].focus();
    chosen = entry.character;
    const written = element("p", "mc-writing-words m-0", entry.words.join("、"));
    const character = tile("span", entry.level, entry.character);
    character.style.setProperty("--mc-week", tiles[index].style.getPropertyValue("--mc-week"));
    written.lang = character.lang = MiningCatHome.study.tag;
    const facts = [translate(`home_writing.level_${entry.level}`)];
    if (entry.variant_of) facts.push(translate("writing_card.variant", { character: entry.variant_of }));
    if (entry.interval) facts.push(translate("home_writing.interval", { count: number(entry.interval) }));
    if (entry.failures) facts.push(translate("home_writing.failures", { count: number(entry.failures) }));
    $("writing-character").replaceChildren(
      character,
      element("div", "", written, element("p", "m-0", facts.join(" · "))),
    );
  }

  function showGrid() {
    const levels = levelsShown();
    shown = characters.filter(({ level }) => levels.includes(level));
    // The sort is stable, so the most useful characters stay first in each level.
    if (byLevel()) shown.sort((left, right) => right.level - left.level);
    tiles = shown.map(({ character, level }, index) => {
      const button = tile("button", level, character);
      button.type = "button";
      button.lang = MiningCatHome.study.tag;
      button.tabIndex = index ? -1 : 0;
      button.title = `${character} · ${translate(`home_writing.level_${level}`)}`;
      button.setAttribute("aria-pressed", "false");
      // The rainbow's hue (theme.css) goes from 0 for the first character towards 52 for the last ones.
      button.style.setProperty("--mc-week", Math.round((index * 52) / shown.length));
      return button;
    });
    $("writing-grid").replaceChildren(...tiles);
    for (const level of byLevel() ? levels : []) {
      const count = shown.filter((entry) => entry.level === level).length;
      if (!count) continue;
      const title = `${translate(`home_writing.level_${level}`)} · ${number(count)}`;
      tiles[shown.findIndex((entry) => entry.level === level)].before(element("h4", "mc-writing-level", title));
    }
    const index = shown.findIndex(({ character }) => character === chosen);
    if (index >= 0) choose(index);
    else $("writing-character").textContent = translate(shown.length ? "home_writing.choose" : "home_writing.no_known");
  }

  // The browser remembers the order and the filter.
  function changeView() {
    try {
      localStorage.setItem(ORDER_KEY, $("writing-order").value);
      localStorage.setItem(KNOWN_ONLY_KEY, $("writing-known-only").checked ? "1" : "0");
    } catch {
      // When storage is blocked, the grid has its usual order next time.
    }
    showLegend();
    showGrid();
    $("writing-grid").scrollTop = 0;
  }

  function restoreView() {
    try {
      $("writing-order").value = localStorage.getItem(ORDER_KEY) === "level" ? "level" : "useful";
      $("writing-known-only").checked = localStorage.getItem(KNOWN_ONLY_KEY) === "1";
    } catch {
      // When storage is blocked, the grid has its usual order.
    }
  }

  async function load() {
    let stats;
    try {
      stats = await api(`/api/anki/writing/stats?language=${encodeURIComponent(MiningCatHome.study.id)}`);
    } catch (err) {
      console.warn(err); // The statistics already shown stay, and the next visit asks again.
      return;
    }
    $("writing-stats").hidden = !stats.available;
    if (!stats.available) return;
    showFigures(stats);
    // The grid keeps its scroll and its focus when nothing changed.
    if (JSON.stringify(stats.grid) === JSON.stringify(characters)) return;
    characters = stats.grid;
    showGrid();
  }

  function init() {
    const grid = $("writing-grid");
    restoreView();
    showLegend();
    $("writing-order").addEventListener("change", changeView);
    $("writing-known-only").addEventListener("change", changeView);
    grid.addEventListener("click", (event) => {
      const button = event.target.closest("button");
      if (button) choose(tiles.indexOf(button));
    });
    grid.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      choose(tiles.indexOf(event.target) + step, true);
    });
  }

  return { init, load };
})();
