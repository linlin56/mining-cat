// MiningCat Settings page: dictionaries, languages & words, Anki, cards.
"use strict";

const $ = (id) => document.getElementById(id);

// Everything here is about the language studied (chosen on the home page, see application/study_language.py).
const STUDY = document.body.dataset.study;

const settingsState = {
  languages: [],
  anki: { decks: [], models: [], connected: false },
  config: null,
  cardFields: {},
};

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

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) if (child !== null && child !== undefined && child !== false) node.append(child);
  return node;
}

// Resolves to whether the button of value true was clicked (ui.js).
function dialog(title, message, buttons) {
  return MiningCatUI.dialog(title, message, buttons).then((value) => value === "true");
}
const showError = (err) => dialog(err.title || "Error", err.message || String(err));
const confirmBox = (title, message, label) =>
  dialog(title, message, [
    { label: "Cancel", value: false },
    { label, value: true, primary: true },
  ]);

// A Bootstrap icon, for the buttons without a label.
const icon = (name) => el("i", { class: `bi bi-${name}`, "aria-hidden": "true" });
const EMPTY = "text-body-secondary small m-0";

const langName = (id) => (settingsState.languages.find((language) => language.id === id) || { name: id }).name;

function options(select, values, value) {
  select.replaceChildren(
    ...values.map((value) => (Array.isArray(value) ? new Option(value[1], value[0]) : new Option(value, value))),
  );
  if (value !== undefined) select.value = value;
}

// This section handles tabs.

function showTab() {
  const name = (location.hash || "#dictionaries").slice(1);
  for (const tab of document.querySelectorAll("[data-tab]")) {
    tab.setAttribute("aria-selected", String(tab.dataset.tab === name));
    tab.classList.toggle("active", tab.dataset.tab === name);
  }
  for (const panel of document.querySelectorAll(".tab-panel")) panel.hidden = panel.id !== `tab-${name}`;
  if (name === "cards") loadCards();
  if (name === "languages") loadWords();
  if (name === "anki") refreshAnki();
  if (name === "translation") renderTranslation();
  if (name === "voice") {
    renderLocalVoice();
    renderElevenLabs();
  }
  if (name === "ereader") loadEreader();
}

// This section handles dictionaries.

// A dictionary that only has word frequencies: listed with the frequency lists, not with the dictionaries.
const frequencyOnly = (dictionary, frequencyIds) =>
  frequencyIds.has(dictionary.id) && !dictionary.term_count && !dictionary.kanji_count;

// These are the one-click pickers by kind (recommended.js), drawn again when a dictionary is imported or deleted.
// That keeps the installed marks right, while an installation redraws its own picker.
let recommendedPickers = null;

async function refreshRecommended() {
  if (!STUDY) return;
  if (!recommendedPickers) {
    const language = {
      id: STUDY,
      name: (settingsState.languages || []).find((language) => language.id === STUDY)?.name || STUDY,
    };
    const installed = async () => {
      await loadDictionaries();
      await loadFrequency();
    };
    recommendedPickers = ["dictionary", "frequency"].map((kind) =>
      MiningCatRecommended.create({ language, kind, installed }),
    );
  }
  const sources = await MiningCatRecommended.fetchSources({ id: STUDY });
  for (const picker of recommendedPickers) {
    await picker.load(sources);
    picker.render($(`${picker.kind}-recommended`));
  }
}

async function loadDictionaries() {
  const [{ dictionaries }, { lists }] = await Promise.all([
    api("/api/dict"),
    api(`/api/frequency/lists?language=${STUDY}`),
  ]);
  const frequencyIds = new Set(lists.map((list) => list.id));
  const box = $("dict-list");
  const list = dictionaries.filter(
    (dictionary) => dictionary.language === STUDY && !frequencyOnly(dictionary, frequencyIds),
  );
  if (!list.length) {
    box.replaceChildren(el("p", { class: EMPTY, text: "No dictionary yet." }));
    return;
  }
  box.replaceChildren(
    el(
      "div",
      { class: "list-group" },
      ...list.map((listed, index) => {
        const enabled = el("input", {
          type: "checkbox",
          class: "form-check-input m-0",
          checked: Boolean(listed.enabled),
          "aria-label": `Use ${listed.title}`,
        });
        enabled.addEventListener("change", async () => {
          try {
            await api(`/api/dict/${listed.id}`, { enabled: enabled.checked });
            loadDictionaries();
            loadFrequency();
          } catch (err) {
            showError(err);
          }
        });
        const move = async (delta) => {
          const ids = list.map((dictionary) => dictionary.id);
          const swapIndex = index + delta;
          [ids[index], ids[swapIndex]] = [ids[swapIndex], ids[index]];
          const others = dictionaries
            .filter((dictionary) => !ids.includes(dictionary.id))
            .map((dictionary) => dictionary.id); // These are other languages and frequency lists.
          try {
            await api("/api/dict/reorder", { ids: [...ids, ...others] });
            loadDictionaries();
            loadFrequency();
          } catch (err) {
            showError(err);
          }
        };
        const counts = [
          listed.term_count ? `${listed.term_count.toLocaleString(UI_LOCALE)} terms` : null,
          listed.kanji_count ? `${listed.kanji_count.toLocaleString(UI_LOCALE)} characters` : null,
          listed.stroke_count ? `${listed.stroke_count.toLocaleString(UI_LOCALE)} stroke orders` : null,
          // The makers of a stroke order are credited as their licenses ask, such as the Ministry of Education for taiwan-strokes.
          listed.stroke_count && listed.author ? `© ${listed.author}` : null,
          listed.meta_count ? `${listed.meta_count.toLocaleString(UI_LOCALE)} frequency/pitch entries` : null,
        ]
          .filter(Boolean)
          .join(" · ");
        const panel = displayPanel(listed);
        panel.hidden = !openDisplays.has(listed.id);
        const shown = el(
          "button",
          {
            class: "btn btn-sm btn-outline-secondary",
            type: "button",
            title: "What the popup and the cards show",
            "aria-label": `What the popup and the cards show of ${listed.title}`,
            "aria-expanded": String(!panel.hidden),
            onclick: (event) => {
              panel.hidden = !panel.hidden;
              event.currentTarget.setAttribute("aria-expanded", String(!panel.hidden));
              if (panel.hidden) openDisplays.delete(listed.id);
              else openDisplays.add(listed.id);
            },
          },
          icon("sliders"),
        );
        return el(
          "div",
          { class: "list-group-item d-flex flex-wrap align-items-center gap-2" },
          enabled,
          el(
            "div",
            {
              class: `flex-grow-1 fw-semibold${listed.enabled ? "" : " text-body-secondary text-decoration-line-through"}`,
            },
            listed.title,
            el("small", {
              class: "d-block fw-normal text-body-secondary",
              text: [listed.revision, counts].filter(Boolean).join(" · "),
            }),
          ),
          el(
            "div",
            { class: "btn-group btn-group-sm" },
            el(
              "button",
              {
                class: "btn btn-outline-secondary",
                type: "button",
                title: "Move up",
                "aria-label": "Move up",
                disabled: index === 0,
                onclick: () => move(-1),
              },
              icon("arrow-up"),
            ),
            el(
              "button",
              {
                class: "btn btn-outline-secondary",
                type: "button",
                title: "Move down",
                "aria-label": "Move down",
                disabled: index === list.length - 1,
                onclick: () => move(1),
              },
              icon("arrow-down"),
            ),
          ),
          shown,
          el(
            "button",
            {
              class: "btn btn-sm btn-outline-danger",
              type: "button",
              title: "Delete",
              "aria-label": `Delete ${listed.title}`,
              onclick: async () => {
                if (
                  !(await confirmBox(
                    "Delete dictionary",
                    `Delete “${listed.title}”? You can import it again later.`,
                    "Delete",
                  ))
                )
                  return;
                try {
                  await api(`/api/dict/${listed.id}/delete`, {});
                  loadDictionaries();
                  loadFrequency();
                  refreshRecommended().catch(showError);
                } catch (err) {
                  showError(err);
                }
              },
            },
            icon("trash"),
          ),
          panel,
        );
      }),
    ),
  );
}

// These are the parts of a dictionary's definitions (catalog.PARTS) that the popup shows and the card creator ticks at first.
// The card creator still offers the others.
const DEFINITION_PARTS = [
  ["translations", "Translations"],
  ["monolingual", "Definitions in the word's language"],
  ["examples", "Examples"],
  ["forms", "Forms of other words (casa → casar)"],
  ["notes", "Notes (grammar, etymology, spellings)"],
  ["source", "Source link"],
];
const openDisplays = new Set(); // These dictionaries keep their panel open when the list is drawn again.

