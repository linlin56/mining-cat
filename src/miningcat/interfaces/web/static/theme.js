// The server writes the user's colour preferences (Settings › Preferences, my-data/user/user-config.json) on <html> (base.html).
// This script, loaded in <head>, applies them before the page is drawn, so it never flashes in the wrong colours.
// The colour mode (Bootstrap's data-bs-theme) is light, dark or the system's, and a page like the reader can choose its own.
// The text highlight colours (data-mc-highlights, see theme.css) are the default or a palette for colour blindness.
// The heatmap of reviews (data-mc-heatmap) is orange by default.
// Buttons and radios set them with data-mc-theme-toggle, data-mc-theme-choice, data-mc-highlights-choice and data-mc-heatmap-choice.
"use strict";

window.MiningCatTheme = (() => {
  const root = document.documentElement;
  const dark = matchMedia("(prefers-color-scheme: dark)");
  // The other MiningCat tabs follow the choices made in this one.
  const tabs = window.BroadcastChannel ? new BroadcastChannel("miningcat-preferences") : null;
  const prefs = {
    theme: root.dataset.mcTheme || "system",
    highlights: root.dataset.mcHighlights || "default",
    heatmap: root.dataset.mcHeatmap || "orange",
  };
  let chosen = "auto"; // This is the page's own theme.

  // The day / night of the whole site: the user's choice, else the system's.
  const site = () => (prefs.theme === "system" ? (dark.matches ? "dark" : "light") : prefs.theme);

  // A choice of the settings: a radio is checked, a button pressed.
  function mark(control, on) {
    if (control.matches("input")) {
      control.checked = on;
      return;
    }
    control.classList.toggle("active", on);
    control.setAttribute("aria-pressed", String(on));
  }

  function apply() {
    const theme = chosen === "auto" ? site() : chosen;
    root.dataset.bsTheme = theme;
    root.dataset.mcTheme = prefs.theme;
    root.dataset.mcHighlights = prefs.highlights;
    root.dataset.mcHeatmap = prefs.heatmap;
    for (const button of document.querySelectorAll("[data-mc-theme-toggle]")) {
      const night = theme === "dark";
      button.querySelector("i").className = `bi bi-${night ? "sun" : "moon-stars"}`;
      button.title = night ? translate("theme.day_mode") : translate("theme.night_mode");
      button.setAttribute("aria-label", button.title);
    }
    for (const control of document.querySelectorAll("[data-mc-theme-choice]"))
      mark(control, control.dataset.mcThemeChoice === prefs.theme);
    for (const control of document.querySelectorAll("[data-mc-highlights-choice]"))
      mark(control, control.dataset.mcHighlightsChoice === prefs.highlights);
    for (const control of document.querySelectorAll("[data-mc-heatmap-choice]"))
      mark(control, control.dataset.mcHeatmapChoice === prefs.heatmap);
  }

  // The changes {theme?, highlights?, heatmap?} apply at once and the server saves them.
  function save(changes) {
    Object.assign(prefs, changes);
    if ("theme" in changes) chosen = "auto";
    apply();
    fetch("/api/preferences", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
      body: JSON.stringify(changes),
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((saved) => {
        if (!saved) return;
        Object.assign(prefs, saved);
        apply();
        if (tabs) tabs.postMessage(saved);
      })
      .catch(() => {
        // MiningCat is not answering, so the change applies to this page only.
      });
  }

  // The preferences again from the server: a page shown from the browser's history may be older than them.
  function reload() {
    fetch("/api/preferences")
      .then((res) => (res.ok ? res.json() : null))
      .then((saved) => {
        if (saved) {
          Object.assign(prefs, saved);
          apply();
        }
      })
      .catch(() => {});
  }

  dark.addEventListener("change", apply);
  if (tabs)
    tabs.addEventListener("message", (event) => {
      Object.assign(prefs, event.data);
      apply();
    });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) reload();
  });
  document.addEventListener("DOMContentLoaded", apply);
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-mc-theme-toggle]")) save({ theme: site() === "dark" ? "light" : "dark" });
    const theme = event.target.closest("[data-mc-theme-choice]");
    if (theme) save({ theme: theme.dataset.mcThemeChoice });
    const highlights = event.target.closest("[data-mc-highlights-choice]");
    if (highlights) save({ highlights: highlights.dataset.mcHighlightsChoice });
    const heatmap = event.target.closest("[data-mc-heatmap-choice]");
    if (heatmap) save({ heatmap: heatmap.dataset.mcHeatmapChoice });
  });
  apply();

  // The theme is "light", "dark", "sepia", or "auto" for the site's own.
  return {
    set(theme) {
      chosen = theme || "auto";
      apply();
    },
  };
})();
