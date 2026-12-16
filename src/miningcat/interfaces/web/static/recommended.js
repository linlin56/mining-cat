// The dictionaries and frequency lists MiningCat installs in one click (/api/dict/recommended): ticked, then
// downloaded from their makers' sites and imported one after the other. Shown by the guided setup (onboarding.js)
// and in Settings › Dictionaries (settings.js).
"use strict";

window.MiningCatRecommended = (() => {
  const LABELS = {
    dictionary: { one: "dictionary", many: "dictionaries" },
    frequency: { one: "list", many: "lists" },
  };
  // Kept across the pickers ("zh:dictionary"): an installation goes on when its picker is closed or drawn again,
  // and reports to the picker of its language and kind shown now.
  const installing = new Set();
  const results = {}; // the last installation's summary, shown under the list
  const shownPickers = {};

  const plural = (n, one, many) => `${n.toLocaleString(UI_LOCALE)} ${n === 1 ? one : many}`;
  const megabytes = (mb) =>
    mb < 1 ? "< 1 MB" : `${mb.toLocaleString(UI_LOCALE, { maximumFractionDigits: mb < 10 ? 1 : 0 })} MB`;
  const element = (tag, className, text) =>
    Object.assign(document.createElement(tag), { className, ...(text === undefined ? {} : { textContent: text }) });

  const fetchSources = (language) => api(`/api/dict/recommended?language=${encodeURIComponent(language.id)}`);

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

  function sourceLink(href) {
    const a = Object.assign(document.createElement("a"), {
      href,
      target: "_blank",
      rel: "noopener",
      textContent: "Source ",
    });
    const i = element("i", "bi bi-box-arrow-up-right");
    i.setAttribute("aria-hidden", "true");
    a.append(i);
    return a;
  }

  // A picker of one kind ("dictionary" or "frequency") for a language ({id, name}). `tickDefaults`: the sources
  // MiningCat recommends start ticked (the guided setup), else none. `installed()`: called after an installation.
  function create({ language, kind, tickDefaults = false, installed = () => {} }) {
    const key = `${language.id}:${kind}`;
    let sources = [];
    let ticked = new Set();
    let container = null;
    let loaded = false;
    // a new picker (the setup opened again) starts without the summary of an installation of before
    if (!installing.has(key)) delete results[key];

    const busy = () => installing.has(key);
    const own = () => sources.filter((s) => s.kind === kind);
    const chosen = () => own().filter((s) => !s.installed && ticked.has(s.id));

    // The sources and which are installed (`given`: already fetched, for the pickers of both kinds). The recommended
    // ones are ticked on the first load only: loaded again, the user's choices stay.
    async function load(given) {
      ({ sources } = given || (await fetchSources(language)));
      if (tickDefaults && !loaded)
        ticked = new Set(
          own()
            .filter((s) => s.checked && !s.installed)
            .map((s) => s.id),
        );
      loaded = true;
    }

    function sourceRow(source) {
      const row = element("div", "form-check border rounded py-2 pe-2 ps-5 m-0");
      const input = element("input", "form-check-input");
      input.type = "checkbox";
      input.id = `recommended-${container.dataset.recommended || kind}-${source.id}`;
      input.checked = source.installed || ticked.has(source.id);
      input.disabled = source.installed || busy();
      input.addEventListener("change", () => {
        if (input.checked) ticked.add(source.id);
        else ticked.delete(source.id);
        updateButton();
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
      origin.append(sourceLink(source.source_url));
      row.append(input, label, element("div", "small", source.description), origin);
      if (source.note) row.append(element("div", "small text-warning-emphasis", source.note));
      return row;
    }

    function updateButton() {
      const button = container && container.querySelector("[data-install]");
      if (!button) return;
      const list = chosen();
      const total = list.reduce((sum, s) => sum + s.size_mb, 0);
      button.disabled = !list.length || busy();
      button.querySelector("[data-label]").textContent = list.length
        ? `Install ${plural(list.length, LABELS[kind].one, LABELS[kind].many)} (${megabytes(total)})`
        : "Install";
    }

    // Draws the picker in `into` (the container it was drawn in last when left out).
    function render(into = container) {
      container = into;
      shownPickers[key] = picker;
      if (!own().length) {
        container.replaceChildren(
          element("p", "small m-0", `MiningCat has nothing to install in one click for ${language.name} yet.`),
        );
        return;
      }
      const button = element("button", "btn btn-primary");
      button.type = "button";
      button.dataset.install = kind;
      const spinner = element("span", "spinner-border spinner-border-sm");
      spinner.hidden = !busy();
      const icon = element("i", "bi bi-download");
      icon.hidden = busy();
      const label = element("span", "");
      label.dataset.label = "";
      button.append(spinner, icon, " ", label);
      button.addEventListener("click", install);
      const progress = element("div", "");
      progress.dataset.installProgress = "";
      progress.hidden = !busy() && !results[key];
      const bar = element("div", "progress");
      bar.setAttribute("role", "progressbar");
      bar.setAttribute("aria-label", "Installation");
      bar.style.height = ".5rem";
      bar.hidden = !busy();
      bar.append(element("div", "progress-bar"));
      progress.append(bar, element("p", "small text-body-secondary mt-1 mb-0 mc-pre-line", results[key] || ""));
      const actions = element("div", "d-flex flex-wrap align-items-center gap-2");
      actions.append(button);
      // nothing left to install: no button
      actions.hidden = own().every((s) => s.installed) && !busy();
      const intro = element(
        "p",
        "m-0",
        `These open ${LABELS[kind].many} install in one click: MiningCat downloads them from their makers' sites.`,
      );
      container.replaceChildren(intro, ...own().map(sourceRow), actions, progress);
      updateButton();
    }

    // Installs the ticked sources, one after the other: one that fails doesn't stop the others.
    async function install() {
      const list = chosen();
      if (!list.length || busy()) return;
      installing.add(key);
      delete results[key];
      render();
      // to the picker shown now: the setup may have been closed and opened again meanwhile
      const report = (message, fraction) => {
        const shown = shownPickers[key];
        const box = shown && shown.container && shown.container.querySelector("[data-install-progress]");
        if (!box) return;
        box.querySelector("p").textContent = message;
        box.querySelector(".progress-bar").style.width = `${Math.round(fraction * 100)}%`;
      };
      const failed = [];
      for (const [i, source] of list.entries()) {
        const counter = list.length > 1 ? ` (${i + 1}/${list.length})` : "";
        report(`“${source.title}”${counter}: starting…`, 0);
        try {
          const { job } = await api("/api/dict/recommended/install", { language: language.id, id: source.id });
          await MiningCatUI.followImport(job, (message, fraction) =>
            report(`“${source.title}”${counter}: ${message}`, fraction),
          );
          source.installed = true;
          ticked.delete(source.id);
        } catch (err) {
          failed.push(`“${source.title}”: ${err.message}`);
        }
      }
      installing.delete(key);
      const done = list.filter((s) => s.installed).map((s) => s.title);
      results[key] = [
        done.length ? `✓ Installed: ${done.join(", ")}.` : "",
        ...(failed.length ? ["Not installed:", ...failed] : []),
      ]
        .filter(Boolean)
        .join("\n");
      const shown = shownPickers[key];
      try {
        await shown.load(); // its own copy of the list, if it was opened again meanwhile
      } catch {
        /* drawn as it was */
      }
      if (shown.container && shown.container.isConnected) shown.render();
      await shown.installed();
    }

    const picker = {
      kind,
      load,
      render,
      installed,
      get container() {
        return container;
      },
    };
    return picker;
  }

  return { create, fetchSources };
})();
