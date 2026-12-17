// MiningCat Next words page: the most frequent words of the frequency lists not studied yet (api/frequency/next).
"use strict";

const $ = (id) => document.getElementById(id);
const STUDY = document.body.dataset.study;
let loads = 0; // Each load gets a number, so an older one that answers later is ignored.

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

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) if (child !== null && child !== undefined && child !== false) node.append(child);
  return node;
}

const icon = (name) => el("i", { class: `bi bi-${name}`, "aria-hidden": "true" });
const showError = (err) => MiningCatUI.dialog(err.title || "Error", err.message || String(err));
const message = (text) => el("tr", {}, el("td", { colspan: "6", class: "text-body-secondary text-center py-4", text }));

async function setStatus(word, status, buttons) {
  for (const button of buttons) button.disabled = true;
  try {
    await api("/api/words/status", { language: STUDY, expression: word.expression, reading: "", status });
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
    el("td", { class: "fs-5", lang: STUDY, text: word.expression }),
    el("td", { class: "text-nowrap", text: word.reading || "-" }),
    el("td", { class: "small", text: word.meaning || "-" }),
    el(
      "td",
      { class: "text-end text-nowrap" },
      el(
        "div",
        { class: "d-inline-flex gap-3" },
        button("known", "Mark known", "check2-circle"),
        button("ignored", "Ignore", "eye-slash"),
      ),
    ),
  );
}

async function load() {
  const body = $("next-words");
  const current = ++loads;
  let data;
  try {
    data = await api(`/api/frequency/next?language=${encodeURIComponent(STUDY)}`);
  } catch (err) {
    if (current !== loads) return;
    body.replaceChildren(message("Couldn't load the words."));
    showError(err);
    return;
  }
  if (current !== loads) return;
  const { frontier, words } = data;
  if (!frontier) {
    $("next-summary").textContent = "";
    body.replaceChildren(message("No frequency list used: import or tick one in Settings › Dictionaries."));
    return;
  }
  const several = frontier.dictionaries.length > 1;
  $("next-summary").textContent =
    `${several ? "Lists" : "List"}: ${frontier.title} · you know ${frontier.known.toLocaleString(UI_LOCALE)} ` +
    `of its ${frontier.words.toLocaleString(UI_LOCALE)} words.`;
  body.replaceChildren(...(words.length ? words.map(row) : [message("You have every word of these lists.")]));
}

if (STUDY) load();
else $("next-words").replaceChildren(message("Choose the language you study on the home page first."));