function displayPanel(display) {
  const row = (where, label, chosen) => {
    const boxes = DEFINITION_PARTS.map(([key, text]) => {
      const box = el("input", { type: "checkbox", class: "form-check-input", checked: chosen.includes(key) });
      box.addEventListener("change", async () => {
        const parts = DEFINITION_PARTS.filter((_, index) => boxes[index].querySelector("input").checked).map(
          ([item]) => item,
        );
        // Saving waits for the dictionary's last change, so quick clicks are saved in order and the last one wins.
        const saved = (display.saving || Promise.resolve()).then(() =>
          api(`/api/dict/${display.id}/display`, { [where]: parts }),
        );
        display.saving = saved.catch(() => {});
        try {
          display.display = (await saved).display;
        } catch (err) {
          box.checked = !box.checked;
          showError(err);
        }
      });
      return el(
        "label",
        { class: "form-check form-check-inline me-3 mb-0" },
        box,
        el("span", { class: "form-check-label", text }),
      );
    });
    return el(
      "div",
      {},
      el("div", { class: "fw-semibold mb-1", text: label }),
      el("div", { class: "d-flex flex-wrap" }, ...boxes),
    );
  };
  return el(
    "div",
    { class: "w-100 vstack gap-2 small border-top pt-2 mt-1" },
    row("popup", "Popup", display.display.popup),
    row("card", "Cards: ticked at first", display.display.card || ["translations"]),
    el("p", {
      class: "text-body-secondary m-0",
      text: "The card creator ticks these parts at first; you can still tick or untick them for each card.",
    }),
  );
}

// This section handles frequency lists.

async function loadFrequency() {
  const {
    lists,
    chosen,
    frontier,
    limit_base: base,
    limit_per_known_word: perWord,
  } = await api(`/api/frequency/lists?language=${STUDY}`);
  const box = $("freq-lists");
  // The ticked lists are combined (see frequency.py).
  box.replaceChildren(
    ...(lists.length
      ? lists.map((list) => {
          const id = `freq-list-${list.id}`;
          const check = el("input", {
            type: "checkbox",
            class: "form-check-input",
            id,
            value: String(list.id),
            checked: chosen.includes(list.id),
            disabled: !list.enabled,
          });
          check.addEventListener("change", async () => {
            const ids = [...box.querySelectorAll("input:checked")].map((checkbox) => Number(checkbox.value));
            try {
              await api("/api/frequency/list", { language: STUDY, ids });
              loadFrequency();
            } catch (err) {
              showError(err);
            }
          });
          const remove = el(
            "button",
            {
              class: "btn btn-sm btn-link text-danger p-0",
              type: "button",
              title: "Delete",
              "aria-label": `Delete ${list.title}`,
              onclick: async () => {
                const what = list.has_terms
                  ? `“${list.title}” is a dictionary too: its definitions will be deleted as well.`
                  : `Delete “${list.title}”?`;
                if (!(await confirmBox("Delete frequency list", `${what} You can import it again later.`, "Delete")))
                  return;
                try {
                  await api(`/api/dict/${list.id}/delete`, {});
                  loadDictionaries();
                  loadFrequency();
                  refreshRecommended().catch(showError);
                } catch (err) {
                  showError(err);
                }
              },
            },
            icon("trash"),
          );
          // A disabled list that is a dictionary too is enabled again with the dictionaries; one that isn't, here.
          const enable =
            !list.enabled && !list.has_terms
              ? el("button", {
                  class: "btn btn-sm btn-link p-0",
                  type: "button",
                  text: "Enable",
                  onclick: async () => {
                    try {
                      await api(`/api/dict/${list.id}`, { enabled: true });
                      loadFrequency();
                    } catch (err) {
                      showError(err);
                    }
                  },
                })
              : null;
          return el(
            "div",
            { class: "d-flex align-items-center gap-2" },
            el(
              "div",
              { class: "form-check m-0" },
              check,
              el(
                "label",
                { class: "form-check-label", for: id },
                list.enabled ? list.title : `${list.title} (disabled)`,
                list.meta_count
                  ? el("small", {
                      class: "text-body-secondary ms-2",
                      text: `${list.meta_count.toLocaleString(UI_LOCALE)} entries`,
                    })
                  : "",
              ),
            ),
            ...(enable ? [enable] : []),
            remove,
          );
        })
      : [el("p", { class: EMPTY, text: "No frequency list yet." })]),
  );
  const several = frontier && frontier.dictionaries.length > 1;
  $("freq-next").hidden = !frontier;
  $("freq-frontier").textContent = frontier
    ? `You know ${frontier.known.toLocaleString(UI_LOCALE)} of the ${frontier.words.toLocaleString(UI_LOCALE)} words of ${several ? "these lists" : "this list"}: ` +
      "sentences are recommended " +
      `for words up to #${frontier.limit.toLocaleString(UI_LOCALE)} (${base.toLocaleString(UI_LOCALE)} + ${perWord} per word you know).`
    : "No frequency list used: every sentence with one new word is recommended, frequent or not.";
}

// `kind` is "dict" or "freq": the card whose button and progress bar show the import.
async function importDictionary(file, kind = "dict") {
  if (!file) return;
  const form = new FormData();
  form.append("file", file, file.name);
  form.append("language", STUDY);
  const progress = $(`${kind}-progress`);
  progress.hidden = false;
  $(`${kind}-progress-bar`).style.width = "0%";
  $(`${kind}-progress-text`).textContent = `Uploading ${file.name}…`;
  $(`${kind}-pick`).disabled = true;
  try {
    const res = await fetch("/api/dict/import", { method: "POST", headers: { "X-MiningCat": "1" }, body: form });
    const data = await res.json();
    if (!res.ok) throw Object.assign(new Error(data.error), { title: data.title });
    $(`${kind}-progress-text`).textContent = `Importing “${data.title}”…`;
    // The server adds an imported frequency list to the lists used.
    const imported = await MiningCatUI.followImport(data.job, (message, fraction) => {
      $(`${kind}-progress-bar`).style.width = `${Math.round(fraction * 100)}%`;
      $(`${kind}-progress-text`).textContent = `Importing “${data.title}”: ${message}`;
    });
    $(`${kind}-progress-text`).textContent = `“${data.title}” imported: ${MiningCatUI.importedCount(imported)}.`;
    loadDictionaries();
    loadFrequency();
    refreshRecommended().catch(showError);
  } catch (err) {
    progress.hidden = true;
    showError(err);
  } finally {
    $(`${kind}-pick`).disabled = false;
  }
}

// This section handles languages & words.

async function loadLanguages() {
  const data = await api("/api/mining/languages");
  settingsState.languages = data.languages;
  const study = settingsState.languages.find((language) => language.id === STUDY);
  const radios = (language, choices, current, path, key) => {
    const row = el(
      "div",
      { role: "radiogroup", "aria-label": language.name },
      el("span", { class: "fw-semibold me-3", text: language.name }),
    );
    for (const [value, label] of choices) {
      const radio = el("input", {
        type: "radio",
        class: "form-check-input",
        name: `${key}-${language.id}`,
        value,
        checked: current === value,
      });
      radio.addEventListener("change", () => api(path, { language: language.id, [key]: value }).catch(showError));
      row.append(
        el(
          "label",
          { class: "form-check form-check-inline" },
          radio,
          el("span", { class: "form-check-label", text: label }),
        ),
      );
    }
    return row;
  };
  // The templates only have these boxes for Chinese languages (script), Mandarin and Taigi (readings).
  $("script-settings")?.replaceChildren(
    radios(
      study,
      [
        ["traditional", "Traditional 繁體"],
        ["simplified", "Simplified 简体"],
        ["both", "Both"],
      ],
      data.scripts[STUDY],
      "/api/mining/script",
      "script",
    ),
  );
  const readingSystems = {
    zh: [
      ["pinyin", "Pinyin (hànyǔ)"],
      ["zhuyin", "Zhuyin (ㄏㄢˋ ㄩˇ)"],
    ],
    nan: [
      ["tailo", "Tâi-lô (Tâi-uân)"],
      ["poj", "Pe̍h-ōe-jī (Tâi-oân)"],
    ],
  };
  if (readingSystems[STUDY]) {
    $("reading-settings")?.replaceChildren(
      radios(study, readingSystems[STUDY], data.readings[STUDY], "/api/mining/reading", "system"),
    );
  }
  if (STUDY === "zh") {
    $("stroke-order-settings")?.replaceChildren(
      radios(
        study,
        [
          ["taiwan", "Taiwan 臺灣"],
          ["china", "China 中国"],
        ],
        data.stroke_orders[STUDY],
        "/api/mining/stroke-order",
        "standard",
      ),
    );
    const taiwan = $("taiwan-readings");
    if (taiwan) {
      taiwan.checked = data.taiwan_readings;
      taiwan.onchange = () =>
        api("/api/mining/taiwan-readings", { enabled: taiwan.checked }).catch((err) => {
          taiwan.checked = !taiwan.checked; // The setting did not change, so the box goes back.
          showError(err);
        });
    }
  }

  const counts = data.counts[STUDY];
  $("word-counts").replaceChildren(
    counts
      ? el(
          "div",
          { class: "d-inline-block border rounded bg-body-tertiary px-3 py-2 small" },
          el("strong", { class: "d-block", text: study.name }),
          `${counts.known || 0} known · ${counts.learning || 0} learning${counts.ignored ? ` · ${counts.ignored} ignored` : ""}`,
        )
      : el("p", { class: EMPTY, text: "No words yet: look words up in the reader, mark them or make cards." }),
  );
}

