// These are the dictionaries and frequency lists MiningCat installs in one click (/api/dict/recommended).
// Ticked ones are downloaded from their makers' sites and imported one after the other.
// The guided setup (onboarding.js) and Settings › Dictionaries (settings/dictionaries.js) show them.
"use strict";

window.MiningCatRecommended = (() => {
  const LABELS = {
    dictionary: { one: translate("recommended.dictionary_one"), many: translate("recommended.dictionary_many") },
    frequency: { one: translate("recommended.list_one"), many: translate("recommended.list_many") },
  };
  // This is kept across pickers ("zh:dictionary"), so an installation goes on when its picker is closed or drawn again.
  // It reports to whichever picker of its language and kind is shown now.
  const installing = new Set();
  const results = {}; // This is the last installation's summary, shown under the list.
  const shownPickers = {};

  const plural = (count, one, many) => `${count.toLocaleString(UI_LOCALE)} ${count === 1 ? one : many}`;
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
      throw Object.assign(
        new Error(MiningCatI18n.message(data.error) || translate("ui.request_failed", { status: res.status })),
        {
          title: data.title || translate("common.error"),
        },
      );
    return data;
  }

  function sourceLink(href) {
    const link = Object.assign(document.createElement("a"), {
      href,
      target: "_blank",
      rel: "noopener",
      textContent: `${translate("recommended.source")} `,
    });
    const icon = element("i", "bi bi-box-arrow-up-right");
    icon.setAttribute("aria-hidden", "true");
    link.append(icon);
    return link;
  }

  // This builds a picker of one kind ("dictionary" or "frequency") for a language ({id, name}).
  // With `tickDefaults`, the recommended sources start ticked (the guided setup), and `installed()` runs after an installation.
  function create({ language, kind, tickDefaults = false, installed = () => {} }) {
    const key = `${language.id}:${kind}`;
    let sources = [];
    let ticked = new Set();
    let container = null;
    let loaded = false;
    // A new picker, when the setup opens again, starts without the summary of an earlier installation.
    if (!installing.has(key)) delete results[key];

    const busy = () => installing.has(key);
    const own = () => sources.filter((source) => source.kind === kind);
    const chosen = () => own().filter((source) => !source.installed && ticked.has(source.id));

    // This loads the sources and which are installed, unless `given` already holds them for the pickers of both kinds.
    // The recommended ones are ticked on the first load only, so the user's choices stay on later loads.
    async function load(given) {
      ({ sources } = given || (await fetchSources(language)));
      if (tickDefaults && !loaded)
        ticked = new Set(
          own()
            .filter((source) => source.checked && !source.installed)
            .map((source) => source.id),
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
        element("span", "fw-medium", MiningCatI18n.message(source.title)),
        source.installed
          ? element("span", "badge text-bg-success", translate("recommended.installed"))
          : element("span", "badge text-bg-light border", MiningCatI18n.megabytes(source.size_mb)),
      );
      const origin = element("div", "small");
      origin.append(sourceLink(source.source_url));
      row.append(input, label, element("div", "small", MiningCatI18n.message(source.description)), origin);
      if (source.note) row.append(element("div", "small text-warning-emphasis", MiningCatI18n.message(source.note)));
      return row;
    }

    function updateButton() {
      const button = container && container.querySelector("[data-install]");
      if (!button) return;
      const list = chosen();
      const total = list.reduce((sum, source) => sum + source.size_mb, 0);
      button.disabled = !list.length || busy();
      button.querySelector("[data-label]").textContent = list.length
        ? translate("recommended.install_count", {
            count: plural(list.length, LABELS[kind].one, LABELS[kind].many),
            size: MiningCatI18n.megabytes(total),
          })
        : translate("common.install");
    }

    // Draws the picker in `into` (the container it was drawn in last when left out).
    function render(into = container) {
      container = into;
      shownPickers[key] = picker;
      if (!own().length) {
        container.replaceChildren(
          element("p", "small m-0", translate("recommended.nothing_yet", { language: language.name })),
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
      bar.setAttribute("aria-label", translate("recommended.installation"));
      bar.style.height = ".5rem";
      bar.hidden = !busy();
      bar.append(element("div", "progress-bar"));
      progress.append(bar, element("p", "small text-body-secondary mt-1 mb-0 mc-pre-line", results[key] || ""));
      const actions = element("div", "d-flex flex-wrap align-items-center gap-2");
      actions.append(button);
      // With nothing left to install, there is no button.
      actions.hidden = own().every((source) => source.installed) && !busy();
      const intro = element("p", "m-0", translate("recommended.intro", { kind: LABELS[kind].many }));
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
      // Reports go to the picker shown now, since the setup may have been closed and opened again meanwhile.
      const report = (message, fraction) => {
        const shown = shownPickers[key];
        const box = shown && shown.container && shown.container.querySelector("[data-install-progress]");
        if (!box) return;
        box.querySelector("p").textContent = message;
        box.querySelector(".progress-bar").style.width = `${Math.round(fraction * 100)}%`;
      };
      const failed = [];
      for (const [index, source] of list.entries()) {
        const counter = list.length > 1 ? ` (${index + 1}/${list.length})` : "";
        report(translate("recommended.starting", { title: MiningCatI18n.message(source.title), counter }), 0);
        try {
          const { job } = await api("/api/dict/recommended/install", { language: language.id, id: source.id });
          await MiningCatUI.followImport(job, (message, fraction) =>
            report(
              translate("recommended.progress", { title: MiningCatI18n.message(source.title), counter, message }),
              fraction,
            ),
          );
          source.installed = true;
          ticked.delete(source.id);
        } catch (err) {
          failed.push(
            translate("recommended.failed_item", {
              title: MiningCatI18n.message(source.title),
              error: MiningCatI18n.message(err.message),
            }),
          );
        }
      }
      installing.delete(key);
      const done = list.filter((source) => source.installed).map((source) => MiningCatI18n.message(source.title));
      results[key] = [
        done.length ? translate("recommended.installed_list", { list: done.join(", ") }) : "",
        ...(failed.length ? [translate("recommended.not_installed"), ...failed] : []),
      ]
        .filter(Boolean)
        .join("\n");
      const shown = shownPickers[key];
      try {
        await shown.load(); // The picker loads its own copy of the list, in case it was opened again meanwhile.
      } catch {
        // The picker stays drawn as it was.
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
