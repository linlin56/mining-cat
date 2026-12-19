// Settings › Preferences holds the achievements, Discord, the updates and the interface language. The colours are in theme.js.
"use strict";

(() => {
  const { $, api, showError } = MiningCatPage;

  const SWITCHES = ["achievements", "discord"];
  const updates = () => document.querySelectorAll('input[name="updates"]');

  function mark(preferences) {
    for (const key of SWITCHES) if (key in preferences) $(key).checked = preferences[key] === "on";
    if ("updates" in preferences) for (const input of updates()) input.checked = input.value === preferences.updates;
    if ("ui_language" in preferences && $("ui-language")) $("ui-language").value = preferences.ui_language;
  }

  async function save(changes) {
    try {
      const saved = await api("/api/preferences", changes);
      mark(saved);
      if ("achievements" in changes) MiningCatUI.achievementsChosen(saved.achievements);
      // The interface language changed: reload so every page picks it up.
      if ("ui_language" in changes) location.reload();
    } catch (err) {
      showError(err);
      show().catch(showError); // The controls show what is saved again.
    }
  }

  function init() {
    for (const key of SWITCHES) $(key).addEventListener("change", () => save({ [key]: $(key).checked ? "on" : "off" }));
    for (const input of updates()) input.addEventListener("change", () => save({ updates: input.value }));
    $("ui-language")?.addEventListener("change", () => save({ ui_language: $("ui-language").value }));
  }

  const show = async () => mark(await api("/api/preferences"));

  MiningCatSettings.tab("preferences", { init, show });
})();