async function loadWords() {
  const params = new URLSearchParams();
  if ($("words-filter").value) params.set("status", $("words-filter").value);
  params.set("language", STUDY);
  params.set("order", $("words-order").value);
  const { words } = await api(`/api/words?${params}`);
  const table = $("words-table");
  table.replaceChildren(
    el(
      "thead",
      { class: "sticky-top" },
      el("tr", {}, ...["Word", "Reading", "Status", "From", "Added", ""].map((title) => el("th", { text: title }))),
    ),
    el(
      "tbody",
      {},
      ...words.map((word) =>
        el(
          "tr",
          {},
          el("td", { class: "fs-5", lang: word.language, text: word.expression }),
          el("td", { text: word.reading }),
          el(
            "td",
            {},
            el("span", {
              class: `badge rounded-pill ${STATUS_BADGES[word.status] || STATUS_BADGES.new}`,
              text: word.status,
            }),
          ),
          el("td", { text: { manual: "you", card: "card", anki: "Anki" }[word.source] || word.source }),
          el("td", {
            class: "text-body-secondary",
            title: new Date(word.added * 1000).toLocaleString(UI_LOCALE),
            text: new Date(word.added * 1000).toLocaleDateString(UI_LOCALE),
          }),
          el(
            "td",
            { class: "text-end" },
            el(
              "button",
              {
                class: "btn btn-sm btn-link link-secondary",
                type: "button",
                title: "Forget this word",
                "aria-label": `Forget ${word.expression}`,
                onclick: async () => {
                  try {
                    await api("/api/words/status", {
                      language: word.language,
                      expression: word.expression,
                      reading: word.reading,
                      status: "new",
                    });
                    loadWords();
                    loadLanguages();
                  } catch (err) {
                    showError(err);
                  }
                },
              },
              icon("x-lg"),
            ),
          ),
        ),
      ),
    ),
  );
  if (!words.length)
    table.append(
      el("tbody", {}, el("tr", {}, el("td", { colspan: "6", class: "text-body-secondary", text: "No words." }))),
    );
}

// This section handles Anki.

async function refreshAnki() {
  const { config, card_fields, audio_formats } = await api("/api/anki/config");
  settingsState.config = config;
  settingsState.cardFields = card_fields;
  settingsState.audioFormats = audio_formats;
  $("anki-url").value = config.url;
  $("known-interval").value = config.known_interval;
  renderCardAudio();
  $("anki-state").textContent = "Checking Anki…";
  $("anki-state").className = "small text-body-secondary m-0";
  settingsState.anki = await api("/api/anki/status");
  const state = $("anki-state");
  if (settingsState.anki.connected) {
    state.textContent = `Connected to Anki (AnkiConnect ${settingsState.anki.version}): ${settingsState.anki.decks.length} decks, ${settingsState.anki.models.length} note types.`;
    state.className = "small text-success m-0";
  } else {
    state.textContent = settingsState.anki.error;
    state.className = "small text-danger m-0";
  }
  renderNoteSetup();
  renderSyncSources();
}

function selectWith(values, value, placeholder) {
  const list = [...values];
  if (value && !list.includes(value)) list.unshift(value); // A saved value is kept even when Anki is closed.
  const select = el("select", { class: "form-select" });
  options(select, [["", placeholder], ...list.map((value) => [value, value])], value || "");
  return select;
}

async function renderNoteSetup() {
  const language = STUDY;
  const setup = (settingsState.config.notes || {})[language] || { deck: "", model: "", fields: {}, tags: "mining-cat" };
  const deck = selectWith(
    settingsState.anki.decks,
    setup.deck,
    settingsState.anki.connected ? "Choose a deck" : "Open Anki to list decks",
  );
  const model = selectWith(
    settingsState.anki.models,
    setup.model,
    settingsState.anki.connected ? "Choose a note type" : "Open Anki to list note types",
  );
  deck.id = "note-deck";
  model.id = "note-model";
  $("note-deck").replaceWith(deck);
  $("note-model").replaceWith(model);
  $("note-tags").value = setup.tags || "mining-cat";
  renderVoices(language);
  model.addEventListener("change", () => renderMapping(model.value, {}));
  $("deck-create").disabled = !settingsState.anki.connected;
  renderNoteTypeOffer();
  await renderMapping(setup.model, setup.fields);
}

// MiningCat's deck of the language studied ("Mandarin (traditional) - MiningCat"), created in Anki.
async function createDeck() {
  $("deck-create").disabled = true;
  try {
    const { deck } = await api("/api/anki/deck", { language: STUDY });
    if (!settingsState.anki.decks.includes(deck)) settingsState.anki.decks = [...settingsState.anki.decks, deck].sort();
    const select = $("note-deck");
    if (![...select.options].some((option) => option.value === deck)) select.add(new Option(deck, deck));
    select.value = deck;
    $("note-saved").textContent = $("note-model").value
      ? `${deck} is ready in Anki: Save to use it.`
      : `${deck} is ready in Anki: choose a note type, then Save.`;
  } catch (err) {
    showError(err);
  }
  $("deck-create").disabled = !settingsState.anki.connected;
}

// MiningCat's own note type: created in Anki, or updated once there.
const NOTE_TYPE = "MiningCat";

function renderNoteTypeOffer() {
  const installed = settingsState.anki.models.includes(NOTE_TYPE);
  $("note-type-install").disabled = !settingsState.anki.connected;
  $("note-type-install-label").textContent = installed
    ? `Update the ${NOTE_TYPE} note type`
    : `Create ${NOTE_TYPE}'s note type in Anki`;
  $("note-type-help").textContent = installed
    ? "Updating it brings its templates up to date (Mandarin readings: in the pinyin or zhuyin chosen under Words). Changes you made to its templates in Anki are replaced, your fields and notes are kept."
    : "No note type of your own? MiningCat's works for every language: the sentence on the front, the word, its definition and audio on the back, and the readings written in brackets (字[zi4], 日本[にほん]) shown above their words.";
}

async function installNoteType() {
  $("note-type-install").disabled = true;
  try {
    const { model, templates } = await api("/api/anki/note-type", { language: STUDY });
    if (!settingsState.anki.models.includes(model))
      settingsState.anki.models = [...settingsState.anki.models, model].sort();
    const select = $("note-model");
    if (![...select.options].some((option) => option.value === model)) select.add(new Option(model, model));
    select.value = model;
    await renderMapping(model, templates);
    $("note-saved").textContent = $("note-deck").value
      ? `${model} is ready in Anki: Save to use it.`
      : `${model} is ready in Anki: choose a deck, then Save.`;
  } catch (err) {
    showError(err);
  }
  renderNoteTypeOffer();
}

async function renderVoices(language) {
  const select = $("note-voice");
  select.replaceChildren();
  try {
    const { voices, chosen } = await api(`/api/tts/voices?language=${encodeURIComponent(language)}`);
    options(
      select,
      [
        ["", voices.length ? "None: generate by hand" : "No voice for this language"],
        ...voices.map((voice) => [voice.id, voice.label]),
      ],
      chosen,
    );
    select.disabled = !voices.length;
  } catch (err) {
    showError(err);
  }
}

// OmniVoice is the local voice of every language (see infrastructure/speech/omnivoice_tts.py), and its options are saved right away.
// They cover its quality, whether Edge's voices take over when they answer, and another voice for the studied language.
const STEP_LABELS = { 8: "Fast (8 steps)", 16: "Better (16 steps, 2× slower)", 32: "Best (32 steps, 4× slower)" };

async function renderLocalVoice() {
  try {
    const voice = await api(`/api/tts/local-voice?language=${encodeURIComponent(STUDY)}`);
    $("tts-use-edge").checked = voice.use_edge;
    const taigi = Boolean(voice.mms); // Edge has no Taigi voice, so Taigi uses MMS or OmniVoice.
    $("edge-option").hidden = taigi;
    $("tts-intro").textContent = taigi
      ? "Sentences are read by Meta's MMS or by OmniVoice, voices running on your computer (saved right away). MMS is generally faster."
      : "Sentences are read by OmniVoice, a voice running on your computer (every language), or by Edge's voices (saved right away).";
    renderTaigiVoice(taigi);
    options(
      $("tts-steps"),
      voice.steps.map((step) => [String(step), STEP_LABELS[step] || `${step} steps`]),
      String(voice.chosen_steps),
    );
    $("local-voice-options").hidden = !voice.installed;
    $("local-voice-install").hidden = voice.installed;
    $("mms-voice").hidden = !voice.mms || voice.mms.installed; // This is Taigi's own voice.
    if ((voice.mms && !voice.mms.installed) || (taigi && !voice.installed)) followInstall();
    const state = $("local-voice-state");
    if (taigi) {
      state.textContent = voice.installed
        ? "OmniVoice is installed. The first sentence takes longer: the voice loads (and is made up, the first time)."
        : `OmniVoice is optional for Taigi, MMS reads it. Large: about 4 GB with its model (or ${voice.install_command}).`;
      state.className = "small text-body-secondary m-0";
    } else if (voice.installed) {
      state.textContent = voice.use_edge
        ? "OmniVoice is installed: it reads the sentences when Edge doesn't answer, and its voices are in the list above."
        : "OmniVoice is installed. The first sentence takes longer: the voice loads (and is made up, the first time for a language).";
      state.className = "small text-body-secondary m-0";
    } else {
      state.textContent = voice.use_edge
        ? `Without OmniVoice, sentences can't be read when Edge doesn't answer. Large: about 4 GB with its model (or ${voice.install_command}).`
        : `Without OmniVoice or edge-tts, sentences can't be read. Large: about 4 GB with its model (or ${voice.install_command}).`;
      state.className = "small text-warning-emphasis m-0";
      followInstall(); // An install may have started before the page loaded.
    }
  } catch (err) {
    showError(err);
  }
}

