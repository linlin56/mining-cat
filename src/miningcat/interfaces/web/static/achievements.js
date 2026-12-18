// The achievements page: the rank, then each category's achievements with their tier and the way to the next one.
"use strict";

const $ = (id) => document.getElementById(id);
const number = (value) => Number(value).toLocaleString(UI_LOCALE);
let overview = null;

async function api(path, body) {
  const init = body
    ? {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
        body: JSON.stringify(body),
      }
    : {};
  const res = await fetch(path, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok)
    throw Object.assign(new Error(data.error || `Request failed (${res.status})`), { title: data.title || "Error" });
  return data;
}

function el(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function renderRank(rank, unlocked, total) {
  $("rank-name").textContent = rank.name;
  $("rank-level").textContent = rank.level;
  $("rank-points").textContent = number(rank.points);
  $("rank-points-label").textContent = rank.points === 1 ? "point" : "points";
  $("unlocked-count").textContent = `${unlocked} of ${total} achievements`;
  const progress = rank.next_points ? (rank.points - rank.floor) / (rank.next_points - rank.floor) : 1;
  $("rank-bar").style.width = `${Math.round(progress * 100)}%`;
  $("rank-progress").setAttribute("aria-valuenow", String(Math.round(progress * 100)));
  const missing = rank.next_points - rank.points;
  $("rank-next").textContent = rank.next
    ? `${number(missing)} point${missing === 1 ? "" : "s"} to ${rank.next}`
    : "The highest rank: well done!";
}

// One achievement: its medal in the colour of its tier, what it asks, and how far the user is.
function card(item) {
  const column = el("div", "col");
  const box = el("div", "card h-100 mc-achievement-card");
  column.append(box);
  const body = el("div", "card-body d-flex gap-3");
  box.append(body);
  const medal = el("span", "mc-medal flex-shrink-0");
  const icon = el("i", `bi bi-${item.secret ? "question-lg" : item.icon}`);
  icon.setAttribute("aria-hidden", "true");
  medal.append(icon);
  const text = el("div", "flex-grow-1 min-w-0");
  body.append(medal, text);
  if (item.secret) {
    box.classList.add("mc-locked");
    text.append(
      el("div", "fw-semibold", "Secret achievement"),
      el("div", "small text-body-secondary", "Keep mining to find it."),
    );
    return column;
  }
  box.dataset.mcTier = item.tier ? item.tier_name || "Gold" : "";
  if (!item.tier) box.classList.add("mc-locked");
  const head = el("div", "d-flex align-items-baseline justify-content-between gap-2");
  head.append(el("span", "fw-semibold", item.title));
  if (item.tiered) {
    const pips = el("span", "mc-tier-pips d-inline-flex gap-1 flex-shrink-0");
    pips.title = item.tier ? item.tier_name : "Not unlocked yet";
    for (let tier = 1; tier <= item.tiers; tier++) pips.append(el("span", tier <= item.tier ? "mc-on" : ""));
    head.append(pips);
  } else if (item.tier) head.append(el("i", "bi bi-check-circle-fill text-success"));
  text.append(head, el("div", "small text-body-secondary", item.text));
  if (!item.done) {
    const share = Math.min(1, item.goal ? item.value / item.goal : 0);
    const bar = el("div", "progress mt-2");
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-label", item.title);
    bar.setAttribute("aria-valuenow", String(Math.round(share * 100)));
    const fill = el("div", "progress-bar");
    fill.style.width = `${Math.round(share * 100)}%`;
    bar.append(fill);
    text.append(
      bar,
      el("div", "small text-body-secondary mt-1", `${number(Math.min(item.value, item.goal))} / ${number(item.goal)}`),
    );
  } else text.append(el("div", "small text-success mt-1", item.tiered ? "Every tier unlocked" : "Unlocked"));
  if (item.unlocked)
    text.append(
      el(
        "div",
        "small text-body-secondary",
        `Last unlocked ${new Date(item.unlocked * 1000).toLocaleDateString(UI_LOCALE, { dateStyle: "medium" })}`,
      ),
    );
  return column;
}

function renderCategories() {
  const filter = document.querySelector("[name=achievements-filter]:checked").value;
  const shown = (item) => filter === "all" || (filter === "unlocked" ? item.tier > 0 : !item.secret && !item.done);
  const sections = [];
  for (const category of overview.categories) {
    const items = category.achievements.filter(shown);
    if (!items.length) continue;
    const section = el("section");
    const unlocked = category.achievements.filter((item) => item.tier > 0).length;
    const title = el("h2", "h5 d-flex align-items-baseline gap-2 mb-3", category.name);
    title.append(el("span", "small text-body-secondary fw-normal", `${unlocked} / ${category.achievements.length}`));
    const grid = el("div", "row row-cols-1 row-cols-md-2 g-3");
    grid.append(...items.map(card));
    section.append(title, grid);
    sections.push(section);
  }
  if (!sections.length) sections.push(el("p", "text-body-secondary", "Nothing here yet."));
  $("categories").replaceChildren(...sections);
}

async function load() {
  try {
    overview = await api("/api/achievements");
  } catch (err) {
    $("achievements-loading").hidden = true;
    MiningCatUI.dialog(err.title || "Error", err.message);
    return;
  }
  $("achievements-loading").hidden = true;
  $("achievements-off").hidden = overview.enabled;
  $("achievements").hidden = !overview.enabled;
  if (!overview.enabled) return;
  renderRank(overview.rank, overview.unlocked, overview.total);
  renderCategories();
}

async function turnOn() {
  $("achievements-turn-on").disabled = true;
  try {
    await api("/api/preferences", { achievements: "on" });
  } catch (err) {
    $("achievements-turn-on").disabled = false;
    MiningCatUI.dialog(err.title || "Error", err.message);
    return;
  }
  document.documentElement.dataset.mcAchievements = "on";
  $("achievements-off").hidden = true;
  $("achievements-loading").hidden = false;
  await load();
  MiningCatUI.checkAchievements();
}

document.addEventListener("DOMContentLoaded", () => {
  $("achievements-turn-on").addEventListener("click", turnOn);
  for (const radio of document.querySelectorAll("[name=achievements-filter]"))
    radio.addEventListener("change", () => overview && overview.enabled && renderCategories());
  load();
});
