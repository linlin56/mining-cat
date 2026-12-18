// Settings › Preferences holds the achievements, Discord and the updates. The colours are in theme.js.
"use strict";

(() => {
  const { api, showError } = MiningCatPage;

  const KEYS = ["achievements", "discord", "updates"];

  // The chosen button of a preference (data-mc-<key>-choice) is pressed.
  function markChoice(key, choice) {
    for (const button of document.querySelectorAll(`[data-mc-${key}-choice]`)) {
      const on = button.getAttribute(`data-mc-${key}-choice`) === choice;
      button.classList.toggle("active", on);
      button.setAttribute("aria-pressed", String(on));
    }
  }

  function init() {
    for (const key of KEYS) {
      for (const button of document.querySelectorAll(`[data-mc-${key}-choice]`)) {
        button.addEventListener("click", async () => {
          const value = button.getAttribute(`data-mc-${key}-choice`);
          try {
            const choice = (await api("/api/preferences", { [key]: value }))[key];
            markChoice(key, choice);
            if (key === "achievements") MiningCatUI.achievementsChosen(choice);
          } catch (err) {
            showError(err);
          }
        });
      }
    }
  }

  async function show() {
    const preferences = await api("/api/preferences");
    for (const key of KEYS) markChoice(key, preferences[key]);
  }

  MiningCatSettings.tab("preferences", { init, show });
})();