// Taigi's voice: MMS or OmniVoice (when installed), the one reading its sentences.
async function renderTaigiVoice(taigi) {
  const box = $("taigi-voice-choice");
  box.hidden = true;
  if (!taigi) return;
  try {
    const { voices, chosen } = await api(`/api/tts/voices?language=${encodeURIComponent(STUDY)}`);
    options(
      $("taigi-voice"),
      voices.map((voice) => [voice.id, voice.label]),
      chosen,
    );
    box.hidden = voices.length < 2;
  } catch (err) {
    showError(err);
  }
}

async function saveTaigiVoice() {
  try {
    settingsState.config = (await api("/api/anki/config", { tts_voices: { [STUDY]: $("taigi-voice").value } })).config;
    renderVoices(STUDY);
  } catch (err) {
    showError(err);
  }
}

// The sentence audio's format, and the bitrates of that format (its default marked).
function renderCardAudio() {
  const fmt = settingsState.config.audio_format;
  const { bitrates, default: standard } = settingsState.audioFormats[fmt];
  $("audio-format").value = fmt;
  $("audio-voice-filter").checked = settingsState.config.audio_voice_filter;
  options(
    $("audio-bitrate"),
    bitrates.map((bitrate) => [
      String(bitrate),
      bitrate === standard ? `${bitrate} kb/s (default)` : `${bitrate} kb/s`,
    ]),
    String(settingsState.config.audio_bitrate),
  );
}

// A new format starts at its default bitrate.
async function saveCardAudio(event) {
  const values = { audio_format: $("audio-format").value, audio_voice_filter: $("audio-voice-filter").checked };
  if (event.target.id !== "audio-format") values.audio_bitrate = Number($("audio-bitrate").value);
  try {
    settingsState.config = (await api("/api/anki/config", values)).config;
  } catch (err) {
    showError(err);
  }
  renderCardAudio();
}

async function saveLocalVoice() {
  try {
    settingsState.config = (
      await api("/api/anki/config", {
        tts_use_edge: $("tts-use-edge").checked,
        tts_steps: Number($("tts-steps").value),
      })
    ).config;
    renderLocalVoice();
    renderVoices(STUDY); // Edge's voices are listed only with edge-tts.
  } catch (err) {
    showError(err);
  }
}

// ElevenLabs is the online voice of the user's own account (see application/elevenlabs.py).
// The key is never shown back, only its end, followed by the model, the voice of the studied language, and whether it is the main voice.
async function renderElevenLabs() {
  try {
    const el11 = await api(`/api/tts/elevenlabs?language=${encodeURIComponent(STUDY)}`);
    $("el-permissions").textContent = el11.permissions.join(", ");
    $("el-library").href = el11.voice_library;
    $("el-key").value = "";
    $("el-key").placeholder = el11.has_key
      ? `Saved (${el11.key_hint}): paste another one to replace it`
      : el11.key_error
        ? "The saved key can't be read anymore: paste it again"
        : "sk_…";
    $("el-key").title = el11.key_error;
    $("el-voice").value = el11.voice;
    $("el-main").checked = el11.main;
    $("el-options").hidden = !el11.has_key;
    if (el11.has_key) await renderElevenLabsAccount(el11);
  } catch (err) {
    showError(err);
  }
}

// The models and remaining credits are asked from ElevenLabs with the key.
// An error there is most often a permission the key lacks, so it is shown under the options.
async function renderElevenLabsAccount(el11) {
  const state = $("el-state");
  const voice = el11.voice ? `Voice: ${el11.voice_name || el11.voice}.` : "Add a voice ID to use ElevenLabs.";
  options($("el-model"), [["", "Latest"], ...(el11.model ? [[el11.model, el11.model]] : [])], el11.model);
  try {
    const { models, credits } = await api("/api/tts/elevenlabs/account");
    const label = (model) =>
      `${model.name}${model.languages.length && !model.languages.includes(STUDY) ? " - doesn't list this language" : ""}`;
    const latest = models.find((model) => model.languages.includes(STUDY)) || models[0];
    const listed = [
      ["", latest ? `Latest (now ${latest.name})` : "Latest"],
      ...models.map((model) => [model.id, label(model)]),
    ];
    if (el11.model && !models.some((model) => model.id === el11.model)) listed.splice(1, 0, [el11.model, el11.model]);
    options($("el-model"), listed, el11.model);
    const left =
      credits.limit != null
        ? `${(credits.limit - credits.used).toLocaleString(UI_LOCALE)} of ${credits.limit.toLocaleString(UI_LOCALE)} credits left`
        : "";
    const reset = credits.reset ? `, until ${new Date(credits.reset * 1000).toLocaleDateString(UI_LOCALE)}` : "";
    state.textContent = `${voice} ${left}${reset}.`;
    state.className = "small text-body-secondary m-0";
  } catch (err) {
    state.textContent = `${voice} ${err.message}`;
    state.className = "small text-warning-emphasis m-0";
  }
}

async function saveElevenLabs(values) {
  try {
    await api("/api/tts/elevenlabs", { language: STUDY, ...values });
    settingsState.config = (await api("/api/anki/config")).config; // The sentence voice follows the main option.
    await renderElevenLabs();
    renderVoices(STUDY);
  } catch (err) {
    showError(err);
  }
}

async function saveElevenLabsKey() {
  const key = $("el-key").value.trim();
  if (!key) return showError({ title: "ElevenLabs", message: "Paste your API key first." });
  await saveElevenLabs({ api_key: key });
}

// As the main voice, ElevenLabs reads every sentence without audio when a card is made, and it is the converter's first voice.
// Each reading uses credits, so the user is asked first.
async function toggleElevenLabsMain() {
  const box = $("el-main");
  if (box.checked) {
    const sure = await confirmBox(
      "Use ElevenLabs as the main voice?",
      "ElevenLabs then reads every sentence without audio of the cards you make (and every word without a recording), " +
        "and it's the first voice of the converter's Generate audio. Each character read uses your " +
        "ElevenLabs credits, and a book reads many characters. When your credits run out, the audio isn't generated " +
        "until you add some.",
      "Use ElevenLabs",
    );
    if (!sure) {
      box.checked = false;
      return;
    }
  }
  await saveElevenLabs({ main: box.checked });
}

// The install runs as a job of the converter: followed here until it ends, its log shown under the buttons.
async function installOmniVoice() {
  const sure = await confirmBox(
    "Install OmniVoice?",
    "OmniVoice reads the sentences on your computer, in every language. The install is large (about 4 GB with its " +
      "model, a few minutes) and goes into its own folder, .venv-omnivoice.",
    "Install",
  );
  if (!sure) return;
  try {
    await api("/api/install-engines", { engines: "omnivoice", page: "settings" });
    followInstall();
  } catch (err) {
    showError(err);
  }
}

async function installTaigiVoice() {
  const sure = await confirmBox(
    "Install Taigi's voice?",
    "Meta's MMS reads Taigi on your computer. It comes with Taigi's speech engines (Qwen3-ASR, Meta's MMS): a large " +
      "install, a few minutes.",
    "Install",
  );
  if (!sure) return;
  try {
    await api("/api/install-engines", { engines: "taigi", page: "settings" });
    followInstall();
  } catch (err) {
    showError(err);
  }
}

// This shows the log of an install started here from the converter's events, which start over with each job.
// An install offered by the Converter page keeps its log there, `id` names the element showing it, and the result is a function that closes it.
function showInstallLog(id = "install-log") {
  const log = $(id);
  log.textContent = "";
  let install = false; // This says the events belong to an install started here and not to another job.
  const source = new EventSource("/api/events?last=0");
  source.onmessage = (event) => {
    let ev;
    try {
      ev = JSON.parse(event.data);
    } catch {
      return;
    }
    if (ev.type === "start") {
      install = ev.kind === "install" && ev.page === "settings";
      log.textContent = "";
      log.hidden = !install;
    }
    if (ev.type !== "log" || !install) return;
    const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 24;
    log.textContent += ev.text;
    if (atBottom) log.scrollTop = log.scrollHeight;
  };
  return () => source.close();
}

