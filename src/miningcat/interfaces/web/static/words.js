// The My words page lists the words of the language studied, with their status.
"use strict";

(() => {
  const { translate, $, study, api, el, icon, dialog, pageError, showError, chosen } = MiningCatPage;

  const PAGE = 500;
  const MOST = 5000; // The server gives no more words at once.
  const SOURCES = { manual: translate("words.source_you"), card: translate("words.source_card"), anki: "Anki" };
  const STATUSES = {
    learning: [translate("words.status_learning"), "bg-warning-subtle text-warning-emphasis"],
    known: [translate("words.status_known"), "bg-success-subtle text-success-emphasis"],
    ignored: [translate("words.status_ignored"), "bg-secondary-subtle text-secondary-emphasis"],
  };

  let limit = PAGE;
  let loads = 0; // Each load gets a number, so an older one that answers later is ignored.

  async function forget(word) {
    try {
      const { language, expression, reading } = word;
      await api("/api/words/status", { language, expression, reading, status: "new" });
      await load();
    } catch (err) {
      showError(err);
    }
  }

  function row(word) {
    const [label, color] = STATUSES[word.status] || [word.status, "bg-secondary-subtle text-secondary-emphasis"];
    const added = new Date(word.added * 1000);
    return el(
      "tr",
      {},
      el("td", { class: "fs-5 fw-semibold", lang: word.language, text: word.expression }),
      el("td", { class: "text-body-secondary", text: word.reading }),
      el("td", {}, el("span", { class: `badge rounded-pill ${color}`, text: label })),
      el("td", { text: SOURCES[word.source] || word.source }),
      el("td", {
        class: "text-body-secondary text-nowrap",
        title: added.toLocaleString(UI_LOCALE),
        text: added.toLocaleDateString(UI_LOCALE, { dateStyle: "medium" }),
      }),
      el(
        "td",
        { class: "text-end" },
        el(
          "button",
          {
            class: "btn btn-sm btn-link link-secondary",
            type: "button",
            title: translate("words.forget_this_word"),
            "aria-label": translate("words.forget_word", { expression: word.expression }),
            onclick: () => forget(word),
          },
          icon("x-lg"),
        ),
      ),
    );
  }

  function message(text) {
    return el("tr", {}, el("td", { colspan: "6", class: "text-body-secondary text-center py-5", text }));
  }

  async function load() {
    const current = ++loads;
    const status = chosen("status");
    const params = new URLSearchParams({ language: study.id, order: $("order").value, limit: String(limit) });
    if (status) params.set("status", status);
    const [{ counts }, { words }] = await Promise.all([api("/api/mining/languages"), api(`/api/words?${params}`)]);
    if (current !== loads) return;
    for (const key of Object.keys(STATUSES))
      $(`count-${key}`).textContent = (counts[study.id]?.[key] || 0).toLocaleString(UI_LOCALE);
    const none = status ? translate("words.no_words_here") : translate("words.no_words_yet");
    $("words").replaceChildren(...(words.length ? words.map(row) : [message(none)]));
    $("more").hidden = words.length < limit || limit >= MOST;
  }

  // Excel can save a CSV in an older encoding, which would turn the words into other characters.
  async function readUtf8(file) {
    try {
      return new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
    } catch {
      throw pageError(translate("common.import"), translate("words.import_not_utf8"));
    }
  }

  async function importFile(file) {
    $("words-import").disabled = true;
    try {
      const report = await api("/api/words/import", { text: await readUtf8(file) });
      limit = PAGE;
      await load();
      const lines = [translate("words.import_done", report)];
      if (report.skipped) lines.push(translate("words.import_skipped", { count: report.skipped }));
      dialog(translate("common.import"), lines.join(" "));
    } catch (err) {
      showError(err);
    } finally {
      $("words-import").disabled = false;
    }
  }

  const reload = () => load().catch(showError);

  for (const control of [...document.querySelectorAll('input[name="status"]'), $("order")])
    control.addEventListener("change", () => {
      limit = PAGE;
      reload();
    });
  $("words-import").addEventListener("click", () => $("words-file").click());
  $("words-file").addEventListener("change", (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (file) importFile(file);
  });
  $("more").addEventListener("click", () => {
    limit = Math.min(MOST, limit * 2);
    reload();
  });
  reload();
})();
