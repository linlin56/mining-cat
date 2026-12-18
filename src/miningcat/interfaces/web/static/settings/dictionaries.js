// Settings › Dictionaries holds the dictionaries and the frequency lists, imported or installed in one click.
"use strict";

(() => {
  const { $, study, api, el, icon, showError, confirmBox } = MiningCatPage;
  const { EMPTY } = MiningCatSettings;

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

  async function loadDictionaries() {
    const [{ dictionaries }, { lists }] = await Promise.all([
      api("/api/dict"),
      api(`/api/frequency/lists?language=${study.id}`),
    ]);
    const frequencyIds = new Set(lists.map((list) => list.id));
    const box = $("dict-list");
    const list = dictionaries.filter(
      (dictionary) => dictionary.language === study.id && !frequencyOnly(dictionary, frequencyIds),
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
                style: "flex: 1 1 0; min-width: 9rem",
                class: `fw-semibold${listed.enabled ? "" : " text-body-secondary text-decoration-line-through"}`,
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
    } = await api(`/api/frequency/lists?language=${study.id}`);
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
                await api("/api/frequency/list", { language: study.id, ids });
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
            // A disabled list that is a dictionary too is enabled again with the dictionaries, and the others are enabled here.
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

  // `kind` is "dict" or "freq", and names the card whose button and progress bar show the import.
  async function importDictionary(file, kind = "dict") {
    if (!file) return;
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("language", study.id);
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