let installPoll = null;
async function followInstall() {
  if (installPoll) return;
  const buttons = [$("tts-install"), $("mms-install")];
  const states = [$("tts-install-state"), $("mms-install-state")];
  let seen = false; // Once the install was seen running, its end is reported.
  let closeLog = null;
  const check = async () => {
    let job;
    try {
      ({ job } = await api("/api/state"));
    } catch {
      return;
    }
    const installing = job.running && job.kind === "install";
    seen ||= installing;
    if (installing && !closeLog) closeLog = showInstallLog();
    for (const button of buttons) button.disabled = installing;
    for (const state of states) state.textContent = installing ? job.status || "Installing…" : "";
    if (installing) return;
    clearInterval(installPoll);
    installPoll = null;
    // The last lines arrive with the job's end: the log stays open a moment, and stays shown.
    if (closeLog) setTimeout(closeLog, 3000);
    if (!seen) return;
    const voice = await api(`/api/tts/local-voice?language=${encodeURIComponent(STUDY)}`).catch(() => ({}));
    if (voice.installed || (voice.mms && voice.mms.installed)) {
      renderLocalVoice();
      renderVoices(STUDY);
    } else if (job.status !== "Done") {
      for (const state of states) state.textContent = "The install didn't finish: see its log below.";
    }
  };
  installPoll = setInterval(check, 2000);
  await check();
}

async function newLocalVoice() {
  const sure = await confirmBox(
    "Another voice",
    `OmniVoice will make up another ${langName(STUDY)} voice: the current one is forgotten.`,
    "Change the voice",
  );
  if (!sure) return;
  try {
    await api("/api/tts/new-voice", { language: STUDY });
    $("local-voice-state").textContent = "The next sentence will be read by a new voice.";
  } catch (err) {
    showError(err);
  }
}

// The translation model of the settings (NLLB-200 or Qwen3) and the language sentences are translated to.
async function renderTranslation() {
  try {
    const { languages, chosen } = await api("/api/translate/languages");
    // Translating to the language studied is pointless: it's only listed if it was chosen before.
    const targets = languages.filter((language) => language.id !== STUDY || language.id === chosen);
    options(
      $("translation-language"),
      [["", "None: no translation"], ...targets.map((target) => [target.id, target.name])],
      chosen,
    );
    settingsState.translationModel = null;
    renderModels(await api("/api/translate/models"));
  } catch (err) {
    showError(err);
  }
}

const megabytes = (bytes) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`);
const chosenModel = () =>
  settingsState.translationModels.find((translationModel) => translationModel.id === $("translation-model").value) ||
  settingsState.translationModels[0];

let modelPoll = null;
function renderModels({ model, models, job, cards_with_context }) {
  const wasRunning = settingsState.translationJob === "running";
  const running = job.state === "running";
  settingsState.translationJob = job.state;
  settingsState.translationModels = models;
  // The model chosen in the list stays, saved or not.
  settingsState.translationModel ??= model;
  if ($("translation-model").value) settingsState.translationModel = $("translation-model").value;
  options(
    $("translation-model"),
    models.map((model) => [
      model.id,
      `${model.label} (${megabytes(model.size)}${model.installed ? "" : ", not downloaded"})`,
    ]),
    settingsState.translationModel,
  );
  if (settingsState.cardsWithContext === undefined)
    $("cards-context").checked = settingsState.cardsWithContext = cards_with_context;
  renderCardsContext();

  $("model-list").replaceChildren(
    el(
      "table",
      { class: "table table-sm align-middle mb-0" },
      el(
        "tbody",
        {},
        ...models.map((model) =>
          el(
            "tr",
            {},
            el("td", { text: model.label }),
            el("td", {
              class: "text-body-secondary",
              text: model.installed ? megabytes(model.size) : "not downloaded",
            }),
            el(
              "td",
              { class: "text-end" },
              model.installed
                ? el(
                    "button",
                    {
                      type: "button",
                      class: "btn btn-sm btn-outline-danger",
                      title: "Remove",
                      "aria-label": `Remove ${model.label}`,
                      onclick: async () => {
                        try {
                          renderModels(await api(`/api/translate/models/${model.id}/delete`, {}));
                        } catch (err) {
                          showError(err);
                        }
                      },
                    },
                    icon("trash"),
                  )
                : el(
                    "button",
                    {
                      type: "button",
                      class: "btn btn-sm btn-outline-secondary",
                      disabled: running,
                      onclick: () => installModel(model),
                    },
                    icon("download"),
                    ` Download (${megabytes(model.size)})`,
                  ),
            ),
          ),
        ),
      ),
    ),
  );

  $("model-progress").hidden = !running && job.state !== "error";
  if (running) {
    const label = (models.find((model) => model.id === job.model) || { label: job.model }).label;
    $("model-progress-bar").style.width = `${job.total ? (100 * job.done) / job.total : 0}%`;
    $("model-progress-text").textContent = `${label}: ${
      job.step === "packages"
        ? "installing its packages (see the terminal)…"
        : job.total
          ? `${megabytes(job.done)} / ${megabytes(job.total)}`
          : "starting…"
    }`;
  } else if (job.state === "error") {
    $("model-progress-bar").style.width = "0%";
    $("model-progress-text").textContent = `Download failed: ${job.error}`;
  }
  clearTimeout(modelPoll);
  if (running)
    modelPoll = setTimeout(async () => {
      try {
        renderModels(await api("/api/translate/models"));
      } catch (err) {
        showError(err);
      }
    }, 700);
  else if (wasRunning && job.state === "done") dialog("Downloaded", "The translation model is downloaded.");
}

// Qwen3 translates the subtitles; the cards' sentences too only when asked (NLLB-200 does, faster).
function renderCardsContext() {
  $("cards-context-field").hidden = !chosenModel().context;
}

// A model is downloaded once, in the background (with the packages of its engine, when they're missing).
async function installModel(model) {
  const about = model.context
    ? "It translates subtitles with the lines before them as context, better but slower. It needs an NVIDIA GPU or an " +
      "Apple Silicon Mac, with 16 GB of memory."
    : "Its license (CC-BY-NC 4.0) only allows non-commercial use.";
  const install = await confirmBox(
    `Download ${model.label}?`,
    `${model.label} is downloaded once (${megabytes(model.size)}) and translates every language, on your computer. ${about}` +
      `\n\nYou can also run \`make install-translation TRANSLATION=${model.id}\`.`,
    "Download",
  );
  if (!install) return false;
  try {
    renderModels(await api(`/api/translate/models/${model.id}/install`, {}));
  } catch (err) {
    showError(err);
    return false;
  }
  return true;
}

async function saveTranslation() {
  const chosen = chosenModel();
  const target = $("translation-language").value;
  // A model not downloaded yet is offered first, and the choice is saved either way.
  if (target && !chosen.installed && settingsState.translationJob !== "running") await installModel(chosen);
  try {
    settingsState.config = (
      await api("/api/anki/config", {
        translation_model: chosen.id,
        translation_language: target,
        translation_cards_with_context: $("cards-context").checked,
      })
    ).config;
    settingsState.cardsWithContext = $("cards-context").checked;
    // The cards' sentences need an NLLB model.
    const nllb = settingsState.translationModels.filter((model) => !model.context);
    if (target && chosen.context && !$("cards-context").checked && !nllb.some((model) => model.installed)) {
      dialog(
        "Cards",
        `The cards' sentences are translated with ${nllb[0].label}, which isn't downloaded yet: download it under Models.`,
      );
    }
    $("translation-saved").textContent = "Saved.";
    setTimeout(() => {
      $("translation-saved").textContent = "";
    }, 3000);
  } catch (err) {
    showError(err);
  }
}

async function renderMapping(model, saved) {
  const box = $("field-mapping");
  if (!model) {
    box.replaceChildren();
    return;
  }
  let fields = Object.keys(saved || {});
  let guess = {};
  if (settingsState.anki.connected) {
    try {
      const data = await api(
        `/api/anki/fields?model=${encodeURIComponent(model)}&language=${encodeURIComponent(STUDY)}`,
      );
      fields = data.fields;
      guess = data.guess;
    } catch (err) {
      showError(err);
    }
  }
  const markers = [
    ["", "(leave empty)"],
    ...Object.entries(settingsState.cardFields).map(([key, value]) => [`{${key}}`, value]),
  ];
  const rows = fields.map((name) => {
    const value = saved && name in saved ? saved[name] : guess[name] || "";
    const select = el("select", {
      class: "form-select form-select-sm",
      "data-field": name,
      "aria-label": `Content of ${name}`,
    });
    const known = markers.some(([marker]) => marker === value);
    options(select, known ? markers : [...markers, [value, value]], value);
    return el("tr", {}, el("th", { class: "w-50", scope: "row", text: name }), el("td", {}, select));
  });
  box.replaceChildren(
    rows.length
      ? el("table", { class: "table table-sm table-borderless align-middle mb-0" }, el("tbody", {}, ...rows))
      : el("p", { class: EMPTY, text: "Open Anki to see the fields of this note type." }),
  );
}

