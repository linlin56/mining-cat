// Settings › Dictionaries holds the dictionaries and the frequency lists, imported or installed in one click.
"use strict";

(() => {
  const { translate, $, study, api, el, showError, confirmBox } = MiningCatPage;
  const { EMPTY, plain, row } = MiningCatSettings;

  // A dictionary that only has word frequencies is listed with the frequency lists, not with the dictionaries.
  const frequencyOnly = (dictionary, frequencyIds) =>
    frequencyIds.has(dictionary.id) && !dictionary.term_count && !dictionary.kanji_count;

  // These are the one-click pickers by kind (recommended.js), drawn again when a dictionary is imported or deleted.
  // That keeps the installed marks right, while an installation redraws its own picker.
  const installed = () => Promise.all([loadDictionaries(), loadFrequency()]);
  const recommendedPickers = ["dictionary", "frequency"].map((kind) =>
    MiningCatRecommended.create({ language: { id: study.id, name: study.name }, kind, installed }),
  );

  async function refreshRecommended() {
    const sources = await MiningCatRecommended.fetchSources({ id: study.id });
    for (const picker of recommendedPickers) {
      await picker.load(sources);
      picker.render($(`${picker.kind}-recommended`));
    }
  }

  const entries = (count, what) => (count ? `${count.toLocaleString(UI_LOCALE)} ${what}` : "");

  // This switch turns a dictionary or a frequency list on.
  function listSwitch(title, checked, onchange, disabled = false) {
    const input = el("input", {
      type: "checkbox",
      role: "switch",
      class: "form-check-input",
      autocomplete: "off",
      checked,
      disabled,
      "aria-label": translate("ui.use_title", { title }),
      onchange,
    });
    return el("div", { class: "form-check form-switch mc-row-control" }, input);
  }

  async function change(request) {
    try {
      await request();
    } catch (err) {
      showError(err);
    }
    return Promise.all([loadDictionaries(), loadFrequency()]);
  }

  async function remove(dictionary, title, message) {
    if (
      !(await confirmBox(
        title,
        `${message} ${translate("settings_dictionaries.import_again")}`,
        translate("common.delete"),
      ))
    )
      return;
    await change(() => api(`/api/dict/${dictionary.id}/delete`, {}));
    refreshRecommended().catch(showError);
  }

  async function loadDictionaries() {
    const [{ dictionaries }, { lists }] = await Promise.all([
      api("/api/dict"),
      api(`/api/frequency/lists?language=${study.id}`),
    ]);
    const frequencyIds = new Set(lists.map((list) => list.id));
    const box = $("dict-list");
    const shown = dictionaries.filter(
      (dictionary) => dictionary.languages.includes(study.id) && !frequencyOnly(dictionary, frequencyIds),
    );
    const shownIds = new Set(shown.map((dictionary) => dictionary.id));
    // The order also covers the dictionaries of the other languages and the frequency lists.
    const others = dictionaries.map((dictionary) => dictionary.id).filter((id) => !shownIds.has(id));
    const saveOrder = () => {
      const ids = [...box.querySelectorAll("[data-dictionary]")].map((line) => Number(line.dataset.dictionary));
      return change(() => api("/api/dict/reorder", { ids: [...ids, ...others] }));
    };
    box.replaceChildren(
      ...(shown.length
        ? shown.map((dictionary) => dictionaryRow(dictionary, saveOrder))
        : [el("p", { class: `${EMPTY} py-3`, text: translate("settings_dictionaries.no_dictionary") })]),
    );
  }

  function dictionaryRow(dictionary, saveOrder) {
    const shared = dictionary.languages
      .filter((language) => language !== study.id)
      .map((language) => translate(`languages.${language}`));
    const details = [
      dictionary.revision,
      entries(dictionary.term_count, translate("ui.terms")),
      entries(dictionary.kanji_count, translate("ui.characters")),
      entries(dictionary.stroke_count, translate("ui.stroke_orders")),
      // The makers of a stroke order are credited as their licenses ask, such as the Ministry of Education for taiwan-strokes.
      dictionary.stroke_count && dictionary.author ? `© ${dictionary.author}` : "",
      entries(dictionary.meta_count, translate("settings_dictionaries.frequency_pitch_entries")),
      // Turning off or deleting a stroke order changes the other languages it draws too.
      shared.length ? translate("settings_dictionaries.shared_with", { languages: shared.join(", ") }) : "",
    ];
    const panel = displayPanel(dictionary);
    panel.hidden = !openDisplays.has(dictionary.id);
    const display = plain(
      "sliders",
      translate("settings_dictionaries.display_of", { title: dictionary.title }),
      () => {
        panel.hidden = !panel.hidden;
        display.setAttribute("aria-expanded", String(!panel.hidden));
        if (panel.hidden) openDisplays.delete(dictionary.id);
        else openDisplays.add(dictionary.id);
      },
      { "aria-expanded": String(!panel.hidden) },
    );
    const use = listSwitch(dictionary.title, Boolean(dictionary.enabled), (event) => {
      const enabled = event.target.checked;
      change(() => api(`/api/dict/${dictionary.id}`, { enabled }));
    });
    const bin = plain("trash", translate("settings_dictionaries.delete_title", { title: dictionary.title }), () =>
      remove(
        dictionary,
        translate("settings_dictionaries.delete_dictionary"),
        translate("settings_dictionaries.delete_confirm", { title: dictionary.title }),
      ),
    );
    const line = row(dictionary.title, details.filter(Boolean).join(" · "), [display, use, bin], panel);
    line.dataset.dictionary = dictionary.id;
    line.classList.add("mc-row-sortable");
    line.classList.toggle("mc-row-off", !dictionary.enabled);
    line.prepend(grip(line, dictionary, saveOrder));
    return line;
  }

  // The dots of a row move it, dragged or with the arrow keys.
  // The other rows move around the dragged one, which stays in the page and so keeps the pointer.
  function grip(line, dictionary, saveOrder) {
    const handle = plain(
      "grip-vertical",
      translate("settings_dictionaries.move_title", { title: dictionary.title }),
      null,
    );
    handle.classList.add("mc-grip");
    let moved = false;
    let beforeMid = null,
      afterMid = null;
    handle.addEventListener("pointerdown", (event) => {
      handle.setPointerCapture(event.pointerId);
      moved = false;
      beforeMid = afterMid = null;
      line.classList.add("dragged");
    });
    handle.addEventListener("pointermove", (event) => {
      if (!handle.hasPointerCapture(event.pointerId)) return;
      const before = line.previousElementSibling;
      const after = line.nextElementSibling;
      if (after && afterMid === null) {
        const box = after.getBoundingClientRect();
        afterMid = box.top + box.height / 2;
      }
      if (before && beforeMid === null) {
        const box = before.getBoundingClientRect();
        beforeMid = box.top + box.height / 2;
      }
      if (after && event.clientY > afterMid) {
        line.before(after);
        beforeMid = afterMid = null;
      } else if (before && event.clientY < beforeMid) {
        line.after(before);
        beforeMid = afterMid = null;
      } else return;
      moved = true;
    });
    handle.addEventListener("lostpointercapture", () => {
      line.classList.remove("dragged");
      if (moved) saveOrder();
    });
    handle.addEventListener("keydown", async (event) => {
      const neighbour = { ArrowUp: line.previousElementSibling, ArrowDown: line.nextElementSibling }[event.key];
      if (!neighbour) return;
      event.preventDefault();
      if (event.key === "ArrowUp") line.after(neighbour);
      else line.before(neighbour);
      await saveOrder();
      // The list was drawn again, so its new button takes the focus back.
      $("dict-list").querySelector(`[data-dictionary="${dictionary.id}"] .mc-grip`)?.focus();
    });
    return handle;
  }

  // These are the parts of a dictionary's definitions (catalog.PARTS) that the popup shows and the card creator ticks at first.
  // The card creator still offers the others.
  const DEFINITION_PARTS = [
    ["translations", translate("settings_dictionaries.translations")],
    ["monolingual", translate("settings_dictionaries.monolingual")],
    ["examples", translate("settings_dictionaries.examples")],
    ["forms", translate("settings_dictionaries.forms_of_other_words")],
    ["notes", translate("settings_dictionaries.notes_part")],
    ["source", translate("settings_dictionaries.source_link")],
  ];
  const openDisplays = new Set(); // These dictionaries keep their panel open when the list is drawn again.

  function displayPanel(display) {
    const choices = (where, label, chosen) => {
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
      { class: "mc-row-panel mc-inset vstack gap-2 small" },
      choices("popup", translate("settings_dictionaries.popup"), display.display.popup),
      choices("card", translate("settings_dictionaries.cards_ticked_first"), display.display.card || ["translations"]),
      el("p", {
        class: "text-body-secondary m-0",
        text: translate("settings_dictionaries.card_creator_ticks"),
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
    } = await api(`/api/frequency/lists?language=${study.id}`);
    const box = $("freq-lists");
    // The lists turned on are combined (see frequency.py).
    box.replaceChildren(
      ...(lists.length
        ? lists.map((list) => frequencyRow(list, chosen))
        : [el("p", { class: `${EMPTY} py-3`, text: translate("settings_dictionaries.no_frequency") })]),
    );
    $("freq-next").hidden = $("freq-known").hidden = !frontier;
    if (frontier) {
      const share = frontier.words ? (100 * frontier.known) / frontier.words : 0;
      $("freq-known-count").textContent = translate("settings_dictionaries.known_of_words", {
        known: frontier.known.toLocaleString(UI_LOCALE),
        words: frontier.words.toLocaleString(UI_LOCALE),
      });
      $("freq-known-bar").style.width = `${share}%`;
      $("freq-known-progress").setAttribute("aria-valuenow", Math.round(share));
    }
    $("freq-frontier").textContent = frontier
      ? translate("settings_dictionaries.frontier_text", {
          limit: frontier.limit.toLocaleString(UI_LOCALE),
          base: base.toLocaleString(UI_LOCALE),
          per_word: perWord,
        })
      : translate("settings_dictionaries.without_frequency_list");
  }

  function frequencyRow(list, chosen) {
    const use = listSwitch(
      list.title,
      chosen.includes(list.id),
      () => {
        const ids = [...$("freq-lists").querySelectorAll("input:checked")].map((input) => Number(input.value));
        change(() => api("/api/frequency/list", { language: study.id, ids }));
      },
      !list.enabled,
    );
    use.querySelector("input").value = list.id;
    // A disabled list that is a dictionary too is enabled again with the dictionaries, and the others are enabled here.
    const enable =
      !list.enabled && !list.has_terms
        ? el("button", {
            class: "btn btn-sm btn-outline-secondary",
            type: "button",
            text: translate("common.enable"),
            onclick: () => change(() => api(`/api/dict/${list.id}`, { enabled: true })),
          })
        : null;
    const what = list.has_terms
      ? translate("settings_dictionaries.also_dictionary", { title: list.title })
      : translate("settings_dictionaries.delete_confirm", { title: list.title });
    const bin = plain("trash", translate("settings_dictionaries.delete_title", { title: list.title }), () =>
      remove(list, translate("settings_dictionaries.delete_frequency_list"), what),
    );
    const hint = [
      entries(list.meta_count, translate("settings_dictionaries.entries")),
      list.enabled ? "" : translate("settings_dictionaries.disabled"),
    ]
      .filter(Boolean)
      .join(" · ");
    const line = row(list.title, hint, [enable, use, bin]);
    line.classList.toggle("mc-row-off", !list.enabled);
    return line;
  }

  // `kind` is "dict" or "freq", and names the card whose button and progress bar show the import.
  async function importDictionary(file, kind = "dict") {
    if (!file) return;
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("language", study.id);
    const progress = $(`${kind}-progress`);
    progress.hidden = false;
    $(`${kind}-progress-bar`).style.width = "0%";
    $(`${kind}-progress-text`).textContent = translate("ui.uploading", { name: file.name });
    $(`${kind}-pick`).disabled = true;
    try {
      const res = await fetch("/api/dict/import", { method: "POST", headers: { "X-MiningCat": "1" }, body: form });
      const data = await res.json();
      if (!res.ok) throw Object.assign(new Error(MiningCatI18n.message(data.error)), { title: data.title });
      $(`${kind}-progress-text`).textContent = translate("settings_dictionaries.importing", { title: data.title });
      // The server adds an imported frequency list to the lists used.
      const imported = await MiningCatUI.followImport(data.job, (message, fraction) => {
        $(`${kind}-progress-bar`).style.width = `${Math.round(fraction * 100)}%`;
        $(`${kind}-progress-text`).textContent = translate("settings_dictionaries.importing_message", {
          title: data.title,
          message,
        });
      });
      $(`${kind}-progress-text`).textContent = translate("settings_dictionaries.imported", {
        title: data.title,
        count: MiningCatUI.importedCount(imported),
      });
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

  function init() {
    for (const kind of ["dict", "freq"]) {
      $(`${kind}-pick`).addEventListener("click", () => $(`${kind}-file`).click());
      $(`${kind}-file`).addEventListener("change", (event) => {
        const file = event.target.files[0];
        event.target.value = "";
        importDictionary(file, kind);
      });
    }
  }

  const show = () => Promise.all([loadDictionaries(), loadFrequency(), refreshRecommended()]);

  MiningCatSettings.tab("dictionaries", { init, show });
})();
