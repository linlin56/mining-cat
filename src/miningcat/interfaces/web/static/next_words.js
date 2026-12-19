// The Next words page lists the most frequent words of the frequency lists not studied yet (api/frequency/next).
"use strict";

(() => {
  const { translate, $, study, api, el, icon, showError } = MiningCatPage;

  let loads = 0; // Each load gets a number, so an older one that answers later is ignored.

  const message = (text) =>
    el("tr", {}, el("td", { colspan: "6", class: "text-body-secondary text-center py-4", text }));

  async function setStatus(word, status, buttons) {
    for (const button of buttons) button.disabled = true;
    try {
      await api("/api/words/status", { language: study.id, expression: word.expression, reading: "", status });
      await load();
    } catch (err) {
      for (const button of buttons) button.disabled = false;
      showError(err);
    }
  }

  function row(word, index) {
    const buttons = [];
    const button = (status, label, name) => {
      const button = el(
        "button",
        {
          type: "button",
          class: "btn btn-sm btn-link link-secondary p-0",
          title: label,
          "aria-label": `${label}: ${word.expression}`,
          onclick: () => setStatus(word, status, buttons),
        },
        icon(name),
      );
      buttons.push(button);
      return button;
    };
    return el(
      "tr",
      {},
      el("td", { class: "text-end text-body-secondary", text: String(index + 1) }),
      el("td", { class: "text-end font-monospace small", text: `#${word.rank.toLocaleString(UI_LOCALE)}` }),
      el("td", { class: "fs-5", lang: study.tag, text: word.expression }),
      el("td", { class: "text-nowrap", text: word.reading || "-" }),
      el("td", { class: "small", text: word.meaning || "-" }),
      el(
        "td",
        { class: "text-end text-nowrap" },
        el(
          "div",
          { class: "d-inline-flex gap-3" },
          button("known", translate("next_words.mark_known"), "check2-circle"),
          button("ignored", translate("next_words.ignore"), "eye-slash"),
        ),
      ),
    );
  }

  async function load() {
    const body = $("next-words");
    const current = ++loads;
    let data;
    try {
      data = await api(`/api/frequency/next?language=${encodeURIComponent(study.id)}`);
    } catch (err) {
      if (current !== loads) return;
      body.replaceChildren(message(translate("next_words.cant_load")));
      showError(err);
      return;
    }
    if (current !== loads) return;
    const { frontier, words } = data;
    if (!frontier) {
      $("next-summary").textContent = "";
      body.replaceChildren(message(translate("next_words.no_frequency_list")));
      return;
    }
    const several = frontier.dictionaries.length > 1;
    $("next-summary").textContent = translate(several ? "next_words.summary_several" : "next_words.summary_one", {
      title: frontier.title,
      known: frontier.known.toLocaleString(UI_LOCALE),
      words: frontier.words.toLocaleString(UI_LOCALE),
    });
    body.replaceChildren(...(words.length ? words.map(row) : [message(translate("next_words.you_have_every_word"))]));
  }

  load();
})();