async function saveNoteSetup() {
  const language = STUDY;
  const fields = {};
  for (const select of $("field-mapping").querySelectorAll("select[data-field]"))
    fields[select.dataset.field] = select.value;
  try {
    const { config } = await api("/api/anki/config", {
      url: $("anki-url").value,
      notes: {
        [language]: { deck: $("note-deck").value, model: $("note-model").value, fields, tags: $("note-tags").value },
      },
      ...($("note-voice").disabled ? {} : { tts_voices: { [language]: $("note-voice").value } }),
    });
    settingsState.config = config;
    $("note-saved").textContent = "Saved.";
    setTimeout(() => {
      $("note-saved").textContent = "";
    }, 3000);
  } catch (err) {
    showError(err);
  }
}

function renderSyncSources() {
  const box = $("sync-sources");
  const rows = [];
  for (const entry of (settingsState.config.sync || {})[STUDY] || []) rows.push(entry);
  box.replaceChildren(...rows.map(syncRow));
  if (!rows.length)
    box.append(
      el("p", {
        class: `${EMPTY} sync-empty`,
        text: "No deck yet: add the decks that hold the words you already study.",
      }),
    );
}

function syncRow(source = {}) {
  const deck = selectWith(settingsState.anki.decks, source.deck, "Deck");
  deck.dataset.role = "deck";
  const labelled = (text, control) => el("label", {}, el("span", { class: "form-label d-block", text }), control);
  const fieldSelects = (fields, field, reading) => {
    const pick = selectWith(fields, field, fields.length || !deck.value ? "Field" : "Open Anki to list fields");
    const pickReading = selectWith(fields, reading, "(none)");
    pick.dataset.role = "field";
    pickReading.dataset.role = "reading";
    return [pick, pickReading];
  };
  const [pick, pickReading] = fieldSelects([], source.field, source.reading_field);
  const fieldLabel = labelled("Word field", pick);
  const readingLabel = labelled("Reading field", pickReading);
  // The field lists follow the deck chosen, the values chosen being kept when the new deck has them too.
  const renderFields = async (field, reading, deckChanged = false) => {
    const fields = deck.value && settingsState.anki.connected ? await deckFields(deck.value) : [];
    const kept = (value) => (!deckChanged || fields.includes(value) ? value : "");
    const [pick, pickReading] = fieldSelects(fields, kept(field), kept(reading));
    fieldLabel.lastChild.replaceWith(pick);
    readingLabel.lastChild.replaceWith(pickReading);
  };
  deck.addEventListener("change", () => {
    const get = (role) => row.querySelector(`[data-role="${role}"]`).value;
    renderFields(get("field"), get("reading"), true);
  });
  const row = el(
    "div",
    { class: "sync-source d-flex flex-wrap align-items-end gap-2 mb-2" },
    labelled("Deck", deck),
    fieldLabel,
    readingLabel,
    el(
      "button",
      {
        class: "btn btn-outline-danger",
        type: "button",
        title: "Remove",
        "aria-label": "Remove",
        onclick: () => row.remove(),
      },
      icon("trash"),
    ),
  );
  renderFields(source.field, source.reading_field);
  return row;
}

const deckFieldsCache = {};

function deckFields(deck) {
  deckFieldsCache[deck] ??= api(`/api/anki/deck-fields?deck=${encodeURIComponent(deck)}`)
    .then((data) => data.fields)
    .catch((err) => {
      delete deckFieldsCache[deck];
      showError(err);
      return [];
    });
  return deckFieldsCache[deck];
}

async function saveSync() {
  // The other languages' decks are kept as they are.
  const sync = { [STUDY]: [] };
  for (const row of $("sync-sources").querySelectorAll(".sync-source")) {
    const get = (role) => row.querySelector(`[data-role="${role}"]`).value.trim();
    if (!get("deck") || !get("field")) continue;
    sync[STUDY].push({ deck: get("deck"), field: get("field"), reading_field: get("reading") });
  }
  const { config } = await api("/api/anki/config", {
    url: $("anki-url").value,
    known_interval: $("known-interval").value,
    sync,
  });
  settingsState.config = config;
  return config;
}

async function syncNow() {
  const report = $("sync-report");
  try {
    await saveSync();
    report.textContent = "Syncing…";
    const result = await api("/api/anki/sync", {});
    const parts = [`Cards sent: ${result.cards.sent}${result.cards.failed ? `, refused: ${result.cards.failed}` : ""}`];
    const languageResult = result.languages[STUDY];
    if (languageResult) {
      parts.push(
        `${langName(STUDY)}: ${languageResult.notes} notes read, ${languageResult.known} known, ${languageResult.learning} learning${languageResult.kept ? `, ${languageResult.kept} kept as you set them` : ""}`,
      );
    }
    report.textContent = parts.join(" · ");
    loadLanguages();
    updateBadge();
  } catch (err) {
    report.textContent = "";
    showError(err);
  }
}

// This section handles cards.

const CARD_STATUS = { pending: "waiting", failed: "refused", sent: "in Anki", exported: "exported" };
// These are the colours of the word and card statuses.
// biome-ignore format: a table, kept dense
const STATUS_BADGES = {
  new: "text-bg-secondary", ignored: "text-bg-secondary", learning: "text-bg-warning", pending: "text-bg-warning",
  known: "text-bg-success", sent: "text-bg-success", failed: "text-bg-danger", exported: "text-bg-info",
};

async function loadCards() {
  const status = $("cards-filter").value;
  const params = new URLSearchParams({ language: STUDY });
  if (status) params.set("status", status);
  const { cards } = await api(`/api/cards?${params}`);
  const table = $("cards-table");
  table.replaceChildren(
    el(
      "thead",
      { class: "sticky-top" },
      el("tr", {}, ...["Word", "Sentence", "Status", ""].map((title) => el("th", { text: title }))),
    ),
    el(
      "tbody",
      {},
      ...cards.map((cardItem) => {
        const sentence = el("td");
        sentence.textContent = cardItem.fields.sentence.replace(/<[^>]+>/g, "");
        return el(
          "tr",
          {},
          el("td", { class: "fs-5", lang: cardItem.language, text: cardItem.expression }),
          sentence,
          el(
            "td",
            {},
            el("span", {
              class: `badge rounded-pill ${STATUS_BADGES[cardItem.status] || STATUS_BADGES.new}`,
              text: CARD_STATUS[cardItem.status] || cardItem.status,
            }),
            cardItem.error && cardItem.status !== "sent"
              ? el("div", { class: "small text-danger", text: cardItem.error })
              : null,
          ),
          el(
            "td",
            { class: "text-end text-nowrap" },
            cardItem.status !== "sent"
              ? el("button", {
                  class: "btn btn-sm btn-outline-secondary me-1",
                  type: "button",
                  text: "Send",
                  onclick: async () => {
                    try {
                      const { card } = await api(`/api/cards/${cardItem.id}/send`, {});
                      if (card.status !== "sent") showError({ title: "Not sent", message: card.error });
                      loadCards();
                      updateBadge();
                    } catch (err) {
                      showError(err);
                    }
                  },
                })
              : null,
            el(
              "button",
              {
                class: "btn btn-sm btn-outline-danger",
                type: "button",
                title: "Delete",
                "aria-label": `Delete the card for ${cardItem.expression}`,
                onclick: async () => {
                  if (
                    !(await confirmBox(
                      "Delete card",
                      `Delete the card for “${cardItem.expression}” from MiningCat? (A card already in Anki stays there.)`,
                      "Delete",
                    ))
                  )
                    return;
                  try {
                    await api(`/api/cards/${cardItem.id}/delete`, {});
                    loadCards();
                    updateBadge();
                  } catch (err) {
                    showError(err);
                  }
                },
              },
              icon("trash"),
            ),
          ),
        );
      }),
    ),
  );
  if (!cards.length)
    table.append(
      el("tbody", {}, el("tr", {}, el("td", { colspan: "4", class: "text-body-secondary", text: "No cards here." }))),
    );
}

async function updateBadge() {
  try {
    const [{ cards: pending }, { cards: failed }] = await Promise.all([
      api(`/api/cards?status=pending&language=${STUDY}`),
      api(`/api/cards?status=failed&language=${STUDY}`),
    ]);
    const count = pending.length + failed.length;
    $("pending-badge").hidden = count === 0;
    $("pending-badge").textContent = String(count);
  } catch {
    // The badge keeps its last count when the server does not answer.
  }
}

async function exportCards() {
  try {
    const body = JSON.stringify({ language: STUDY });
    const res = await fetch("/api/cards/export", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
      body,
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw Object.assign(new Error(data.error || "Export failed"), { title: data.title || "Export" });
    }
    const blob = await res.blob();
    const name = (res.headers.get("Content-Disposition") || "").match(/filename="?([^";]+)"?/);
    const link = el("a", { href: URL.createObjectURL(blob), download: name ? name[1] : "miningcat.apkg" });
    document.body.append(link);
    link.click();
    link.remove();
    loadCards();
    updateBadge();
  } catch (err) {
    showError(err);
  }
}

// This section handles e-reader (KOReader plugin).

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    MiningCatUI.toast("Copied", "success");
  } catch (err) {
    showError(err);
  }
}

