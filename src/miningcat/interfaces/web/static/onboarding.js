// The guided setup of a language on the home page (templates/home.html, blueprints/profile.py) covers the dictionary, frequency list, Anki, deck and components.
// It opens on its own while the language has no dictionary or no Anki deck, until the user finishes or closes it.
"use strict";

window.MiningCatOnboarding = (() => {
  const $ = (id) => document.getElementById(id);
  const box = () => $("onboarding");
  const NOTE_TYPE = "MiningCat"; // This is MiningCat's own note type (domain/cards/note_type).
  const STEPS = [
    ["dictionary", translate("onboarding.step_dictionary")],
    ["frequency", translate("onboarding.step_frequency")],
    ["anki", "Anki"],
    ["deck", translate("onboarding.step_deck")],
    ["components", translate("onboarding.step_components")],
  ];

  let study = null; // This is the language being set up ({id, name...}).
  let state = null; // This is what the language already has (/api/onboarding).
  // The dictionaries and frequency lists MiningCat installs in one click (recommended.js), by kind.
  let pickers = {};
  let anki = { connected: false, decks: [], models: [] };
  let step = 0;
  let done = new Set(); // These are the steps done, ticked in the list.
  let onClose = null;

  async function api(path, body) {
    const init =
      body === undefined
        ? {}
        : {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
            body: JSON.stringify(body),
          };
    const res = await fetch(path, init);
    const data = await res.json().catch(() => ({}));
    if (!res.ok)
      throw Object.assign(
        new Error(MiningCatI18n.message(data.error) || translate("ui.request_failed", { status: res.status })),
        {
          title: data.title || translate("common.error"),
        },
      );
    return data;
  }

  // Errors are shown in the dialog itself: another modal over this one would be hidden behind its backdrop.
  function showError(err) {
    $("onboarding-error").textContent = err
      ? `${err.title && err.title !== translate("common.error") ? `${MiningCatI18n.message(err.title)}: ` : ""}${MiningCatI18n.message(err.message || String(err))}`
      : "";
    $("onboarding-error").hidden = !err;
  }

  function setBusy(button, busy) {
    button.disabled = busy;
    button.querySelector(".spinner-border").hidden = !busy;
    button.querySelector(".bi").hidden = busy;
  }

  function renderSteps() {
    $("onboarding-steps").replaceChildren(
      ...STEPS.map(([name, label], index) => {
        const item = document.createElement("li");
        item.classList.toggle("done", done.has(name) && index !== step);
        if (index === step) item.setAttribute("aria-current", "step");
        const dot = Object.assign(document.createElement("span"), { className: "mc-step-dot" });
        if (done.has(name) && index !== step) {
          const check = Object.assign(document.createElement("i"), { className: "bi bi-check-lg" });
          check.setAttribute("aria-label", translate("onboarding.step_done"));
          dot.append(check);
        } else dot.textContent = index + 1;
        item.append(dot, label);
        return item;
      }),
    );
  }

  function show(index) {
    step = index;
    showError(null);
    const name = STEPS[step][0];
    for (const section of box().querySelectorAll("[data-step]")) section.hidden = section.dataset.step !== name;
    const last = step === STEPS.length - 1;
    $("onboarding-back").hidden = step === 0;
    $("onboarding-skip").hidden = last || done.has(name);
    $("onboarding-next").hidden = last;
    $("onboarding-next").disabled = !done.has(name) && !["anki"].includes(name);
    $("onboarding-components-open").hidden = !last;
    $("onboarding-finish").hidden = !last;
    renderSteps();
    ({
      dictionary: renderDictionary,
      frequency: renderFrequency,
      anki: renderAnki,
      deck: renderDeck,
      components: renderComponents,
    })[name]();
  }

  // A step done: ticked, and Next is offered.
  function markDone(name) {
    done.add(name);
    if (STEPS[step][0] === name) {
      $("onboarding-next").disabled = false;
      $("onboarding-skip").hidden = true;
    }
    renderSteps();
  }

  // This section handles dictionary and frequency list.

  function renderDictionary() {
    pickers.dictionary.render(box().querySelector('[data-recommended="dictionary"]'));
    renderImported("dict", state.dictionaries, "onboarding.have_dictionaries");
  }

  function renderFrequency() {
    pickers.frequency.render(box().querySelector('[data-recommended="frequency"]'));
    renderImported("freq", state.frequency_lists, "onboarding.have_frequency_lists");
  }

  function renderImported(kind, count, key) {
    const label = box().querySelector(`[data-state="${kind}"]`);
    label.className = count ? "small text-success-emphasis" : "small text-body-secondary";
    label.replaceChildren(
      ...(count
        ? [
            MiningCatUI.icon("check-lg", "me-1"),
            translate(key, { count, y: count === 1 ? "y" : "ies", s: count === 1 ? "" : "s", name: study.name }),
          ]
        : []),
    );
  }

  // `kind`: "dict" or "freq". A frequency list imported joins the lists used for the recommendations (the server adds it).
  async function importFile(kind, file) {
    if (!file) return;
    const pick = box().querySelector(`[data-pick="${kind}"]`);
    const progress = box().querySelector(`[data-progress="${kind}"]`);
    const bar = progress.querySelector(".progress-bar"),
      text = progress.querySelector("p");
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("language", study.id);
    showError(null);
    progress.hidden = false;
    bar.style.width = "0%";
    text.textContent = translate("ui.uploading", { name: file.name });
    pick.disabled = true;
    try {
      const res = await fetch("/api/dict/import", { method: "POST", headers: { "X-MiningCat": "1" }, body: form });
      const data = await res.json();
      if (!res.ok) throw Object.assign(new Error(MiningCatI18n.message(data.error)), { title: data.title });
      text.textContent = translate("onboarding.importing", { title: data.title });
      const imported = await MiningCatUI.followImport(data.job, (message, fraction) => {
        text.textContent = translate("onboarding.importing_message", { title: data.title, message });
        bar.style.width = `${Math.round(fraction * 100)}%`;
      });
      text.textContent = translate("onboarding.imported", {
        title: data.title,
        count: MiningCatUI.importedCount(imported),
      });
      state = await api(`/api/onboarding?language=${encodeURIComponent(study.id)}`);
      refreshDone();
      show(step);
      progress.hidden = false; // The result stays under the button.
    } catch (err) {
      progress.hidden = true;
      showError(err);
    } finally {
      pick.disabled = false;
    }
  }

  // This section handles Anki.

  async function testAnki() {
    const button = $("onboarding-anki-test"),
      message = $("onboarding-anki-state");
    setBusy(button, true);
    showError(null);
    message.className = "small text-body-secondary m-0";
    message.textContent = translate("settings_anki.checking");
    try {
      const url = $("onboarding-anki-url").value.trim();
      if (url) await api("/api/anki/config", { url });
      anki = await api("/api/anki/status");
    } catch (err) {
      anki = { connected: false, decks: [], models: [], error: err.message };
    } finally {
      setBusy(button, false);
    }
    if (anki.connected) {
      message.className = "small text-success-emphasis m-0";
      message.replaceChildren(
        MiningCatUI.icon("check-lg", "me-1"),
        translate("onboarding.connected_to_anki", {
          version: anki.version,
          count: anki.decks.length,
          s: anki.decks.length === 1 ? "" : "s",
        }),
      );
      markDone("anki");
    } else {
      done.delete("anki");
      renderSteps();
      message.className = "small text-danger-emphasis m-0";
      message.textContent = translate("onboarding.anki_no_answer");
    }
  }

  let ankiTested = false;
  async function renderAnki() {
    if (!$("onboarding-anki-url").value) {
      try {
        $("onboarding-anki-url").value = (await api("/api/anki/config")).config.url;
      } catch {
        // The default URL stays.
      }
    }
    if (!ankiTested) {
      ankiTested = true;
      testAnki();
    }
  }

  // This section handles deck.

  function fillSelect(select, values, value) {
    select.replaceChildren(
      ...values.map(([optionValue, label]) => new Option(label, optionValue, false, optionValue === value)),
    );
  }

  async function renderDeck() {
    if (!anki.connected) {
      try {
        anki = await api("/api/anki/status");
      } catch {
        // AnkiConnect is offline.
      }
    }
    $("onboarding-deck-offline").hidden = anki.connected;
    $("onboarding-deck-form").hidden = !anki.connected;
    if (!anki.connected) return;
    $("onboarding-new-deck").textContent = state.new_deck;
    const own = anki.decks.filter((deck) => deck !== "Default" || anki.decks.length === 1);
    fillSelect(
      $("onboarding-deck-select"),
      own.map((deck) => [deck, deck]),
      state.deck || own[0],
    );
    $("onboarding-deck-select").disabled = !own.length;
    const existing = Boolean(state.deck && state.deck !== state.new_deck && anki.decks.includes(state.deck));
    box().querySelector(`input[name="onboarding-deck"][value="${existing ? "existing" : "new"}"]`).checked = true;
    const models = [
      [NOTE_TYPE, translate("onboarding.note_type_recommended", { name: NOTE_TYPE })],
      ...anki.models.filter((model) => model !== NOTE_TYPE).map((model) => [model, model]),
    ];
    fillSelect($("onboarding-model"), models, state.model || NOTE_TYPE);
    deckSaved(state.deck);
  }

  function deckSaved(deck) {
    const label = $("onboarding-deck-state");
    label.className = "small text-success-emphasis";
    label.replaceChildren(
      ...(deck
        ? [MiningCatUI.icon("check-lg", "me-1"), translate("onboarding.cards_go_to_deck", { name: study.name, deck })]
        : []),
    );
  }

  // MiningCat's note type is created or updated in Anki with its fields filled, while another note type's fields are guessed.
  // The deck is created when new, and the tags and fields already chosen for that note type are kept.
  async function saveDeck() {
    const button = $("onboarding-deck-save");
    setBusy(button, true);
    showError(null);
    try {
      const choice = box().querySelector('input[name="onboarding-deck"]:checked').value;
      const deck =
        choice === "new"
          ? (await api("/api/anki/deck", { language: study.id })).deck
          : $("onboarding-deck-select").value;
      if (!deck) throw new Error(translate("onboarding.choose_deck"));
      const model = $("onboarding-model").value;
      const { config } = await api("/api/anki/config");
      const saved = (config.notes || {})[study.id] || {};
      let fields = saved.model === model ? saved.fields : null;
      if (model === NOTE_TYPE) {
        const installed = await api("/api/anki/note-type", { language: study.id });
        fields = { ...installed.templates, ...(fields || {}) };
      } else if (!fields || !Object.keys(fields).length) {
        const data = await api(
          `/api/anki/fields?model=${encodeURIComponent(model)}&language=${encodeURIComponent(study.id)}`,
        );
        fields = Object.fromEntries(data.fields.map((name) => [name, data.guess[name] || ""]));
      }
      await api("/api/anki/config", {
        notes: { [study.id]: { deck, model, fields, tags: saved.tags || "mining-cat" } },
      });
      state = { ...state, deck, model };
      if (!anki.decks.includes(deck)) anki.decks = [...anki.decks, deck].sort();
      deckSaved(deck);
      markDone("deck");
    } catch (err) {
      showError(err);
    } finally {
      setBusy(button, false);
    }
  }

  // This section handles components.

  async function renderComponents() {
    const list = $("onboarding-components");
    if (list.childElementCount) return;
    let components;
    try {
      ({ components } = await api("/api/components"));
    } catch {
      return;
    }
    list.replaceChildren(
      ...components.map((component) => {
        const row = Object.assign(document.createElement("div"), {
          className: "d-flex align-items-center gap-2 border-bottom pb-2",
        });
        const text = Object.assign(document.createElement("div"), { className: "me-auto" });
        text.append(
          Object.assign(document.createElement("div"), {
            className: "fw-medium",
            textContent: MiningCatI18n.message(component.label),
          }),
          Object.assign(document.createElement("div"), {
            className: "small text-body-secondary",
            textContent: MiningCatI18n.message(component.description),
          }),
        );
        const badge = Object.assign(document.createElement("span"), {
          className: component.installed ? "badge text-bg-success" : "small text-body-secondary text-nowrap",
          textContent: component.installed
            ? translate("onboarding.installed")
            : MiningCatI18n.megabytes(component.size_mb),
        });
        row.append(text, badge);
        return row;
      }),
    );
  }

  // This section handles opening and closing.

  function refreshDone() {
    if (state.dictionaries) done.add("dictionary");
    if (state.frequency_lists) done.add("frequency");
    if (state.deck) done.add("deck");
  }

  // The first step not done yet (the components: everything else is).
  const firstToDo = () =>
    Math.max(
      0,
      STEPS.findIndex(([name]) => !done.has(name) && name !== "anki"),
    );

  async function finish() {
    try {
      await api("/api/onboarding/done", { language: study.id });
    } catch {
      // The setup opens again next time.
    }
  }

  async function close() {
    await finish();
    MiningCatUI.hideModal(box());
  }

  // The home page's "Guided setup" button: only while something is left to set up.
  function showButton() {
    const button = $("open-onboarding");
    if (button) button.hidden = Boolean(state && state.complete);
  }

  // Opens the guided setup of `language` ({id, name...}): only when it isn't set up yet, unless `force`.
  // `closed`: called once it's closed, the language's setup possibly changed.
  async function open(language, { force = false, closed = null } = {}) {
    study = language;
    try {
      state = await api(`/api/onboarding?language=${encodeURIComponent(study.id)}`);
    } catch {
      return false;
    }
    showButton();
    if (!force && !state.show) return false;
    // When an installation is done, the steps it completes are ticked.
    const installed = async () => {
      try {
        state = await api(`/api/onboarding?language=${encodeURIComponent(language.id)}`);
      } catch {
        return;
      }
      if (study.id !== language.id) return; // Another language's setup is open now.
      refreshDone();
      // Only list steps are redrawn, so a deck being chosen meanwhile is not reset.
      if (["dictionary", "frequency"].includes(STEPS[step][0])) show(step);
      else renderSteps();
    };
    pickers = {};
    for (const kind of ["dictionary", "frequency"]) {
      pickers[kind] = MiningCatRecommended.create({ language, kind, tickDefaults: true, installed });
      try {
        await pickers[kind].load();
      } catch {
        // Nothing is offered when the list cannot load.
      }
    }
    onClose = closed;
    done = new Set();
    ankiTested = false;
    anki = { connected: false, decks: [], models: [] };
    $("onboarding-components").replaceChildren();
    for (const progress of box().querySelectorAll("[data-progress]")) progress.hidden = true;
    $("onboarding-anki-state").textContent = "";
    for (const name of box().querySelectorAll(".onboarding-language")) name.textContent = study.name;
    refreshDone();
    show(firstToDo());
    MiningCatUI.showModal(box());
    return true;
  }

  function init() {
    if (!box()) return;
    for (const kind of ["dict", "freq"]) {
      const input = box().querySelector(`[data-file="${kind}"]`);
      box()
        .querySelector(`[data-pick="${kind}"]`)
        .addEventListener("click", () => input.click());
      input.addEventListener("change", () => {
        const file = input.files[0];
        input.value = "";
        importFile(kind, file);
      });
    }
    $("onboarding-anki-test").addEventListener("click", testAnki);
    $("onboarding-anki-url").addEventListener("keydown", (event) => {
      if (event.key === "Enter") testAnki();
    });
    $("onboarding-code-copy").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText("2055492159");
        MiningCatUI.toast(translate("home_onboarding.code_copied"), "success");
      } catch {
        // The code stays selectable for a manual copy.
      }
    });
    $("onboarding-deck-select").addEventListener("change", () => {
      box().querySelector('input[name="onboarding-deck"][value="existing"]').checked = true;
    });
    $("onboarding-deck-save").addEventListener("click", saveDeck);
    $("onboarding-back").addEventListener("click", () => show(step - 1));
    $("onboarding-next").addEventListener("click", () => show(step + 1));
    $("onboarding-skip").addEventListener("click", () => show(step + 1));
    $("onboarding-close").addEventListener("click", close);
    $("onboarding-finish").addEventListener("click", close);
    $("onboarding-components-open").addEventListener("click", async (event) => {
      event.preventDefault();
      const { href } = event.currentTarget; // The href is read now, since the event's target is gone once the event is over.
      await finish();
      location.href = href;
    });
    box().addEventListener("hidden.bs.modal", () => {
      showButton();
      if (onClose) onClose(state);
    });
  }

  document.addEventListener("DOMContentLoaded", init);
  return { open };
})();
