// The e-reader inbox lists the words sent from KOReader, each with its sentence.
// The sentences are read like the Clipboard, with the dictionary popup, word colours and card creator (mining.js).
// Once a card is made from a sentence, the sentence leaves the inbox.
"use strict";

const $ = (id) => document.getElementById(id);

const STORE_TAG = "miningcat-inbox-tag";

const state = {
  study: null,
  items: new Map(), // This maps an id to its item.
};

function load(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // When storage is blocked, the choice is simply not kept.
  }
}

const api = (path, body) => MiningCatMining.api(path, body);
const showError = (err) => MiningCatUI.dialog(err.title || "E-reader", err.message || String(err));

function language() {
  return $("language").value || state.study.tag;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((child) => child != null));
  return node;
}

function when(seconds) {
  return new Date(seconds * 1000).toLocaleString(UI_LOCALE, { dateStyle: "medium", timeStyle: "short" });
}

function source(item) {
  return [item.book, item.location].filter(Boolean).join(" · ");
}

// The sentence, the word looked up on the e-reader underlined (its first occurrence).
function sentenceNode(item) {
  const paragraph = el("p", { class: "mc-text fs-4 lh-lg mb-2", lang: language() });
  const at = item.sentence.indexOf(item.word);
  if (at < 0) {
    paragraph.textContent = item.sentence;
    return paragraph;
  }
  paragraph.append(
    item.sentence.slice(0, at),
    el("span", { class: "mc-inbox-word", text: item.word }),
    item.sentence.slice(at + item.word.length),
  );
  return paragraph;
}

function itemNode(item) {
  const dismiss = el(
    "button",
    {
      type: "button",
      class: "btn btn-sm btn-link link-secondary p-0 ms-auto",
      title: "Remove it without making a card",
    },
    el("i", { class: "bi bi-x-lg", "aria-hidden": "true" }),
    " Dismiss",
  );
  dismiss.addEventListener("click", () => remove(item.id));
  return el(
    "article",
    { class: "card mb-3", "data-id": String(item.id) },
    el(
      "div",
      { class: "card-body" },
      sentenceNode(item),
      el(
        "div",
        { class: "d-flex flex-wrap align-items-baseline gap-2 small text-body-secondary", "data-mc-ignore": "" },
        item.book ? el("span", {}, el("i", { class: "bi bi-book me-1", "aria-hidden": "true" }), source(item)) : null,
        el("span", { text: when(item.sent) }),
        dismiss,
      ),
    ),
  );
}

function showCount() {
  const count = state.items.size;
  $("count").textContent = count ? `${count} word${count > 1 ? "s" : ""} waiting` : "";
  $("empty").hidden = count > 0;
  MiningCatSidebar.setInboxCount(count);
}

function render() {
  MiningCatMining.hide();
  const box = $("items");
  box.replaceChildren(...[...state.items.values()].map(itemNode));
  showCount();
  MiningCatMining.colourWords(box, language(), "inbox");
}

// This adds the words sent since and drops those gone, while the sentences shown stay so an open popup keeps its sentence.
async function refresh() {
  let items;
  try {
    ({ items } = await api(`/api/inbox?language=${encodeURIComponent(state.study.id)}`));
  } catch (err) {
    showError(err);
    return;
  }
  const ids = new Set(items.map((item) => item.id));
  for (const id of [...state.items.keys()]) {
    if (ids.has(id)) continue;
    state.items.delete(id);
    const node = $("items").querySelector(`[data-id="${id}"]`);
    if (node) node.remove();
  }
  const added = items.filter((item) => !state.items.has(item.id));
  for (const item of added) {
    state.items.set(item.id, item);
    $("items").append(itemNode(item));
  }
  showCount();
  if (added.length) MiningCatMining.colourWords($("items"), language(), "inbox");
}

async function remove(id) {
  try {
    await api(`/api/inbox/${id}/delete`, {});
  } catch (err) {
    showError(err);
    return;
  }
  state.items.delete(id);
  const node = $("items").querySelector(`[data-id="${id}"]`);
  if (node) node.remove();
  showCount();
}

function itemOf(node) {
  const article = node && (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement).closest("[data-id]");
  return article ? state.items.get(Number(article.dataset.id)) : null;
}

function init() {
  state.study = JSON.parse(document.body.dataset.study || "null") || { id: "", tag: "und", tags: [] };

  // Chinese can be shown in traditional or simplified characters.
  const select = $("language");
  for (const { tag, label } of state.study.tags) select.append(new Option(label, tag));
  select.hidden = state.study.tags.length < 2;
  const saved = load(STORE_TAG);
  if (state.study.tags.some((tag) => tag.tag === saved)) select.value = saved;
  select.addEventListener("change", () => {
    store(STORE_TAG, select.value);
    render();
  });

  $("refresh").addEventListener("click", refresh);
  MiningCatMining.attach($("items"), {
    getLanguage: language,
    getSource: (node) => {
      const item = itemOf(node);
      return item && item.book ? source(item) : "E-reader";
    },
    getMode: () => "click",
    isVertical: () => false,
    // The card's sentence is all the text sent: the context chosen on the e-reader.
    blockSentence: true,
    onCard: (_card, node) => {
      const item = itemOf(node);
      if (item) remove(item.id);
    },
  });
  refresh();
}

document.addEventListener("DOMContentLoaded", init);
// Back on the page: the words sent meanwhile show up.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && state.study) refresh();
});
