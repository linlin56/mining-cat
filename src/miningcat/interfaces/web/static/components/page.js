// The scripts of the pages share the server's API, the language studied, elements and errors.
"use strict";

window.MiningCatPage = (() => {
  const $ = (id) => document.getElementById(id);

  // The language studied comes as application/study_language.py describes it.
  const study = JSON.parse(document.body.dataset.study || "null");

  const pageError = (title, message) => Object.assign(new Error(message), { title });

  async function api(path, body) {
    const init =
      body === undefined
        ? {}
        : {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
            body: JSON.stringify(body),
          };
    let res;
    try {
      res = await fetch(path, init);
    } catch {
      throw pageError("Server unreachable", "MiningCat isn't answering. Is it still running?");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw pageError(data.title || "Error", data.error || `Request failed (${res.status})`);
    return data;
  }

  // This makes an element with its attributes: `class`, `text`, `on<event>`, and any other one as it is.
  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat())
      if (child !== null && child !== undefined && child !== false) node.append(child);
    return node;
  }

  // This is a Bootstrap icon, for the buttons without a label.
  const icon = (name) => el("i", { class: `bi bi-${name}`, "aria-hidden": "true" });

  // This resolves to whether the button of value true was clicked (ui.js).
  const dialog = (title, message, buttons) =>
    MiningCatUI.dialog(title, message, buttons).then((value) => value === "true");
  const showError = (err) => dialog(err.title || "Error", err.message || String(err));
  const confirmBox = (title, message, label) =>
    dialog(title, message, [
      { label: "Cancel", value: false },
      { label, value: true, primary: true },
    ]);

  // The choices of a select are values, or [value, label] pairs.
  function options(select, values, value) {
    select.replaceChildren(
      ...values.map((item) => (Array.isArray(item) ? new Option(item[1], item[0]) : new Option(item, item))),
    );
    if (value !== undefined) select.value = value;
  }

  // This gives the choice made among radio buttons (mc-segments).
  const chosen = (name) => document.querySelector(`input[name="${name}"]:checked`)?.value ?? "";

  return { $, study, api, pageError, el, icon, dialog, showError, confirmBox, options, chosen };
})();
