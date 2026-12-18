// The home page asks once whether the user wants achievements (application/achievements.py), off until then.
"use strict";

window.MiningCatAchievementsOffer = (() => {
  const { $, api, showError } = MiningCatHome;

  async function answer(choice) {
    try {
      await api("/api/preferences", { achievements: choice });
    } catch (err) {
      showError(err);
      return;
    }
    $("achievements-offer").remove();
    MiningCatUI.achievementsChosen(choice);
  }

  function init() {
    for (const button of document.querySelectorAll("[data-mc-achievements-offer]"))
      button.addEventListener("click", () => answer(button.getAttribute("data-mc-achievements-offer")));
  }

  return { init };
})();
