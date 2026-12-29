// The home page shows the choice of the language studied, then its progress (each block has its own script in this folder).
"use strict";

(() => {
  const { $, api, showError } = MiningCatHome;
  const LANGUAGES_HASH = "#languages"; // This is the side menu's link to change the language.

  // Word statuses come from Anki and are synced first, so the known words are today's, or the last ones when Anki is closed.
  // Only the statuses are synced, and the cards waiting for Anki keep waiting until the user sends them.
  // The last plan is shown at once and the new one after the sync, because Anki answers one request at a time.
  // The reviews come first, since the sync's many requests would make them wait.
  async function syncThenLoadGoal(reviewsLoaded) {
    await Promise.all([reviewsLoaded, MiningCatGoal.load(true)]);
    MiningCatGoal.setUpdating(true);
    try {
      await api("/api/anki/auto-sync", {});
    } catch {
      // Anki is closed or not set up, so there is nothing to sync.
    }
    await MiningCatGoal.load();
    MiningCatGoal.setUpdating(false);
    MiningCatWritingStats.load();
    MiningCatDeletedWords.ask();
  }

  // The guided setup may have linked a deck or opened Anki: the reviews and the goal follow.
  function afterOnboarding() {
    MiningCatReviews.load();
    MiningCatGoal.load();
  }

  function showProgress(study) {
    MiningCatHome.study = study;
    $("hub").hidden = false;
    $("picker").hidden = true;
    MiningCatContinue.load();
    syncThenLoadGoal(MiningCatReviews.load());
    // A language not set up yet (no dictionary or no deck) opens its guided setup (static/onboarding.js).
    MiningCatOnboarding.open(study, { closed: afterOnboarding });
  }

  function showPicker(languages, study) {
    $("hub").hidden = true;
    $("picker").hidden = false;
    MiningCatLanguagePicker.show(languages, study);
  }

  async function init() {
    MiningCatUpdate.init();
    MiningCatAchievementsOffer.init();
    MiningCatReviews.init();
    MiningCatWritingStats.init();
    MiningCatGoal.init();
    MiningCatDeletedWords.init(() => MiningCatGoal.load());
    $("open-onboarding").addEventListener("click", () =>
      MiningCatOnboarding.open(MiningCatHome.study, { force: true, closed: afterOnboarding }),
    );
    try {
      const { current, languages } = await api("/api/profile");
      const route = () => {
        if (!current || location.hash === LANGUAGES_HASH) showPicker(languages, current);
        else showProgress(current);
      };
      window.addEventListener("hashchange", route);
      route();
    } catch (err) {
      showError(err);
    }
  }

  document.addEventListener("DOMContentLoaded", init);
  // The reviews made in Anki meanwhile show up when the user comes back.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible" || $("hub").hidden) return;
    MiningCatReviews.load();
    MiningCatContinue.load();
    MiningCatGoal.load();
    MiningCatWritingStats.load();
  });
})();
