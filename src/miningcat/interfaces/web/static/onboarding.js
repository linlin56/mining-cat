// The guided setup of a language, on the home page (templates/home.html, blueprints/profile.py): a dictionary, a
// frequency list, Anki and AnkiConnect, the deck of the cards, then the components. It opens on its own while the
// language has no dictionary or no Anki deck, until the user finishes or closes it.
"use strict";

window.MiningCatOnboarding = (() => {
  const $ = (id) => document.getElementById(id);
  const box = () => $("onboarding");
  const NOTE_TYPE = "MiningCat"; // MiningCat's note type (domain/cards/note_type)
  const STEPS = [
    ["dictionary", "Dictionary"],
    ["frequency", "Frequency list"],
    ["anki", "Anki"],
    ["deck", "Deck"],
    ["components", "Components"],
  ];

  let study = null; // the language set up ({id, name...})
  let state = null; // what it already has (/api/onboarding)
  // The dictionaries and frequency lists MiningCat installs in one click (/api/dict/recommended), and those ticked.
  let recommended = [];
  let ticked = new Set();
  // What's being installed: "language:kind" ("zh:dictionary"), the setup possibly opened for another language since.
  const installing = new Set();
  const busy = (kind) => installing.has(`${study.id}:${kind}`);
  const results = {}; // kind -> the last installation's summary, shown under its list
  let anki = { connected: false, decks: [], models: [] };
  let step = 0;
  let done = new Set(); // the steps done (ticked in the list)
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
      throw Object.assign(new Error(data.error || `Request failed (${res.status})`), { title: data.title || "Error" });
    return data;
  }

  // Errors are shown in the dialog itself: another modal over this one would be hidden behind its backdrop.
  function showError(err) {
    $("onboarding-error").textContent = err
      ? `${err.title && err.title !== "Error" ? `${err.title}: ` : ""}${err.message || err}`
      : "";
    $("onboarding-error").hidden = !err;
  }

  const plural = (n, one, many) => `${n.toLocaleString(UI_LOCALE)} ${n === 1 ? one : many}`;

  function setBusy(button, busy) {
    button.disabled = busy;
    button.querySelector(".spinner-border").hidden = !busy;
    button.querySelector(".bi").hidden = busy;
  }

  function renderSteps() {
    $("onboarding-steps").replaceChildren(
      ...STEPS.map(([name, label], i) => {
        const item = document.createElement("li");
        item.classList.toggle("done", done.has(name) && i !== step);
        if (i === step) item.setAttribute("aria-current", "step");
        const dot = Object.assign(document.createElement("span"), { className: "mc-step-dot" });
        if (done.has(name) && i !== step) {
          const check = Object.assign(document.createElement("i"), { className: "bi bi-check-lg" });
          check.setAttribute("aria-label", "done");
          dot.append(check);
        } else dot.textContent = i + 1;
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

  // ------------------------------------------------------------ dictionary and frequency list

  function link(label, href) {
    const a = Object.assign(document.createElement("a"), {
      href,
      target: "_blank",
      rel: "noopener",
      textContent: `${label} `,
    });
    const i = Object.assign(document.createElement("i"), { className: "bi bi-box-arrow-up-right" });
    i.setAttribute("aria-hidden", "true");
    a.append(i);
    return a;
  }

  function renderDictionary() {
    renderRecommended("dictionary");
    renderImported("dict", state.dictionaries, ["dictionary", "dictionaries"]);
  }

  function renderFrequency() {
    renderRecommended("frequency");
    renderImported("freq", state.frequency_lists, ["frequency list", "frequency lists"]);
  }

  // The recommended dictionaries and lists, installed in one click.

  const megabytes = (mb) =>
    mb < 1 ? "< 1 MB" : `${mb.toLocaleString(UI_LOCALE, { maximumFractionDigits: mb < 10 ? 1 : 0 })} MB`;

  const element = (tag, className, text) =>
    Object.assign(document.createElement(tag), { className, ...(text === undefined ? {} : { textContent: text }) });

  function sourceRow(source) {
    const row = element("div", "form-check border rounded py-2 pe-2 ps-5 m-0");
    const input = element("input", "form-check-input");
    input.type = "checkbox";
    input.id = `onboarding-source-${source.id}`;
    input.checked = source.installed || ticked.has(source.id);
    input.disabled = source.installed || busy(source.kind);
    input.addEventListener("change", () => {
      if (input.checked) ticked.add(source.id);
      else ticked.delete(source.id);
      updateInstallButton(source.kind);
    });
    const label = element("label", "form-check-label d-flex flex-wrap align-items-baseline gap-2");
    label.htmlFor = input.id;
    label.append(
      element("span", "fw-medium", source.title),
      source.installed
        ? element("span", "badge text-bg-success", "Installed")
        : element("span", "badge text-bg-light border", megabytes(source.size_mb)),
    );
    const origin = element("div", "small");
    origin.append(link("Source", source.source_url));
    row.append(input, label, element("div", "small", source.description), origin);
    if (source.note) row.append(element("div", "small text-warning-emphasis", source.note));
    return row;
  }

  function updateInstallButton(kind) {
    const area = box().querySelector(`[data-recommended="${kind}"]`);
    const button = area.querySelector("[data-install]");
    if (!button) return;
    const chosen = recommended.filter((s) => s.kind === kind && !s.installed && ticked.has(s.id));
    const total = chosen.reduce((sum, s) => sum + s.size_mb, 0);
    button.disabled = !chosen.length || busy(kind);
    button.querySelector("[data-label]").textContent = chosen.length
      ? `Install ${plural(chosen.length, kind === "dictionary" ? "dictionary" : "list", kind === "dictionary" ? "dictionaries" : "lists")} (${megabytes(total)})`
      : "Install";
  }

  function renderRecommended(kind) {
    const area = box().querySelector(`[data-recommended="${kind}"]`);
    const own = recommended.filter((s) => s.kind === kind);
    if (!own.length) {
      area.replaceChildren(
        element(
          "p",
          "small m-0",
          `MiningCat has no ${kind === "dictionary" ? "dictionary" : "frequency list"} to install in one click for ${study.name} yet.`,
        ),
      );
      return;
    }
    const button = element("button", "btn btn-primary");
    button.type = "button";
    button.dataset.install = kind;
    const spinner = element("span", "spinner-border spinner-border-sm");
    spinner.hidden = !busy(kind);
    const icon = element("i", "bi bi-download");
    icon.hidden = busy(kind);
    button.append(spinner, icon, " ", element("span", "", ""));
    button.lastChild.dataset.label = "";
    button.addEventListener("click", () => installChosen(kind));
    const progress = element("div", "");
    progress.dataset.installProgress = kind;
    progress.hidden = !busy(kind) && !results[kind];
    const bar = element("div", "progress");
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-label", "Installation");
    bar.style.height = ".5rem";
    bar.hidden = !busy(kind);
    bar.append(element("div", "progress-bar"));
    progress.append(bar, element("p", "small text-body-secondary mt-1 mb-0 mc-pre-line", results[kind] || ""));
    const actions = element("div", "d-flex flex-wrap align-items-center gap-2");
    actions.append(button);
    // nothing left to install: no button
    actions.hidden = own.every((s) => s.installed) && !busy(kind);
    const intro = element(
      "p",
      "m-0",
      `These open ${kind === "dictionary" ? "dictionaries" : "lists"} install in one click: MiningCat downloads them from their makers' sites.`,
    );
    area.replaceChildren(intro, ...own.map(sourceRow), actions, progress);
    updateInstallButton(kind);
  }

  // Follows an import job (an upload's or an installation's) until it's done: returns the dictionary imported.
  // `report(message, fraction)` after each step.
  async function follow(job, report) {
    for (;;) {
      await new Promise((resolve) => setTimeout(resolve, 600));
      const status = await api(`/api/dict/import/${job}`);
      if (status.error) throw Object.assign(new Error(status.error), { title: "Import failed" });
      report(status.message, status.progress);
      if (status.done) return status.dictionary;
    }
  }

  // Installs the ticked sources of a kind, one after the other: one that fails doesn't stop the others.
  async function installChosen(kind) {
    const chosen = recommended.filter((s) => s.kind === kind && !s.installed && ticked.has(s.id));
    if (!chosen.length || busy(kind)) return;
    // the setup may be closed and opened again for another language meanwhile: this one is installed to the end
    const language = study;
    const key = `${language.id}:${kind}`;
    const shown = () => study.id === language.id;
    installing.add(key);
    delete results[kind];
    showError(null);
    renderRecommended(kind);
    // looked up at each step: going back and forth between the steps draws the list again
    const report = (message, fraction) => {
      if (!shown()) return;
      const area = box().querySelector(`[data-recommended="${kind}"]`);
      area.querySelector("[data-install-progress] p").textContent = message;
      area.querySelector(".progress-bar").style.width = `${Math.round(fraction * 100)}%`;
    };
    const failed = [];
    for (const [i, source] of chosen.entries()) {
      const counter = chosen.length > 1 ? ` (${i + 1}/${chosen.length})` : "";
      report(`“${source.title}”${counter}: starting…`, 0);
      try {
        const { job } = await api("/api/dict/recommended/install", { language: language.id, id: source.id });
        await follow(job, (message, fraction) => report(`“${source.title}”${counter}: ${message}`, fraction));
        source.installed = true;
        ticked.delete(source.id);
      } catch (err) {
        failed.push(`“${source.title}”: ${err.message}`);
      }
    }
    installing.delete(key);
    if (!shown()) return; // another language's setup is open now: it has its own list
    const installed = chosen.filter((s) => s.installed).map((s) => s.title);
    results[kind] = [
      installed.length ? `✓ Installed: ${installed.join(", ")}.` : "",
      ...(failed.length ? ["Not installed:", ...failed] : []),
    ]
      .filter(Boolean)
      .join("\n");
    try {
      state = await api(`/api/onboarding?language=${encodeURIComponent(study.id)}`);
      // the setup may have been opened again meanwhile, with its own copy of the list
      ({ sources: recommended } = await api(`/api/dict/recommended?language=${encodeURIComponent(study.id)}`));
    } catch {
      /* the counts stay as they were */
    }
    refreshDone();
    if (STEPS[step][0] === kind) show(step);
    else renderRecommended(kind);
  }

  function renderImported(kind, count, [one, many]) {
    const label = box().querySelector(`[data-state="${kind}"]`);
    label.className = count ? "small text-success-emphasis" : "small text-body-secondary";
    label.textContent = count ? `✓ You have ${plural(count, one, many)} for ${study.name}.` : "";
  }

  // `kind`: "dict" or "freq". A frequency list imported here is added to the lists used for the recommendations.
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
    text.textContent = `Uploading ${file.name}…`;
    pick.disabled = true;
    try {
      const res = await fetch("/api/dict/import", { method: "POST", headers: { "X-MiningCat": "1" }, body: form });
      const data = await res.json();
      if (!res.ok) throw Object.assign(new Error(data.error), { title: data.title });
      text.textContent = `Importing “${data.title}”…`;
      const d = await follow(data.job, (message, fraction) => {
        text.textContent = `Importing “${data.title}”: ${message}`;
        bar.style.width = `${Math.round(fraction * 100)}%`;
      });
      const [count, unit] = d.term_count
        ? [d.term_count, "terms"]
        : d.kanji_count
          ? [d.kanji_count, "characters"]
          : [d.meta_count, "frequencies"];
      text.textContent = `“${data.title}” imported: ${count.toLocaleString(UI_LOCALE)} ${unit}.`;
      if (d.meta_count) {
        const { chosen } = await api(`/api/frequency/lists?language=${encodeURIComponent(study.id)}`);
        if (!chosen.includes(d.id)) await api("/api/frequency/list", { language: study.id, ids: [...chosen, d.id] });
      }
      state = await api(`/api/onboarding?language=${encodeURIComponent(study.id)}`);
      refreshDone();
      show(step);
      progress.hidden = false; // the result stays under the button
    } catch (err) {
      progress.hidden = true;
      showError(err);
    } finally {
      pick.disabled = false;
    }
  }

  // ------------------------------------------------------------ Anki

  async function testAnki() {
    const button = $("onboarding-anki-test"),
      message = $("onboarding-anki-state");
    setBusy(button, true);
    showError(null);
    message.className = "small text-body-secondary m-0";
    message.textContent = "Checking Anki…";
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
      message.textContent = `✓ Connected to Anki (AnkiConnect ${anki.version}): ${plural(anki.decks.length, "deck", "decks")}.`;
      markDone("anki");
    } else {
      done.delete("anki");
      renderSteps();
      message.className = "small text-danger-emphasis m-0";
      message.textContent =
        "Anki doesn't answer. Is it open, with AnkiConnect installed and Anki restarted since? " +
        "You can also skip this step: your cards then wait in MiningCat (Settings › Cards exports them as .apkg).";
    }
  }

  let ankiTested = false;
  async function renderAnki() {
    if (!$("onboarding-anki-url").value) {
      try {
        $("onboarding-anki-url").value = (await api("/api/anki/config")).config.url;
      } catch {
        /* the default */
      }
    }
    if (!ankiTested) {
      ankiTested = true;
      testAnki();
    }
  }

  // ------------------------------------------------------------ deck

  function fillSelect(select, values, value) {
    select.replaceChildren(...values.map(([v, label]) => new Option(label, v, false, v === value)));
  }

  async function renderDeck() {
    if (!anki.connected) {
      try {
        anki = await api("/api/anki/status");
      } catch {
        /* offline */
      }
    }
    $("onboarding-deck-offline").hidden = anki.connected;
    $("onboarding-deck-form").hidden = !anki.connected;
    if (!anki.connected) return;
    $("onboarding-new-deck").textContent = state.new_deck;
    const own = anki.decks.filter((d) => d !== "Default" || anki.decks.length === 1);
    fillSelect(
      $("onboarding-deck-select"),
      own.map((d) => [d, d]),
      state.deck || own[0],
    );
    $("onboarding-deck-select").disabled = !own.length;
    const existing = Boolean(state.deck && state.deck !== state.new_deck && anki.decks.includes(state.deck));
    box().querySelector(`input[name="onboarding-deck"][value="${existing ? "existing" : "new"}"]`).checked = true;
    const models = [
      [NOTE_TYPE, `${NOTE_TYPE} (recommended)`],
      ...anki.models.filter((m) => m !== NOTE_TYPE).map((m) => [m, m]),
    ];
    fillSelect($("onboarding-model"), models, state.model || NOTE_TYPE);
    deckSaved(state.deck);
  }

  function deckSaved(deck) {
    const label = $("onboarding-deck-state");
    label.className = "small text-success-emphasis";
    label.textContent = deck ? `✓ Your ${study.name} cards go to “${deck}”.` : "";
  }

  // The deck (created when new) and the note type: MiningCat's is created or updated in Anki, its fields filled;
  // another one's fields are guessed. The tags and the fields already chosen for that note type are kept.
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
      if (!deck) throw new Error("Choose a deck.");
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

  // ------------------------------------------------------------ components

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
      ...components.map((c) => {
        const row = Object.assign(document.createElement("div"), {
          className: "d-flex align-items-center gap-2 border-bottom pb-2",
        });
        const text = Object.assign(document.createElement("div"), { className: "me-auto" });
        text.append(
          Object.assign(document.createElement("div"), { className: "fw-medium", textContent: c.label }),
          Object.assign(document.createElement("div"), {
            className: "small text-body-secondary",
            textContent: c.description,
          }),
        );
        const badge = Object.assign(document.createElement("span"), {
          className: c.installed ? "badge text-bg-success" : "small text-body-secondary text-nowrap",
          textContent: c.installed
            ? "Installed"
            : c.size_mb >= 1000
              ? `${(c.size_mb / 1000).toFixed(1)} GB`
              : `${c.size_mb} MB`,
        });
        row.append(text, badge);
        return row;
      }),
    );
  }

  // ------------------------------------------------------------ opening and closing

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
      /* opens again next time */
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
    try {
      ({ sources: recommended } = await api(`/api/dict/recommended?language=${encodeURIComponent(study.id)}`));
    } catch {
      recommended = [];
    }
    ticked = new Set(recommended.filter((s) => s.checked && !s.installed).map((s) => s.id));
    for (const kind of Object.keys(results)) delete results[kind];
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
    $("onboarding-anki-url").addEventListener("keydown", (e) => {
      if (e.key === "Enter") testAnki();
    });
    $("onboarding-code-copy").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText("2055492159");
        MiningCatUI.toast("Code copied", "success");
      } catch {
        /* selectable */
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
    $("onboarding-components-open").addEventListener("click", async (e) => {
      e.preventDefault();
      const { href } = e.currentTarget; // gone once the event is over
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
