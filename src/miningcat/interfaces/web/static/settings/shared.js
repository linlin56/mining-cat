// Each tab of the Settings page has its own script beside this one. A tab is set up and loaded when it is opened.
"use strict";

window.MiningCatSettings = (() => {
  const { $, el, icon, showError } = MiningCatPage;

  const EMPTY = "text-body-secondary small m-0"; // These are the classes of a list's note when it is empty.
  // These had a tab once, and are pages now.
  const MOVED = { cards: "/cards/", languages: "/words/" };
  const tabs = {}; // Each entry is {init, show, ready}.

  // A tab's script gives `init`, run once, and `show`, run each time the tab is opened.
  function tab(name, { init, show }) {
    tabs[name] = { init, show, ready: false };
  }

  // This green badge says that something is ready.
  const done = (text) => el("span", { class: "mc-done" }, icon("check2"), text);

  // This button is only an icon, with its name for the screen readers.
  const plain = (name, label, onclick, attrs = {}) =>
    el(
      "button",
      { type: "button", class: "mc-plain", title: label, "aria-label": label, onclick, ...attrs },
      icon(name),
    );

  // This is a line of a list, as the `row` of components/forms.html writes it.
  const row = (title, hint, controls, ...more) =>
    el(
      "div",
      { class: "mc-row" },
      el("div", { class: "mc-row-text" }, el("strong", { text: title })),
      el("p", { class: "mc-row-hint", text: hint }),
      el("div", { class: "mc-row-control mc-row-controls" }, ...controls),
      ...more,
    );

  async function open() {
    const asked = location.hash.slice(1);
    if (MOVED[asked]) return location.replace(MOVED[asked]);
    const name = $(`tab-${asked}`) ? asked : "dictionaries";
    for (const link of document.querySelectorAll("[data-tab]"))
      link.setAttribute("aria-selected", String(link.dataset.tab === name));
    for (const panel of document.querySelectorAll(".tab-panel")) panel.hidden = panel.id !== `tab-${name}`;
    window.scrollTo(0, 0);
    const opened = tabs[name];
    try {
      if (!opened.ready) opened.init();
      opened.ready = true;
      await opened.show();
    } catch (err) {
      showError(err);
    }
  }

  // This shows the log of an install started here from the jobs' events, which start over with each job.
  // An install offered by a tool keeps its log there. The `id` names the element showing it, and the result is a function that closes it.
  function showInstallLog(id) {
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

  // Every tab's script is loaded by then.
  document.addEventListener("DOMContentLoaded", () => {
    window.addEventListener("hashchange", open);
    open();
  });

  return { EMPTY, done, plain, row, showInstallLog, tab };
})();
