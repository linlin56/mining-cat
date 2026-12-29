// Settings › Anki holds the connection, the note type of the cards and its fields, their audio, and the decks whose words are followed.
"use strict";

(() => {
  const { translate, $, study, api, el, options, showError, chosen } = MiningCatPage;
  const { EMPTY, done, plain } = MiningCatSettings;

  // Anki answers its user between two batches of writing cards.
  const WRITING_PAUSE_MS = 300;

  const ankiState = {
    anki: { decks: [], models: [], connected: false }, // This is what Anki answers.
    config: null,
    cardFields: {},
    audioFormats: {},
    writing: null, // This is the plan of the writing cards, once Anki gave it.
    writingRun: null, // This is {stopped} while the writing cards are being made.
  };

  async function refreshAnki() {
    const { config, card_fields, audio_formats } = await api("/api/anki/config");
    ankiState.config = config;
    ankiState.cardFields = card_fields;
    ankiState.audioFormats = audio_formats;
    $("anki-url").value = config.url;
    $("known-interval").value = config.known_interval;
    renderCardAudio();
    loadWaitingCards().catch(showError);
    $("anki-badge").replaceChildren(
      el("span", { class: "small text-body-secondary", text: translate("settings_anki.checking") }),
    );
    ankiState.anki = await api("/api/anki/status");
    const { connected, version, decks, models, error } = ankiState.anki;
    $("anki-state").textContent = connected ? "" : error;
    $("anki-badge").replaceChildren(...(connected ? [done(translate("settings_anki.connected"))] : []));
    $("anki-badge").title = connected
      ? translate("settings_anki.connection_badge", { version, decks: decks.length, models: models.length })
      : "";
    renderNoteSetup();
    renderSyncSources();
    if ($("writing-panel")) await renderWriting();
  }

  // The writing cards are only for the languages written with Chinese characters, whose page has their panel.
  async function renderWriting() {
    if (ankiState.writingRun) return; // The panel shows the progress until the cards are made.
    $("writing-create").disabled = true;
    try {
      const saved = await api(`/api/anki/writing/settings?language=${encodeURIComponent(study.id)}`);
      $("writing-deck").value = saved.deck;
      $("writing-follow").checked = saved.follow;
      if ($("writing-basic")) $("writing-basic").checked = saved.basic_hanja;
      $("writing-choices").disabled = false;
    } catch (err) {
      $("writing-report").textContent = MiningCatI18n.message(err.message);
      return;
    }
    if (!ankiState.anki.connected) {
      $("writing-report").textContent = translate("settings_anki.writing_open_anki");
      return;
    }
    try {
      const plan = await api(`/api/anki/writing?language=${encodeURIComponent(study.id)}`);
      ankiState.writing = plan;
      if (plan.blocked) {
        $("writing-report").textContent = MiningCatI18n.message(plan.blocked);
        return;
      }
      // Without a known word yet, the button still adds the writing cards to the note type.
      $("writing-create").disabled = plan.installed && !plan.notes.length;
      $("writing-report").textContent =
        translate("settings_anki.writing_waiting", { count: plan.notes.length.toLocaleString(UI_LOCALE) }) +
        (plan.installed ? "" : ` ${translate("settings_anki.writing_full_sync")}`);
    } catch (err) {
      // The note type may be missing, which the panel says without a dialog at each visit.
      $("writing-report").textContent = MiningCatI18n.message(err.message);
    }
  }

  function sendWriting(action) {
    return api(`/api/anki/writing/${action}`, {
      language: study.id,
      deck: $("writing-deck").value,
      follow: $("writing-follow").checked,
      basic_hanja: $("writing-basic")?.checked ?? false,
    });
  }

  async function createWritingCards() {
    const { notes, batch } = ankiState.writing;
    const run = { stopped: false };
    let added = 0;
    let refused = 0;
    let reason = "";
    let failure = null;
    ankiState.writingRun = run;
    $("writing-create").disabled = true;
    $("writing-stop").disabled = false;
    $("writing-stop").hidden = false;
    try {
      await sendWriting("install");
      for (let start = 0; start < notes.length && !run.stopped; start += batch) {
        const progress = translate("settings_anki.writing_progress", {
          done: start.toLocaleString(UI_LOCALE),
          total: notes.length.toLocaleString(UI_LOCALE),
        });
        $("writing-report").textContent = `${progress} ${translate("settings_anki.writing_background")}`;
        const answer = await api("/api/anki/writing/cards", {
          language: study.id,
          notes: notes.slice(start, start + batch),
        });
        added += answer.added;
        refused += answer.refused;
        reason ||= answer.error || "";
        if (!run.stopped) await new Promise((resolve) => setTimeout(resolve, WRITING_PAUSE_MS));
      }
    } catch (err) {
      failure = err;
    }
    ankiState.writingRun = null;
    $("writing-stop").hidden = true;
    if (failure) showError(failure);
    await renderWriting(); // The cards made are no longer waiting, even after an error.
    if (failure) return;
    $("writing-report").textContent = translate(
      run.stopped ? "settings_anki.writing_stopped" : "settings_anki.writing_added",
      { count: added.toLocaleString(UI_LOCALE) },
    );
    if (refused)
      $("writing-report").textContent += ` ${translate("settings_anki.writing_refused", {
        count: refused.toLocaleString(UI_LOCALE),
        reason: MiningCatI18n.message(reason),
      })}`;
  }

  function stopWritingCards() {
    ankiState.writingRun.stopped = true;
    $("writing-stop").disabled = true;
    $("writing-report").textContent = translate("settings_anki.writing_stopping");
  }

  // The choices are saved at once, but only the button changes Anki's note type.
  async function saveWriting() {
    try {
      await sendWriting("settings");
    } catch (err) {
      showError(err);
      await renderWriting();
    }
  }

  async function loadWaitingCards() {
    const { count } = await api(`/api/cards/waiting?language=${encodeURIComponent(study.id)}`);
    $("cards-waiting").hidden = !count;
    $("cards-waiting").querySelector("strong").textContent = translate("settings_anki.cards_waiting", {
      count: count.toLocaleString(UI_LOCALE),
      s: count === 1 ? "" : "s",
    });
  }

  // The cards were sent or exported, so the counts change.
  function refreshCards() {
    loadWaitingCards().catch(showError);
    MiningCatSidebar.refreshCounts();
  }

  // The fields of the card are folded, until a note type is to be chosen.
  function showFields(shown) {
    $("note-fields").hidden = !shown;
    $("note-fields-toggle").setAttribute("aria-expanded", String(shown));
    $("note-fields-toggle").classList.toggle("active", shown);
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
      ankiState.anki.connected ? translate("settings_anki.choose_deck") : translate("settings_anki.open_anki_decks"),
    );
    const model = selectWith(
      ankiState.anki.models,
      setup.model,
      ankiState.anki.connected
        ? translate("settings_anki.choose_note_type")
        : translate("settings_anki.open_anki_note_types"),
    );
    deck.id = "note-deck";
    model.id = "note-model";
    $("note-deck").replaceWith(deck);
    $("note-model").replaceWith(model);
    $("note-tags").value = setup.tags || "mining-cat";
    renderVoices(language);
    model.addEventListener("change", () => {
      showFields(Boolean(model.value));
      renderMapping(model.value, {});
    });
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
        ? translate("settings_anki.deck_ready_save", { deck })
        : translate("settings_anki.deck_ready_choose_model", { deck });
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
      ? translate("settings_anki.update_note_type")
      : translate("settings_anki.create_note_type");
    $("note-type-install").title = installed
      ? translate("settings_anki.update_note_type_title")
      : translate("settings_anki.create_note_type_title");
    $("note-type-help").textContent = installed
      ? translate("settings_anki.updating_note_type")
      : translate("settings_anki.no_note_type");
  }

  async function installNoteType() {
    $("note-type-install").disabled = true;
    try {
      const { model, templates } = await api("/api/anki/note-type", { language: study.id });
      if (!ankiState.anki.models.includes(model)) ankiState.anki.models = [...ankiState.anki.models, model].sort();
      const select = $("note-model");
      if (![...select.options].some((option) => option.value === model)) select.add(new Option(model, model));
      select.value = model;
      showFields(true);
      await renderMapping(model, templates);
      $("note-saved").textContent = $("note-deck").value
        ? translate("settings_anki.model_ready_save", { model })
        : translate("settings_anki.model_ready_choose_deck", { model });
    } catch (err) {
      showError(err);
    }
    renderNoteTypeOffer();
  }

  async function renderVoices(language) {
    const select = $("note-voice");
    select.replaceChildren();
    try {
      const answer = await api(`/api/tts/voices?language=${encodeURIComponent(language)}`);
      options(
        select,
        [
          [
            "",
            answer.voices.length
              ? translate("settings_anki.none_generate_by_hand")
              : translate("settings_anki.no_voice_for_language"),
          ],
          ...answer.voices.map((voice) => [voice.id, MiningCatI18n.message(voice.label)]),
        ],
        answer.chosen,
      );
      select.disabled = !answer.voices.length;
    } catch (err) {
      showError(err);
    }
  }

  // These are the sentence audio's format, and the bitrates of that format (its default marked).
  function renderCardAudio() {
    const fmt = ankiState.config.audio_format;
    const { bitrates, default: standard } = ankiState.audioFormats[fmt];
    for (const input of document.querySelectorAll('input[name="audio-format"]')) input.checked = input.value === fmt;
    $("audio-voice-filter").checked = ankiState.config.audio_voice_filter;
    options(
      $("audio-bitrate"),
      bitrates.map((bitrate) => [
        String(bitrate),
        bitrate === standard ? translate("settings_anki.bitrate_default", { bitrate }) : `${bitrate} kb/s`,
      ]),
      String(ankiState.config.audio_bitrate),
    );
  }

  // A new format starts at its default bitrate.
  async function saveCardAudio(event) {
    const values = { audio_format: chosen("audio-format"), audio_voice_filter: $("audio-voice-filter").checked };
    if (event.target.name !== "audio-format") values.audio_bitrate = Number($("audio-bitrate").value);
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
      ["", translate("settings_anki.leave_empty")],
      ...Object.entries(ankiState.cardFields).map(([key, value]) => [`{${key}}`, value]),
    ];
    const rows = fields.flatMap((name, index) => {
      const value = saved && name in saved ? saved[name] : guess[name] || "";
      const select = el("select", {
        class: "form-select",
        "data-field": name,
        id: `note-field-${index}`,
      });
      const known = markers.some(([marker]) => marker === value);
      options(select, known ? markers : [...markers, [value, value]], value);
      return [el("label", { for: select.id, text: name }), select];
    });
    box.replaceChildren(
      rows.length
        ? el("div", { class: "mc-field-map" }, ...rows)
        : el("p", { class: EMPTY, text: translate("settings_anki.open_anki_fields") }),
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
      $("note-saved").textContent = translate("common.saved");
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
          text: translate("settings_anki.no_deck_yet"),
        }),
      );
  }

  function syncRow(source = {}) {
    const deck = selectWith(ankiState.anki.decks, source.deck, translate("settings_anki.deck"));
    deck.dataset.role = "deck";
    const labelled = (text, control) => el("label", {}, el("span", { class: "form-label d-block", text }), control);
    const fieldSelects = (fields, field, reading) => {
      const pick = selectWith(
        fields,
        field,
        fields.length || !deck.value
          ? translate("settings_anki.field")
          : translate("settings_anki.open_anki_fields_list"),
      );
      const pickReading = selectWith(fields, reading, translate("settings_anki.no_reading_field"));
      pick.dataset.role = "field";
      pickReading.dataset.role = "reading";
      return [pick, pickReading];
    };
    const [pick, pickReading] = fieldSelects([], source.field, source.reading_field);
    const fieldLabel = labelled(translate("settings_anki.word_field"), pick);
    const readingLabel = labelled(translate("settings_anki.reading_field"), pickReading);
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
      { class: "sync-source" },
      labelled(translate("settings_anki.deck"), deck),
      fieldLabel,
      readingLabel,
      plain("trash", translate("settings_anki.remove_deck"), () => row.remove()),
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
      report.textContent = translate("settings_anki.syncing");
      const result = await api("/api/anki/sync", {});
      const parts = [
        translate("settings_anki.cards_sent", { sent: result.cards.sent }) +
          (result.cards.failed ? translate("settings_anki.cards_refused", { count: result.cards.failed }) : ""),
      ];
      const languageResult = result.languages[study.id];
      if (languageResult) {
        parts.push(
          translate("settings_anki.sync_language", {
            name: study.name,
            notes: languageResult.notes,
            known: languageResult.known,
            learning: languageResult.learning,
          }) + (languageResult.kept ? translate("settings_anki.sync_kept", { count: languageResult.kept }) : ""),
        );
      }
      const written = result.writing[study.id];
      if (written) parts.push(translate("settings_anki.writing_added", { count: written.toLocaleString(UI_LOCALE) }));
      if (result.writing_error) parts.push(MiningCatI18n.message(result.writing_error));
      report.textContent = parts.join(" · ");
      refreshCards();
      if ($("writing-panel")) await renderWriting();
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
    $("note-fields-toggle").addEventListener("click", () => showFields($("note-fields").hidden));
    $("cards-send").addEventListener("click", async () => {
      $("cards-send").disabled = true;
      await MiningCatWaitingCards.send();
      $("cards-send").disabled = false;
      refreshCards();
    });
    $("cards-export").addEventListener("click", () => MiningCatWaitingCards.exportFile().then(refreshCards));
    for (const input of [
      ...document.querySelectorAll('input[name="audio-format"]'),
      $("audio-bitrate"),
      $("audio-voice-filter"),
    ])
      input.addEventListener("change", saveCardAudio);
    $("sync-add").addEventListener("click", () => {
      $("sync-sources").querySelector(".sync-empty")?.remove();
      $("sync-sources").append(syncRow());
    });
    $("sync-save").addEventListener("click", async () => {
      try {
        await saveSync();
        $("sync-report").textContent = translate("common.saved");
      } catch (err) {
        showError(err);
      }
    });
    $("sync-now").addEventListener("click", syncNow);
    if ($("writing-panel")) {
      $("writing-create").addEventListener("click", createWritingCards);
      $("writing-stop").addEventListener("click", stopWritingCards);
      for (const id of ["writing-deck", "writing-follow"]) $(id).addEventListener("change", saveWriting);
      // This choice changes which words wait for their card.
      $("writing-basic")?.addEventListener("change", async () => {
        await saveWriting();
        await renderWriting();
      });
    }
  }

  MiningCatSettings.tab("anki", { init, show: refreshAnki });
})();
