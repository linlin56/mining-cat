// Settings › Characters holds the script of the Chinese languages, how their readings are written, and the stroke order.
"use strict";

(() => {
  const { $, study, api, showError } = MiningCatPage;

  // Each setting is a group of cards, with its address, the key of its value, and the saved values by language.
  const SETTINGS = {
    script: { path: "/api/mining/script", key: "script", saved: "scripts" },
    reading: { path: "/api/mining/reading", key: "system", saved: "readings" },
    strokes: { path: "/api/mining/stroke-order", key: "standard", saved: "stroke_orders" },
  };
  const radios = (name) => document.querySelectorAll(`input[name="${name}"]`);

  function check(name, value) {
    for (const radio of radios(name)) radio.checked = radio.value === value;
  }

  async function save(name, value) {
    const { path, key } = SETTINGS[name];
    try {
      await api(path, { language: study.id, [key]: value });
    } catch (err) {
      showError(err);
      show().catch(showError); // The setting did not change, so the saved one is shown again.
    }
  }

  async function saveTaiwanReadings(event) {
    const box = event.target;
    try {
      await api("/api/mining/taiwan-readings", { enabled: box.checked });
    } catch (err) {
      box.checked = !box.checked; // The setting did not change, so the switch goes back.
      showError(err);
    }
  }

  function init() {
    for (const name of Object.keys(SETTINGS))
      for (const radio of radios(name)) radio.addEventListener("change", () => save(name, radio.value));
    $("taiwan-readings")?.addEventListener("change", saveTaiwanReadings);
  }

  async function show() {
    const data = await api("/api/mining/languages");
    for (const [name, { saved }] of Object.entries(SETTINGS)) check(name, data[saved][study.id]);
    if ($("taiwan-readings")) $("taiwan-readings").checked = data.taiwan_readings;
  }

  MiningCatSettings.tab("characters", { init, show });
})();