const copyButton = (text) =>
  el(
    "button",
    { type: "button", class: "btn btn-sm btn-outline-secondary", onclick: () => copyText(text) },
    icon("copy"),
    " Copy",
  );

function renderEreader(ereader) {
  $("ereader-enabled").checked = ereader.enabled;
  $("ereader-port").value = ereader.port;
  $("ereader-firewall").hidden = !ereader.listening;
  const state = $("ereader-state");
  state.className = `small m-0 ${ereader.error ? "text-danger" : ereader.listening ? "text-success" : "text-body-secondary"}`;
  state.textContent = ereader.error
    ? ereader.error
    : ereader.listening
      ? `On: the e-reader can send words to port ${ereader.port}.`
      : "Off: the e-reader can't reach MiningCat.";
  $("ereader-addresses").replaceChildren(
    ...(ereader.addresses.length
      ? ereader.addresses.map((address) =>
          el(
            "div",
            { class: "d-flex flex-wrap align-items-center gap-2" },
            el("code", { class: "fs-5 user-select-all", text: address }),
            copyButton(address),
          ),
        )
      : [el("p", { class: EMPTY, text: "This computer isn't on a local network." })]),
  );
  $("ereader-token").textContent = ereader.token;
  $("ereader-token-copy").onclick = () => copyText(ereader.token);
}

async function loadEreader() {
  try {
    renderEreader(await api("/api/ereader/config"));
  } catch (err) {
    showError(err);
  }
}

async function saveEreader(values) {
  try {
    renderEreader(await api("/api/ereader/config", values));
  } catch (err) {
    showError(err);
    loadEreader();
  }
}

async function renewEreaderToken() {
  if (
    !(await confirmBox(
      "New token",
      "The e-reader can't send words with the old token anymore: you'll enter the new one in KOReader.",
      "New token",
    ))
  )
    return;
  try {
    renderEreader(await api("/api/ereader/token", {}));
  } catch (err) {
    showError(err);
  }
}

// This section handles user preferences: the achievements, Discord and the updates (the colours: theme.js).
// The buttons of a preference (data-mc-<key>-choice), the chosen one pressed.
function markChoice(key, choice) {
  for (const button of document.querySelectorAll(`[data-mc-${key}-choice]`)) {
    const on = button.getAttribute(`data-mc-${key}-choice`) === choice;
    button.classList.toggle("active", on);
    button.setAttribute("aria-pressed", String(on));
  }
}

async function loadChoices() {
  const preferences = await api("/api/preferences");
  for (const key of ["achievements", "discord", "updates"]) {
    markChoice(key, preferences[key]);
    for (const button of document.querySelectorAll(`[data-mc-${key}-choice]`)) {
      button.addEventListener("click", async () => {
        const value = button.getAttribute(`data-mc-${key}-choice`);
        try {
          const chosen = (await api("/api/preferences", { [key]: value }))[key];
          markChoice(key, chosen);
          if (key === "achievements") {
            document.documentElement.dataset.mcAchievements = chosen;
            MiningCatUI.checkAchievements();
          }
        } catch (err) {
          showError(err);
        }
      });
    }
  }
}

// This section handles user preferences: the vocabulary goals (the home page).
const goalDate = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(UI_LOCALE, { dateStyle: "long" });

function goalOutcome(goal) {
  if (goal.status === "reached") {
    const early = Math.round((Date.parse(goal.by) - Date.parse(goal.reached_on)) / 86_400_000);
    return [
      "trophy",
      "text-success",
      `Reached on ${goalDate(goal.reached_on)}${early > 0 ? `, ${early} day${early > 1 ? "s" : ""} early` : ""}`,
    ];
  }
  if (goal.status === "missed")
    return [
      "x-circle",
      "text-body-secondary",
      `Missed: ${goal.missed_known.toLocaleString(UI_LOCALE)} words known that day`,
    ];
  return ["flag", "text-primary-emphasis", "In progress"];
}

function renderGoals(goals) {
  const list = $("goal-list");
  if (!goals.length) {
    list.replaceChildren(
      el("li", { class: "list-group-item small text-body-secondary", text: `No goal for ${langName(STUDY)} yet.` }),
    );
    return;
  }
  // Goals in progress come first, then the past ones, latest first.
  const ordered = [
    ...goals.filter((goal) => goal.status === "active"),
    ...goals.filter((goal) => goal.status !== "active").reverse(),
  ];
  list.replaceChildren(
    ...ordered.map((goal) => {
      const [icon, color, outcome] = goalOutcome(goal);
      const remove = el(
        "button",
        {
          type: "button",
          class: "btn btn-sm btn-outline-secondary",
          title: "Delete the goal",
          "aria-label": "Delete the goal",
        },
        el("i", { class: "bi bi-trash", "aria-hidden": "true" }),
      );
      remove.addEventListener("click", async () => {
        if (
          !(await confirmBox(
            "Delete the goal",
            `Delete the goal of ${goal.words.toLocaleString(UI_LOCALE)} words by ${goalDate(goal.by)}?`,
            "Delete",
          ))
        )
          return;
        try {
          renderGoals((await api(`/api/goals/${goal.id}/delete`, { language: STUDY })).goals);
        } catch (err) {
          showError(err);
        }
      });
      const iconNode = el("i", { class: `bi bi-${icon} ${color} fs-5`, "aria-hidden": "true" });
      const text = el(
        "div",
        { class: "flex-grow-1" },
        el("strong", {
          class: "d-block",
          text: `${goal.words.toLocaleString(UI_LOCALE)} words by ${goalDate(goal.by)}`,
        }),
        el("span", { class: "small text-body-secondary", text: outcome }),
      );
      return el("li", { class: "list-group-item d-flex align-items-center gap-3" }, iconNode, text, remove);
    }),
  );
}

async function loadGoals() {
  // Tomorrow is in local time, since the server compares with the local day.
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  $("goal-by").min = [tomorrow.getFullYear(), tomorrow.getMonth() + 1, tomorrow.getDate()]
    .map((value) => String(value).padStart(2, "0"))
    .join("-");
  $("goal-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      renderGoals(
        (await api("/api/goals", { language: STUDY, words: $("goal-words").value, by: $("goal-by").value })).goals,
      );
      $("goal-form").reset();
    } catch (err) {
      showError(err);
    }
  });
  renderGoals((await api(`/api/goals?language=${encodeURIComponent(STUDY)}`)).goals);
}

// This section handles init.

// This section handles components.

// What's installed (infrastructure/system/components.py) and the OCR engines (infrastructure/ocr/engine.py).
const ONLINE_COMPANIES = { glens: "Google", bing: "Microsoft", gvision: "Google Cloud (your account)" };

async function loadComponents() {
  const data = await api("/api/components");
  settingsState.components = data;
  const { pytorch } = data;
  $("pytorch-state").textContent = pytorch.installed
    ? `PyTorch is installed (${pytorch.installed === "cuda" ? "NVIDIA GPU" : pytorch.installed === "cpu" ? "CPU" : "this Mac's"} build).`
    : "PyTorch comes with the first component needing it" +
      (pytorch.nvidia
        ? ": with an NVIDIA GPU, its CUDA build is much faster (about 3 GB), the CPU one is lighter (about 300 MB)."
        : ".");
  for (const group of ["speech", "ocr", "capture"]) {
    $(`components-${group}`).replaceChildren(
      ...data.components.filter((component) => component.group === group).map(componentRow),
    );
  }
  renderOcrEngines(data.ocr);
}

function componentRow(component) {
  const running = settingsState.componentsBusy;
  const size = `${component.size_mb >= 1000 ? `${(component.size_mb / 1000).toFixed(1)} GB` : `${component.size_mb} MB`}${component.pytorch ? " + PyTorch" : ""}`;
  return el(
    "div",
    { class: "d-flex flex-wrap align-items-center gap-2 border-bottom pb-2" },
    el(
      "div",
      { class: "me-auto" },
      el(
        "div",
        { class: "fw-medium" },
        component.label,
        component.online ? el("span", { class: "badge text-bg-warning ms-2", text: "online" }) : null,
      ),
      el("div", { class: "small text-body-secondary", text: component.description }),
    ),
    component.installed
      ? el("span", { class: "badge text-bg-success" }, icon("check2"), " Installed")
      : el("span", { class: "small text-body-secondary", text: size }),
    component.installed
      ? ["qwen", "taigi", "omnivoice"].includes(component.id)
        ? null
        : el(
            "button",
            {
              type: "button",
              class: "btn btn-sm btn-outline-danger",
              disabled: running,
              title: "Uninstall",
              onclick: () => uninstallComponent(component),
            },
            icon("trash"),
          )
      : el(
          "button",
          {
            type: "button",
            class: "btn btn-sm btn-outline-primary",
            disabled: running,
            onclick: () => installComponent(component),
          },
          icon("download"),
          " Install",
        ),
  );
}

