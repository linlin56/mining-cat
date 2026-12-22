// On the MiningCat clipboard page, the user types or pastes a text and clicks Read to look its words up (mining.js).
// The text is kept in this browser, one per study language.
// Long texts are cut into chunks of paragraphs, so the browser lays out and colours only the ones near the screen.
"use strict";

const $ = (id) => document.getElementById(id);

const CHUNK_CHARS = 5000;
// Followed by the study language's id. The unsuffixed keys are those of before, shared by all the languages.
const STORE_TEXT = "miningcat-clipboard-text";
const STORE_CONVERT = "miningcat-clipboard-convert";
// This matches a sentence and what closes it, to cut a paragraph too long for one chunk.
const SENTENCE = /[^。！？!?.\n]*(?:[。！？!?.]+[」』）)】〉》”’"']*\s*|$)/g;

const state = {
  study: null,
  reading: false,
  // This is the language tag of the text read, which for Chinese depends on the characters it is shown in.
  tag: null,
  // Each Read gets an id, so an older conversion that comes back late is dropped.
  readId: 0,
  // The last conversion is kept, so a text read again unchanged is not sent again.
  converted: null,
  observer: null,
  saveTimer: null,
};

function load(key) {
  try {
    return localStorage.getItem(`${key}-${state.study.id}`);
  } catch {
    return null;
  }
}

function store(key, value) {
  try {
    localStorage.setItem(`${key}-${state.study.id}`, value);
  } catch {
    // When storage is full or blocked, the text is simply not kept.
  }
}

// The text of before, shared by all the languages, goes to the first language whose clipboard is opened.
function adoptSharedText() {
  try {
    const shared = localStorage.getItem(STORE_TEXT);
    if (shared === null) return;
    if (load(STORE_TEXT) === null) store(STORE_TEXT, shared);
    localStorage.removeItem(STORE_TEXT);
  } catch {
    // When storage is blocked, nothing was kept anyway.
  }
}

// A POST to the server's API: its JSON answer, or an error with its message (any answer not in JSON: its status).
async function post(url, body) {
  let res;
  try {
    res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error(translate("ui.server_unreachable_hint"));
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(MiningCatI18n.message(data.error) || `${res.status} ${res.statusText}`);
  return data;
}

function language() {
  return state.tag || state.study.tag;
}

// Mandarin and Cantonese can be read as typed or converted, unlike Taigi, which has its own "Write in" choice.
function chinese() {
  return Boolean(state.study.two_scripts);
}

// The tag of Mandarin text is zh-Hant or zh-Hans, while Cantonese has only one.
// The study's default tag is used when the script cannot be told.
function tagOf(script) {
  const suffix = { traditional: "-Hant", simplified: "-Hans" }[script];
  return (suffix && state.study.tags.find((tag) => tag.tag.endsWith(suffix))?.tag) || state.study.tag;
}

// This returns the editor's text converted to the chosen characters, with the scripts it is read and typed in (null when unknown).
// The editor's own text is left as it is.
async function readText() {
  const text = $("editor").value,
    target = $("chinese-convert").value;
  const asTyped = { text, script: null, source: null };
  if (!chinese()) return asTyped;
  if (state.converted?.from === text && state.converted.target === target) return state.converted;
  try {
    const data = await post("/api/chinese/convert", { text, target, language: state.study.id });
    state.converted = { ...data, from: text, target };
    return state.converted;
  } catch (err) {
    // Without a conversion asked, the text is read as typed, under the study's tag.
    if (target !== "none") throw err;
    return asTyped;
  }
}

// What is known of the text covers the chunks read so far, since the others are only coloured near the screen.
function showKnown() {
  const totals = { known: 0, learning: 0, new: 0, total: 0 };
  for (const section of $("text").children) {
    const analysis = MiningCatMining.analyse(section.dataset.key);
    if (!analysis) continue;
    for (const key of Object.keys(totals)) totals[key] += analysis[key];
  }
  $("known").hidden = !state.reading || !totals.total;
  if ($("known").hidden) return;
  $("known").textContent = translate("clipboard.percent_known", {
    percent: Math.round((100 * totals.known) / totals.total),
  });
  $("count").textContent = translate("clipboard.new_and_learning", { new: totals.new, learning: totals.learning });
}

function showCount() {
  $("known").hidden = true;
  const length = $("editor").value.length;
  $("count").textContent = length
    ? translate("clipboard.characters_count", { count: length.toLocaleString(UI_LOCALE), s: length > 1 ? "s" : "" })
    : "";
}

// Paragraphs of the text, those longer than a chunk cut between sentences.
function paragraphs(text) {
  const out = [];
  for (const line of text.replace(/\r\n?/g, "\n").split("\n")) {
    if (!line.trim()) continue;
    if (line.length <= CHUNK_CHARS) {
      out.push(line);
      continue;
    }
    let part = "";
    for (const sentence of line.match(SENTENCE) || [line]) {
      if (part && part.length + sentence.length > CHUNK_CHARS) {
        out.push(part);
        part = "";
      }
      part += sentence;
    }
    if (part) out.push(part);
  }
  return out;
}

function chunks(text) {
  const sections = [];
  let section = null,
    size = 0;
  for (const paragraph of paragraphs(text)) {
    if (!section || size + paragraph.length > CHUNK_CHARS) {
      section = Object.assign(document.createElement("section"), { className: "mc-clip-chunk" });
      section.dataset.key = `clip-${sections.length}`;
      sections.push(section);
      size = 0;
    }
    section.append(Object.assign(document.createElement("p"), { textContent: paragraph }));
    size += paragraph.length;
  }
  return sections;
}

async function read() {
  const id = ++state.readId;
  let shown;
  try {
    shown = await readText();
  } catch (err) {
    if (id !== state.readId) return;
    MiningCatUI.dialog(
      translate("inbox.characters"),
      translate("clipboard.text_cant_be_converted", { error: err.message }),
    );
    shown = { text: $("editor").value, script: null, source: null };
  }
  if (id !== state.readId || !state.reading) return; // An older Read that comes back late is dropped, since the newer one is shown.
  state.tag = tagOf(shown.script);
  if (chinese()) $("editor").lang = tagOf(shown.source); // The glyphs follow the script of the typed text.
  const text = $("text");
  text.lang = language();
  text.replaceChildren(...chunks(shown.text));
  state.observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        state.observer.unobserve(entry.target);
        MiningCatMining.colourWords(entry.target, language(), entry.target.dataset.key);
      }
    },
    { rootMargin: "1500px 0px" },
  );
  for (const section of text.children) state.observer.observe(section);
}

