// Settings › Anki holds the connection, the note type of the cards and its fields, their audio, and the decks whose words are followed.
"use strict";

(() => {
  const { $, study, api, el, icon, options, showError } = MiningCatPage;
  const { EMPTY } = MiningCatSettings;

  const ankiState = {
    anki: { decks: [], models: [], connected: false }, // This is what Anki answers.
    config: null,
    cardFields: {},
    audioFormats: {},
  };

  async function refreshAnki() {
    const { config, card_fields, audio_formats } = await api("/api/anki/config");
    ankiState.config = config;
    ankiState.cardFields = card_fields;
    ankiState.audioFormats = audio_formats;
    $("anki-url").value = config.url;
    $("known-interval").value = config.known_interval;
    renderCardAudio();
    $("anki-state").textContent = "Checking Anki…";
    $("anki-state").className = "small text-body-secondary m-0";
    ankiState.anki = await api("/api/anki/status");
    const state = $("anki-state");
    if (ankiState.anki.connected) {
      state.textContent = `Connected to Anki (AnkiConnect ${ankiState.anki.version}): ${ankiState.anki.decks.length} decks, ${ankiState.anki.models.length} note types.`;
      state.className = "small text-success m-0";
    } else {
      state.textContent = ankiState.anki.error;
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
    const language = study.id;
    const setup = (ankiState.config.notes || {})[language] || { deck: "", model: "", fields: {}, tags: "mining-cat" };
    const deck = selectWith(
      ankiState.anki.decks,
      setup.deck,
      ankiState.anki.connected ? "Choose a deck" : "Open Anki to list decks",
    );
    const model = selectWith(
      ankiState.anki.models,
      setup.model,
      ankiState.anki.connected ? "Choose a note type" : "Open Anki to list note types",
    );
    deck.id = "note-deck";
    model.id = "note-model";
    $("note-deck").replaceWith(deck);
    $("note-model").replaceWith(model);
    $("note-tags").value = setup.tags || "mining-cat";
    renderVoices(language);
    model.addEventListener("change", () => renderMapping(model.value, {}));
    $("deck-create").disabled = !ankiState.anki.connected;
    renderNoteTypeOffer();
    await renderMapping(setup.model, setup.fields);
  }

  // MiningCat creates its own deck of the language studied in Anki ("Mandarin (traditional) - MiningCat").
  async function createDeck() {
    $("deck-create").disabled = true;
    try {
      const { deck } = await api("/api/anki/deck", { language: study.id });
      if (!ankiState.anki.decks.includes(deck)) ankiState.anki.decks = [...ankiState.anki.decks, deck].sort();
      const select = $("note-deck");
      if (![...select.options].some((option) => option.value === deck)) select.add(new Option(deck, deck));
      select.value = deck;
      $("note-saved").textContent = $("note-model").value
        ? `${deck} is ready in Anki: Save to use it.`
        : `${deck} is ready in Anki: choose a note type, then Save.`;
    } catch (err) {
      showError(err);
    }
    $("deck-create").disabled = !ankiState.anki.connected;
  }

  // MiningCat's own note type is created in Anki, or updated once there.
  const NOTE_TYPE = "MiningCat";

  function renderNoteTypeOffer() {
    const installed = ankiState.anki.models.includes(NOTE_TYPE);
    $("note-type-install").disabled = !ankiState.anki.connected;
    $("note-type-install-label").textContent = installed
      ? `Update the ${NOTE_TYPE} note type`
      : `Create ${NOTE_TYPE}'s note type in Anki`;
    $("note-type-help").textContent = installed
      ? "Updating it brings its templates up to date (Mandarin readings: in the pinyin or zhuyin of Settings › Characters). Changes you made to its templates in Anki are replaced, your fields and notes are kept."
      : "No note type of your own? MiningCat's works for every language: the sentence on the front, the word, its definition and audio on the back, and the readings written in brackets (字[zi4], 日本[にほん]) shown above their words.";
  }

  async function installNoteType() {
    $("note-type-install").disabled = true;
    try {
      const { model, templates } = await api("/api/anki/note-type", { language: study.id });
      if (!ankiState.anki.models.includes(model)) ankiState.anki.models = [...ankiState.anki.models, model].sort();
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

  // These are the sentence audio's format, and the bitrates of that format (its default marked).
  function renderCardAudio() {
    const fmt = ankiState.config.audio_format;
    const { bitrates, default: standard } = ankiState.audioFormats[fmt];
    $("audio-format").value = fmt;
    $("audio-voice-filter").checked = ankiState.config.audio_voice_filter;
    options(
      $("audio-bitrate"),
      bitrates.map((bitrate) => [
        String(bitrate),
        bitrate === standard ? `${bitrate} kb/s (default)` : `${bitrate} kb/s`,
      ]),
      String(ankiState.config.audio_bitrate),
    );
  }

  // A new format starts at its default bitrate.
  async function saveCardAudio(event) {
    const values = { audio_format: $("audio-format").value, audio_voice_filter: $("audio-voice-filter").checked };
    if (event.target.id !== "audio-format") values.audio_bitrate = Number($("audio-bitrate").value);
    try {
      ankiState.config = (await api("/api/anki/config", values)).config;
    } catch (err) {
      showError(err);
    }
    renderCardAudio();
  }

  async function renderMapping(model, saved) {
    const box = $("field-mapping");
    if (!model) {
      box.replaceChildren();
      return;
    }
    let fields = Object.keys(saved || {});
    let guess = {};
    if (ankiState.anki.connected) {
      try {
        const data = await api(
          `/api/anki/fields?model=${encodeURIComponent(model)}&language=${encodeURIComponent(study.id)}`,
        );
        fields = data.fields;
        guess = data.guess;
      } catch (err) {
        showError(err);
      }
    }
    const markers = [
      ["", "(leave empty)"],
      ...Object.entries(ankiState.cardFields).map(([key, value]) => [`{${key}}`, value]),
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
    const language = study.id;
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
      ankiState.config = config;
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
    for (const entry of (ankiState.config.sync || {})[study.id] || []) rows.push(entry);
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
    const deck = selectWith(ankiState.anki.decks, source.deck, "Deck");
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
      const fields = deck.value && ankiState.anki.connected ? await deckFields(deck.value) : [];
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
    const sync = { [study.id]: [] };
    for (const row of $("sync-sources").querySelectorAll(".sync-source")) {
      const get = (role) => row.querySelector(`[data-role="${role}"]`).value.trim();
      if (!get("deck") || !get("field")) continue;
      sync[study.id].push({ deck: get("deck"), field: get("field"), reading_field: get("reading") });
    }
    const { config } = await api("/api/anki/config", {
      url: $("anki-url").value,
      known_interval: $("known-interval").value,
      sync,
    });
    ankiState.config = config;
    return config;
  }

  async function syncNow() {
    const report = $("sync-report");
    try {
      await saveSync();
      report.textContent = "Syncing…";
      const result = await api("/api/anki/sync", {});
      const parts = [
        `Cards sent: ${result.cards.sent}${result.cards.failed ? `, refused: ${result.cards.failed}` : ""}`,
      ];
      const languageResult = result.languages[study.id];
      if (languageResult) {
        parts.push(
          `${study.name}: ${languageResult.notes} notes read, ${languageResult.known} known, ${languageResult.learning} learning${languageResult.kept ? `, ${languageResult.kept} kept as you set them` : ""}`,
        );
      }
      report.textContent = parts.join(" · ");
      MiningCatSidebar.refreshCounts();
    } catch (err) {
      report.textContent = "";
      showError(err);
    }
  }

  function init() {
    $("anki-test").addEventListener("click", async () => {
      try {
        await api("/api/anki/config", { url: $("anki-url").value });
        await refreshAnki();
      } catch (err) {
        showError(err);
      }
    });
    $("note-save").addEventListener("click", saveNoteSetup);
    $("note-type-install").addEventListener("click", installNoteType);
    $("deck-create").addEventListener("click", createDeck);
    for (const id of ["audio-format", "audio-bitrate", "audio-voice-filter"])
      $(id).addEventListener("change", saveCardAudio);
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
  }

  MiningCatSettings.tab("anki", { init, show: refreshAnki });
})();
