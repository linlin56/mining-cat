// Settings › Player holds the settings every video shares. The player's own panel has them too (static/player.js).
"use strict";

(() => {
  const { $, api, showError, radios, check } = MiningCatPage;

  const SWITCHES = [
    "hide_mastered",
    "auto_pause",
    "shorten_gaps",
    "fullwidth_punctuation",
    "remux_mkv",
    "secondary_translation",
  ];
  const FIELDS = ["sub_size", "gap_speed", "gap_min", "colors", "audio_before", "audio_after"];
  const CHOICES = ["sub_display", "second_display"];
  const controlId = (key) => `player-${key.replaceAll("_", "-")}`;

  // The punctuation's switch is only there for Chinese and Japanese.
  const switches = () => SWITCHES.filter((key) => $(controlId(key)));

  function showNumbers() {
    $("player-sub-size-value").textContent = `${$("player-sub-size").value} px`;
    $("player-gap-min-value").textContent = `${MiningCatI18n.decimal(Number($("player-gap-min").value), 1)} s`;
  }

  function mark(settings) {
    for (const key of switches()) $(controlId(key)).checked = settings[key];
    for (const key of FIELDS) $(controlId(key)).value = settings[key];
    for (const key of CHOICES) check(controlId(key), settings[key]);
    showNumbers();
  }

  const show = async () => mark(await api("/player/api/settings"));

  let lastSave = 0; // Only the latest save updates the controls, as an older answer would undo a newer change on screen.

  async function save(changes) {
    const number = ++lastSave;
    try {
      const settings = await api("/player/api/settings", changes);
      if (number === lastSave) mark(settings);
    } catch (err) {
      showError(err);
      if (number === lastSave) show().catch(showError); // The controls show what is saved again.
    }
  }

  function init() {
    for (const key of switches())
      $(controlId(key)).addEventListener("change", (event) => save({ [key]: event.target.checked }));
    for (const key of FIELDS)
      $(controlId(key)).addEventListener("change", (event) => save({ [key]: event.target.value }));
    for (const key of CHOICES)
      for (const radio of radios(controlId(key))) radio.addEventListener("change", () => save({ [key]: radio.value }));
    $("player-sub-size").addEventListener("input", showNumbers);
    $("player-gap-min").addEventListener("input", showNumbers);
  }

  MiningCatSettings.tab("player", { init, show });
})();