// This asks for PyTorch's build when the component brings it, CUDA or CPU, with an NVIDIA GPU.
// It resolves to the build, "" for the default one, or null when the user cancels.
async function choosePytorch(component) {
  const { pytorch } = settingsState.components;
  if (!component.pytorch || pytorch.installed || pytorch.builds.length < 2) {
    const sure = await confirmBox(
      `Install ${component.label}?`,
      `${component.description}\n\nIt downloads about ${component.size_mb} MB` +
        (component.pytorch && !pytorch.installed
          ? `, and PyTorch (about ${pytorch.sizes_mb[pytorch.builds[0]]} MB)`
          : "") +
        ", then installs it on this computer (a few minutes).",
      "Install",
    );
    return sure ? "" : null;
  }
  const value = await MiningCatUI.dialog(
    `Install ${component.label}?`,
    `${component.description}\n\nIt needs PyTorch. This computer has an NVIDIA GPU: PyTorch's CUDA build uses it (much faster, ` +
      `about ${pytorch.sizes_mb.cuda} MB to download); the CPU build is lighter (about ${pytorch.sizes_mb.cpu} MB).`,
    [
      { label: "Cancel", value: "" },
      { label: "CPU", value: "cpu" },
      { label: "NVIDIA GPU (CUDA)", value: "cuda", primary: true },
    ],
  );
  return value || null;
}

async function installComponent(component) {
  const pytorch = await choosePytorch(component);
  if (pytorch === null) return;
  try {
    await api(`/api/components/${component.id}/install`, pytorch ? { pytorch } : {});
    followComponents();
  } catch (err) {
    showError(err);
  }
}

async function uninstallComponent(component) {
  const sure = await confirmBox(
    `Uninstall ${component.label}?`,
    "Its packages are removed (PyTorch stays: other components use it).",
    "Uninstall",
  );
  if (!sure) return;
  try {
    await api(`/api/components/${component.id}/uninstall`, {});
    followComponents();
  } catch (err) {
    showError(err);
  }
}

// The install runs as a job: followed until it ends, its log under the components, then the list again.
let componentsPoll = null;
async function followComponents() {
  if (componentsPoll) return;
  let closeLog = null;
  const check = async () => {
    let job;
    try {
      ({ job } = await api("/api/state"));
    } catch {
      return;
    }
    const busy = job.running && job.kind === "install";
    if (busy && !closeLog) closeLog = showInstallLog("components-log");
    if (busy !== Boolean(settingsState.componentsBusy)) {
      settingsState.componentsBusy = busy;
      await loadComponents().catch(showError);
    }
    if (busy) return;
    clearInterval(componentsPoll);
    componentsPoll = null;
    if (closeLog) setTimeout(closeLog, 3000);
    await loadComponents().catch(showError);
  };
  componentsPoll = setInterval(check, 2000);
  await check();
}

function renderOcrEngines(ocr) {
  const select = $("ocr-engine");
  const auto = ocr.engines.find((engine) => engine.auto && engine.installed);
  select.replaceChildren(
    new Option(`Automatic${auto ? ` (${auto.label})` : " (none installed)"}`, "auto"),
    ...ocr.engines.map((engine) => {
      const option = new Option(
        `${engine.label}${engine.online ? " · online" : ""}${engine.installed ? "" : " (not installed)"}`,
        engine.name,
      );
      option.disabled = !engine.installed;
      return option;
    }),
  );
  select.value = ocr.preferred;
  const online = ONLINE_COMPANIES[ocr.preferred];
  $("ocr-online-warning").hidden = !online;
  $("ocr-online-company").textContent = online || "";
  const gvisionPackages = settingsState.components.components.find((component) => component.id === "gvision");
  $("gvision-key").hidden = !(gvisionPackages && gvisionPackages.installed);
  $("gvision-remove").hidden = !ocr.google_vision_key;
  $("gvision-state").textContent = ocr.google_vision_key ? "A key is saved." : "No key yet.";
}

async function saveOcrEngine() {
  const engine = $("ocr-engine").value;
  if (ONLINE_COMPANIES[engine]) {
    const sure = await confirmBox(
      "Use an online engine?",
      `The images MiningCat reads (comic pages, video frames, game captures) will be sent to ${ONLINE_COMPANIES[engine]}.`,
      "Use it",
    );
    if (!sure) {
      $("ocr-engine").value = settingsState.components.ocr.preferred;
      return;
    }
  }
  try {
    await api("/api/preferences", { ocr_engine: engine });
    await loadComponents();
  } catch (err) {
    showError(err);
  }
}

async function uploadGoogleVisionKey(file) {
  if (!file) return;
  const form = new FormData();
  form.append("key", file);
  const res = await fetch("/api/ocr/google-vision-key", {
    method: "POST",
    headers: { "X-MiningCat": "1" },
    body: form,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok)
    return showError({ title: data.title || "Error", message: data.error || `Request failed (${res.status})` });
  await loadComponents().catch(showError);
}

async function removeGoogleVisionKey() {
  const sure = await confirmBox(
    "Remove the key?",
    "Google Cloud Vision won't be usable until you give a key again.",
    "Remove",
  );
  if (!sure) return;
  const res = await fetch("/api/ocr/google-vision-key", { method: "DELETE", headers: { "X-MiningCat": "1" } });
  if (!res.ok) return showError({ title: "Error", message: `Request failed (${res.status})` });
  await loadComponents().catch(showError);
}

async function init() {
  try {
    loadChoices().catch(showError);
    await loadLanguages();
    if (STUDY) loadGoals().catch(showError);
    await loadDictionaries();
    refreshRecommended().catch(showError);
    $("dict-pick").addEventListener("click", () => $("dict-file").click());
    $("dict-file").addEventListener("change", (event) => {
      const file = event.target.files[0];
      event.target.value = "";
      importDictionary(file);
    });
    await loadFrequency();
    $("freq-pick").addEventListener("click", () => $("freq-file").click());
    $("freq-file").addEventListener("change", (event) => {
      const file = event.target.files[0];
      event.target.value = "";
      importDictionary(file, "freq");
    });
    $("words-filter").addEventListener("change", loadWords);
    $("words-order").addEventListener("change", loadWords);
    $("anki-test").addEventListener("click", async () => {
      try {
        await api("/api/anki/config", { url: $("anki-url").value });
      } catch (err) {
        return showError(err);
      }
      refreshAnki();
    });
    $("note-save").addEventListener("click", saveNoteSetup);
    $("tts-use-edge").addEventListener("change", saveLocalVoice);
    $("tts-steps").addEventListener("change", saveLocalVoice);
    $("audio-format").addEventListener("change", saveCardAudio);
    $("audio-bitrate").addEventListener("change", saveCardAudio);
    $("audio-voice-filter").addEventListener("change", saveCardAudio);
    $("taigi-voice").addEventListener("change", saveTaigiVoice);
    $("tts-new-voice").addEventListener("click", newLocalVoice);
    $("tts-install").addEventListener("click", installOmniVoice);
    $("el-key-save").addEventListener("click", saveElevenLabsKey);
    $("el-save").addEventListener("click", () =>
      saveElevenLabs({ model: $("el-model").value, voice: $("el-voice").value.trim() }),
    );
    $("el-main").addEventListener("change", toggleElevenLabsMain);
    $("mms-install").addEventListener("click", installTaigiVoice);
    $("note-type-install").addEventListener("click", installNoteType);
    $("deck-create").addEventListener("click", createDeck);
    $("translation-save").addEventListener("click", saveTranslation);
    $("translation-model").addEventListener("change", renderCardsContext);
    $("sync-add").addEventListener("click", () => {
      $("sync-sources").querySelector(".sync-empty")?.remove();
      $("sync-sources").append(syncRow());
    });
    $("sync-save").addEventListener("click", async () => {
      try {
        await saveSync();
        $("sync-report").textContent = "Saved.";
      } catch (err) {
        showError(err);
      }
    });
    $("sync-now").addEventListener("click", syncNow);
    $("cards-filter").addEventListener("change", loadCards);
    $("cards-send").addEventListener("click", async () => {
      try {
        const result = await api("/api/cards/send-pending", { language: STUDY });
        dialog("Cards", `${result.sent} sent to Anki, ${result.failed} refused, ${result.pending} still waiting.`);
        loadCards();
        updateBadge();
      } catch (err) {
        showError(err);
      }
    });
    $("cards-export").addEventListener("click", exportCards);
    $("ereader-enabled").addEventListener("change", () => saveEreader({ enabled: $("ereader-enabled").checked }));
    $("ereader-port-save").addEventListener("click", () => saveEreader({ port: $("ereader-port").value }));
    $("ereader-token-new").addEventListener("click", renewEreaderToken);
    $("ocr-engine").addEventListener("change", saveOcrEngine);
    $("gvision-pick").addEventListener("click", () => $("gvision-file").click());
    $("gvision-file").addEventListener("change", (event) => {
      const file = event.target.files[0];
      event.target.value = "";
      uploadGoogleVisionKey(file);
    });
    $("gvision-remove").addEventListener("click", removeGoogleVisionKey);
    loadComponents().then(followComponents).catch(showError); // An install may have started before the page loaded.
    window.addEventListener("hashchange", showTab);
    showTab();
    updateBadge();
  } catch (err) {
    showError(err);
  }
}

document.addEventListener("DOMContentLoaded", init);