function edit() {
  state.readId++;
  if (state.observer) state.observer.disconnect();
  state.observer = null;
  MiningCatMining.hide();
  MiningCatMining.clearColours();
  $("text").replaceChildren();
}

const modes = () => document.querySelectorAll("[name=clip-mode]");

function showMode() {
  for (const mode of modes()) mode.checked = (mode.value === "read") === state.reading;
}

function setText(text) {
  $("editor").value = text;
  store(STORE_TEXT, text);
  showCount();
}

// The browser may refuse to give the text copied, and the user then pastes it themselves.
async function pasteText() {
  let text;
  try {
    text = await navigator.clipboard.readText();
  } catch {
    setReading(false);
    MiningCatUI.toast(translate("clipboard.browser_no_clipboard"), "info");
    return;
  }
  if (!text.trim()) {
    MiningCatUI.toast(translate("clipboard.no_text_to_paste"), "info");
    return;
  }
  if (state.reading) edit();
  setText(text);
  setReading(true);
}

function setReading(reading) {
  if (reading && !$("editor").value.trim()) {
    showMode();
    $("editor").focus();
    return;
  }
  state.reading = reading;
  $("editor").hidden = reading;
  $("text").hidden = !reading;
  showMode();
  showCount();
  if (reading) read();
  else {
    edit();
    $("editor").focus();
  }
  window.scrollTo(0, 0);
}

function init() {
  state.study = JSON.parse(document.body.dataset.study || "null") || { id: "und", tag: "und", tags: [] };
  adoptSharedText();

  // Chinese is read as typed, or converted to traditional or simplified characters.
  const select = $("chinese-convert");
  select.hidden = !chinese();
  const saved = load(STORE_CONVERT);
  if ([...select.options].some((option) => option.value === saved)) select.value = saved;
  $("editor").lang = state.study.tag; // The tag picks the fonts, such as those for Taigi's romanizations.
  select.addEventListener("change", () => {
    store(STORE_CONVERT, select.value);
    if (state.reading) {
      edit();
      read();
    }
  });

  // Taigi text may be in Hanji, Tâi-lô, POJ or any mix of them.
  const convert = $("taigi-convert");
  convert.hidden = state.study.id !== "nan";
  convert.addEventListener("change", async () => {
    const target = convert.value;
    convert.value = "";
    if (!target || !$("editor").value.trim()) return;
    convert.disabled = true;
    try {
      const data = await post("/api/taigi/convert", { text: $("editor").value, target });
      setText(data.text);
      if (state.reading) {
        edit();
        read();
      }
    } catch (err) {
      MiningCatUI.dialog(
        translate("clipboard.write_in"),
        translate("clipboard.text_cant_be_converted", { error: err.message }),
      );
    } finally {
      convert.disabled = false;
    }
  });

  const editor = $("editor");
  editor.value = load(STORE_TEXT) || "";
  showCount();
  editor.addEventListener("input", () => {
    showCount();
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(() => store(STORE_TEXT, editor.value), 400);
  });
  for (const mode of modes()) mode.addEventListener("change", () => setReading(mode.value === "read"));
  $("paste").addEventListener("click", pasteText);
  $("clear").addEventListener("click", () => {
    setText("");
    setReading(false);
  });
  MiningCatMining.onAnalysis(showKnown);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      setReading(!state.reading);
    }
  });

  MiningCatMining.attach($("text"), {
    getLanguage: language,
    getSource: () => translate("nav.clipboard"),
    getMode: () => "click",
    isVertical: () => false,
  });
  editor.focus();
}

document.addEventListener("DOMContentLoaded", init);
