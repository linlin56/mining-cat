// This is the achievements page, with the rank, then each category's achievements and the way to their next tier.
"use strict";

(() => {
  const { translate, $, api, el, icon, showError, chosen } = MiningCatPage;

  const number = (value) => Number(value).toLocaleString(UI_LOCALE);
  let overview = null;

  function renderRank({ rank, unlocked, total }) {
    $("rank-name").textContent = rank.name;
    $("rank-level").textContent = rank.level;
    $("rank-points").textContent = number(rank.points);
    $("rank-points-label").textContent = rank.points === 1 ? translate("common.point") : translate("common.points");
    $("unlocked-count").textContent = translate("achievements.of_total", { unlocked, total });
    const progress = rank.next_points ? (rank.points - rank.floor) / (rank.next_points - rank.floor) : 1;
    const percent = Math.round(progress * 100);
    $("rank-bar").style.width = `${percent}%`;
    $("rank-progress").setAttribute("aria-valuenow", String(percent));
    const missing = rank.next_points - rank.points;
    $("rank-next").textContent = rank.next
      ? translate("achievements.points_to_rank", {
          count: number(missing),
          s: missing === 1 ? "" : "s",
          rank: rank.next,
        })
      : translate("achievements.highest_rank");
  }

  const TIERS = ["Bronze", "Silver", "Gold", "Platinum", "Diamond"];

  const medal = (name) => el("span", { class: "mc-medal" }, icon(name));

  function secretCard() {
    return el(
      "li",
      { class: "mc-inset mc-achievement-card mc-locked" },
      medal("question-lg"),
      el(
        "div",
        { class: "mc-achievement-text" },
        el("strong", { text: translate("achievements.secret_achievement") }),
        el("p", { text: translate("achievements.keep_mining") }),
      ),
    );
  }

  // The tiers show as small gems, those unlocked filled, and an achievement without tiers shows a check instead.
  function tierMark(item) {
    if (!item.tiered)
      return item.tier
        ? el("i", { class: "bi bi-check-circle-fill text-success", title: translate("achievements.unlocked") })
        : null;
    const pips = el("span", {
      class: "mc-tier-pips",
      title: item.tier ? item.tier_name : translate("achievements.not_unlocked_yet"),
    });
    for (const [index, tier] of TIERS.slice(0, item.tiers).entries())
      pips.append(el("span", { class: index < item.tier ? "mc-on" : "", "data-mc-tier": tier }));
    return pips;
  }

  // This tells how far the user is from the next tier, or that there is none left.
  function progressOf(item) {
    if (item.done)
      return [
        el("p", {
          class: "text-success",
          text: item.tiered ? translate("achievements.every_tier_unlocked") : translate("achievements.unlocked"),
        }),
      ];
    const percent = Math.round(Math.min(1, item.goal ? item.value / item.goal : 0) * 100);
    const bar = el("div", { class: "progress-bar" });
    bar.style.width = `${percent}%`;
    return [
      el(
        "div",
        {
          class: "progress",
          role: "progressbar",
          "aria-label": item.title,
          "aria-valuemin": "0",
          "aria-valuemax": "100",
          "aria-valuenow": String(percent),
        },
        bar,
      ),
      el("p", { text: `${number(Math.min(item.value, item.goal))} / ${number(item.goal)}` }),
    ];
  }

  // An achievement shows its medal in the colour of its tier, what it asks, and how far the user is.
  function card(item) {
    if (item.secret) return secretCard();
    const unlockedOn =
      item.unlocked && new Date(item.unlocked * 1000).toLocaleDateString(UI_LOCALE, { dateStyle: "medium" });
    return el(
      "li",
      {
        class: `mc-inset mc-achievement-card${item.tier ? "" : " mc-locked"}`,
        "data-mc-tier": item.tier ? item.tier_key || "single" : null,
      },
      medal(item.icon),
      el(
        "div",
        { class: "mc-achievement-text" },
        el("div", { class: "mc-achievement-title" }, el("strong", { text: item.title }), tierMark(item)),
        el("p", { text: item.text }),
        progressOf(item),
        unlockedOn && el("p", { text: translate("achievements.last_unlocked", { date: unlockedOn }) }),
      ),
    );
  }

  const FILTERS = {
    all: () => true,
    unlocked: (item) => item.tier > 0,
    next: (item) => !item.secret && !item.done,
  };

  function renderCategories() {
    const shown = FILTERS[chosen("achievements-filter")];
    const sections = [];
    for (const { name, achievements } of overview.categories) {
      const items = achievements.filter(shown);
      if (!items.length) continue;
      const unlocked = achievements.filter((item) => item.tier > 0).length;
      sections.push(
        el(
          "section",
          { class: "mc-panel" },
          el(
            "div",
            { class: "mc-panel-header mb-3" },
            el("h2", { class: "mc-panel-title", text: name }),
            el("span", { class: "small text-body-secondary", text: `${unlocked} / ${achievements.length}` }),
          ),
          el("ul", { class: "mc-achievement-grid" }, items.map(card)),
        ),
      );
    }
    if (!sections.length)
      sections.push(
        el("p", { class: "mc-panel text-body-secondary m-0", text: translate("achievements.nothing_here_yet") }),
      );
    $("categories").replaceChildren(...sections);
  }

  async function load() {
    try {
      overview = await api("/api/achievements");
    } catch (err) {
      showError(err);
      return;
    } finally {
      $("achievements-loading").hidden = true;
    }
    $("achievements-off").hidden = overview.enabled;
    $("achievements").hidden = !overview.enabled;
    if (!overview.enabled) return;
    renderRank(overview);
    renderCategories();
  }

  async function turnOn() {
    const button = $("achievements-turn-on");
    button.disabled = true;
    try {
      await api("/api/preferences", { achievements: "on" });
    } catch (err) {
      showError(err);
      return;
    } finally {
      button.disabled = false;
    }
    $("achievements-off").hidden = true;
    $("achievements-loading").hidden = false;
    await load();
    MiningCatUI.achievementsChosen("on");
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("achievements-turn-on").addEventListener("click", turnOn);
    for (const radio of document.querySelectorAll("[name=achievements-filter]"))
      radio.addEventListener("change", renderCategories);
    load();
  });
})();
