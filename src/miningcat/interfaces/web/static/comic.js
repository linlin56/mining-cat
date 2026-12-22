"use strict";

// This page shows the pages of a comic with the OCR text (application/library/comics/) drawn over each speech bubble, in the style of mokuro.
// Clicking a word looks it up (mining.js), with the sentence around it as the card's sentence and the page as its picture.

const $ = (id) => document.getElementById(id);
const spreadEl = $("spread");
const stageEl = $("stage");
const scrollerEl = $("scroller");

// The language studied (see application/study_language.py): {id, name, tag, tags: [{tag, label}]}.
const STUDY = JSON.parse(document.body.dataset.study || "null");
const COMIC_ID = location.pathname.match(/^\/reader\/comic\/([0-9a-f]{16})/)[1];
const NO_SPACE = /^(ja|zh|yue|nan)/;
const PICTURE_MAX_WIDTH = 1280;
const SAVE_DELAY_MS = 800;
const PREFETCH_VIEWS = 2;
const TEXT_MODES = ["hover", "boxes", "always"];
const TEXT_LABEL_KEYS = { hover: "comic.text_hover", boxes: "comic.text_boxes", always: "comic.text_always" };
const ZOOM_MAX = 5;
const ZOOM_STEP = 1.25;
const DRAG_THRESHOLD_PX = 4;

const state = {
  comic: null,
  prefs: {},
  settings: null,
  views: [], // These are the pages shown together, such as [[1], [2, 3], ...].
  view: 0,
  texts: new Map(), // This maps a page number to the promise of its text blocks.
  queue: Promise.resolve(), // OCR runs one request at a time, so the pages shown come before the prefetched ones.
  saveTimer: null,
  osdTimer: null,
  wheelUntil: 0,
  zoom: 1, // A zoom of 1 fits the pages to the stage.
  selection: [], // These are the bubbles selected for the next card, as [{page, index, text}] in reading order.
  token: 0,
};

// This section handles helpers.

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
      new Error(MiningCatI18n.message(data.error) || translate("comic.request_failed", { status: res.status })),
      {
        title: data.title || translate("common.error"),
      },
    );
  return data;
}

const showError = (err) => MiningCatUI.dialog(err.title || translate("common.error"), err.message || String(err));

// The reader's theme (light, sepia, dark, or the system's).
function applyTheme() {
  MiningCatTheme.set(state.theme);
}

function osd(text) {
  const box = $("osd");
  box.textContent = text;
  box.classList.add("show");
  clearTimeout(state.osdTimer);
  state.osdTimer = setTimeout(() => box.classList.remove("show"), 1400);
}

const pageCount = () => state.comic.pages.length;
const pageInfo = (page) => state.comic.pages[page - 1];
const pageUrl = (page) => `/reader/api/comics/${COMIC_ID}/pages/${page}`;
const effectiveLanguage = () => state.prefs.language || STUDY.tag;

function rightToLeft() {
  if (state.prefs.direction) return state.prefs.direction === "rtl";
  return NO_SPACE.test(effectiveLanguage());
}

// This section handles spreads.

function twoPages() {
  const spread = state.settings.spread;
  if (spread !== "auto") return spread === "double";
  const stage = stageEl;
  return stage.clientWidth > stage.clientHeight * 1.1;
}

// A wide page (a double page scanned as one) always stands alone, and so does the cover when "cover alone" is on.
// This way, facing pages match the printed book.
function buildViews() {
  const views = [];
  const double = twoPages();
  const wide = (page) => pageInfo(page).width > pageInfo(page).height;
  for (let page = 1; page <= pageCount(); ) {
    const alone =
      !double || wide(page) || (page === 1 && state.settings.first_single) || page === pageCount() || wide(page + 1);
    views.push(alone ? [page] : [page, page + 1]);
    page += alone ? 1 : 2;
  }
  return views;
}

const viewOf = (page) =>
  Math.max(
    0,
    state.views.findIndex((view) => view.includes(page)),
  );

function relayout() {
  const page = state.views.length ? state.views[state.view][0] : state.progressPage || 1;
  state.views = buildViews();
  state.view = viewOf(page);
  render();
}

// This section handles pages.

function render() {
  const token = ++state.token;
  const pages = state.views[state.view];
  const spread = spreadEl;
  spread.classList.toggle("rtl", rightToLeft());
  spread.replaceChildren(
    ...pages.map((page) => {
      const box = document.createElement("div");
      box.className = "comic-page";
      box.dataset.page = String(page);
      const img = document.createElement("img");
      img.src = pageUrl(page);
      img.alt = `${translate("comic.page")} ${page}`;
      img.draggable = false;
      const layer = document.createElement("div");
      layer.className = "ocr-layer";
      box.append(img, layer);
      return box;
    }),
  );
  sizePages();
  scrollToStart();
  syncTextMode();
  updateBar();
  scheduleSave();
  if (window.MiningCatMining) {
    MiningCatMining.hide();
    MiningCatMining.clearColours("comic");
  }
  Promise.all(pages.map((page) => showText(page, token))).then(() => {
    if (token === state.token) colourText();
  });
  prefetch();
}

// The pages fill the stage, side by side, at the same height (times the zoom).
function sizePages() {
  const boxes = [...spreadEl.children];
  if (!boxes.length) return;
  const stage = stageEl;
  const ratios = boxes.map((box) => {
    const info = pageInfo(Number(box.dataset.page));
    return info.width / info.height;
  });
  const fit = Math.max(
    50,
    Math.min(stage.clientHeight - 8, (stage.clientWidth - 8) / ratios.reduce((sum, ratio) => sum + ratio, 0)),
  );
  const height = fit * state.zoom;
  boxes.forEach((box, index) => {
    box.style.height = `${Math.floor(height)}px`;
    box.style.width = `${Math.floor(height * ratios[index])}px`;
  });
  for (const box of boxes) fitLines(box);
}

function showPosition(pages) {
  $("page-count").textContent = translate("comic.position", {
    label: pages.length > 1 ? translate("comic.pages") : translate("comic.page"),
    pages: pages.join(translate("comic.and")),
    total: pageCount(),
  });
  $("percent-info").textContent = MiningCatI18n.percent(pages.at(-1) / pageCount());
}

function updateBar() {
  const pages = state.views[state.view];
  showPosition(pages);
  const slider = $("page-slider");
  slider.max = String(pageCount());
  slider.value = String(pages[0]);
  // The slider runs in the reading direction.
  slider.style.direction = rightToLeft() ? "rtl" : "ltr";
}

function go(view) {
  const target = Math.max(0, Math.min(state.views.length - 1, view));
  if (target === state.view) {
    osd(view < 0 ? translate("comic.first_page") : translate("comic.last_page"));
    return;
  }
  state.view = target;
  render();
}

const next = () => go(state.view + 1);
const previous = () => go(state.view - 1);
// The left and right of the screen, whatever the reading direction.
const turnLeft = () => (rightToLeft() ? next() : previous());
const turnRight = () => (rightToLeft() ? previous() : next());

function scheduleSave() {
  clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(saveProgress, SAVE_DELAY_MS);
}

function saveProgress() {
  clearTimeout(state.saveTimer);
  if (!state.views.length) return;
  const pages = state.views[state.view];
  fetch(`/reader/api/comics/${COMIC_ID}/progress`, {
    method: "POST",
    keepalive: true,
    headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
    body: JSON.stringify({ page: state.view === state.views.length - 1 ? pages[pages.length - 1] : pages[0] }),
  }).catch(() => {});
}

// This section handles zoom.

const zoomed = () => state.zoom > 1;

// Zooms to `level`, the point (clientX, clientY) of the pages staying where it is (by default: the middle of the stage).
function setZoom(level, clientX, clientY) {
  const zoom = Math.max(1, Math.min(ZOOM_MAX, level));
  if (Math.abs(zoom - state.zoom) < 0.001) return;
  const scroller = scrollerEl,
    spread = spreadEl;
  if (clientX === undefined) {
    const rect = scroller.getBoundingClientRect();
    clientX = rect.left + rect.width / 2;
    clientY = rect.top + rect.height / 2;
  }
  const before = spread.getBoundingClientRect();
  const fx = (clientX - before.left) / before.width,
    fy = (clientY - before.top) / before.height;
  state.zoom = zoom;
  sizePages();
  scroller.classList.toggle("zoomed", zoomed());
  $("zoom-out-btn").disabled = !zoomed();
  $("zoom-in-btn").disabled = state.zoom >= ZOOM_MAX;
  const after = spread.getBoundingClientRect();
  scroller.scrollLeft += after.left + fx * after.width - clientX;
  scroller.scrollTop += after.top + fy * after.height - clientY;
}

function zoomBy(factor, clientX, clientY) {
  setZoom(state.zoom * factor, clientX, clientY);
  osd(zoomed() ? MiningCatI18n.percent(state.zoom) : translate("comic.fit_to_screen"));
}

// A page turned zoomed in is shown from its top, on the side it's read from.
function scrollToStart() {
  const scroller = scrollerEl;
  scroller.scrollTop = 0;
  scroller.scrollLeft = rightToLeft() ? scroller.scrollWidth : 0;
}

// Pinching (Ctrl + wheel or Safari's gesture events on a trackpad, two fingers on a touch screen) and Ctrl or ⌘ + wheel zoom the pages.
// A zoomed page can be dragged with the mouse, while a finger scrolls it.
function wireZoom() {
  const scroller = scrollerEl;
  $("zoom-in-btn").addEventListener("click", () => zoomBy(ZOOM_STEP));
  $("zoom-out-btn").addEventListener("click", () => zoomBy(1 / ZOOM_STEP));
  stageEl.addEventListener(
    "wheel",
    (event) => {
      if (event.ctrlKey || event.metaKey) {
        event.preventDefault(); // This prevents the browser's own zoom.
        setZoom(state.zoom * Math.exp(-event.deltaY * (event.deltaMode ? 0.05 : 0.01)), event.clientX, event.clientY);
        return;
      }
      if (zoomed() || Math.abs(event.deltaY) < 20 || Date.now() < state.wheelUntil) return; // When zoomed in, the wheel scrolls instead of turning the page.
      state.wheelUntil = Date.now() + 350;
      if (event.deltaY > 0) next();
      else previous();
    },
    { passive: false },
  );

  let pinch = null;
  const spanOf = (touches) =>
    Math.hypot(touches[0].clientX - touches[1].clientX, touches[0].clientY - touches[1].clientY);
  const middleOf = (touches) => [
    (touches[0].clientX + touches[1].clientX) / 2,
    (touches[0].clientY + touches[1].clientY) / 2,
  ];
  scroller.addEventListener(
    "touchstart",
    (event) => {
      if (event.touches.length === 2) pinch = { span: spanOf(event.touches), zoom: state.zoom };
    },
    { passive: true },
  );
  scroller.addEventListener(
    "touchmove",
    (event) => {
      if (!pinch || event.touches.length !== 2) return;
      event.preventDefault();
      setZoom((pinch.zoom * spanOf(event.touches)) / pinch.span, ...middleOf(event.touches));
    },
    { passive: false },
  );
  scroller.addEventListener("touchend", (event) => {
    if (event.touches.length < 2) pinch = null;
  });
  scroller.addEventListener("touchcancel", () => {
    pinch = null;
  });
  // Safari on a macOS trackpad sends its own gesture events, while touch screens use the touches above.
  let gestureZoom = 1;
  document.addEventListener("gesturestart", (event) => {
    event.preventDefault();
    gestureZoom = state.zoom;
  });
  document.addEventListener("gesturechange", (event) => {
    event.preventDefault();
    if (!pinch) setZoom(gestureZoom * event.scale, event.clientX, event.clientY);
  });

  let drag = null;
  scroller.addEventListener("pointerdown", (event) => {
    if (!zoomed() || event.pointerType !== "mouse" || event.button !== 0 || event.target.closest(".cb, .page-status"))
      return;
    drag = { x: event.clientX, y: event.clientY, left: scroller.scrollLeft, top: scroller.scrollTop, moved: false };
  });
  window.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const dx = event.clientX - drag.x,
      dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < DRAG_THRESHOLD_PX) return;
    drag.moved = true;
    scroller.classList.add("panning");
    scroller.scrollLeft = drag.left - dx;
    scroller.scrollTop = drag.top - dy;
  });
  window.addEventListener("pointerup", () => {
    if (drag && drag.moved) state.dragged = true; // The click that ends a drag must not turn the page.
    drag = null;
    scroller.classList.remove("panning");
  });
}

// This section handles text read on the pages.

function fetchText(page, again = false) {
  if (!again && state.texts.has(page)) return state.texts.get(page);
  const run = () => api(`/reader/api/comics/${COMIC_ID}/pages/${page}/text${again ? "?again=1" : ""}`);
  const promise = state.queue.then(run, run);
  state.queue = promise.catch(() => {});
  state.texts.set(page, promise);
  promise.catch(() => state.texts.delete(page)); // A failed page is fetched again the next time it is shown.
  return promise;
}

// The text of the next pages is read while this one is looked at, and their pictures loaded.
function prefetch() {
  for (let view = state.view + 1; view <= Math.min(state.views.length - 1, state.view + PREFETCH_VIEWS); view++) {
    for (const page of state.views[view]) {
      fetchText(page).catch(() => {});
      new Image().src = pageUrl(page);
    }
  }
}

function pageBox(page) {
  return spreadEl.querySelector(`.comic-page[data-page="${page}"]`);
}

function setStatus(box, text, isError = false, retry = null) {
  let status = box.querySelector(".page-status");
  if (!text) {
    status?.remove();
    return;
  }
  if (!status) {
    status = document.createElement("div");
    status.dataset.mcIgnore = "";
    box.append(status);
  }
  status.className =
    "page-status position-absolute bottom-0 start-50 translate-middle-x mb-2 z-1 badge fw-normal " +
    (isError ? "text-bg-danger text-wrap mw-100" : "text-bg-dark pe-none");
  status.textContent = text;
  if (retry) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-sm btn-light ms-2 py-0";
    btn.textContent = translate("common.try_again");
    btn.addEventListener("click", retry);
    status.append(btn);
  }
}

async function showText(page, token, again = false) {
  const box = pageBox(page);
  if (!box) return;
  const known = state.texts.has(page) && !again;
  const timer = known ? null : setTimeout(() => setStatus(box, translate("comic.reading_text")), 250);
  try {
    const data = await fetchText(page, again);
    if (token !== state.token) return;
    setStatus(box, data.blocks.length ? "" : translate("comic.no_text_on_page"));
    if (!data.blocks.length) setTimeout(() => setStatus(box, ""), 1800);
    renderBlocks(box, data.blocks);
  } catch (err) {
    if (token !== state.token) return;
    setStatus(box, err.message, true, () => {
      setStatus(box, "");
      showText(page, state.token).then(colourText);
    });
  } finally {
    clearTimeout(timer);
  }
}

// Each block (speech bubble, paragraph) is a <div>, so a lookup finds its sentence in it (mining.js).
// Each line is a <span> placed where it was read and cut into its sentence pieces.
// In languages written with spaces, a hidden space separates the lines.
function renderBlocks(box, blocks) {
  const layer = box.querySelector(".ocr-layer");
  const spaced = !NO_SPACE.test(effectiveLanguage());
  const pct = (fraction) => `${(fraction * 100).toFixed(3)}%`;
  layer.replaceChildren(
    ...blocks.map((block, index) => {
      const [bx, by, bw, bh] = block.box;
      const div = document.createElement("div");
      div.className = `cb${block.vertical ? " vertical" : ""}`;
      const sep = spaced ? " " : "";
      const text = block.lines.map((line) => line.text).join(sep);
      const sentences = sentenceOfChars(text);
      div.dataset.index = String(index);
      div.dataset.text = text;
      let offset = 0;
      div.lang = effectiveLanguage();
      Object.assign(div.style, { left: pct(bx), top: pct(by), width: pct(bw), height: pct(bh) });
      block.lines.forEach((line, index) => {
        const [lx, ly, lw, lh] = line.box;
        const span = document.createElement("span");
        span.className = "cl";
        appendSentencePieces(span, line.text, sentences, offset);
        offset += line.text.length + sep.length;
        span.dataset.box = JSON.stringify([(lx - bx) / bw, (ly - by) / bh, lw / bw, lh / bh]);
        Object.assign(span.style, {
          left: pct((lx - bx) / bw),
          top: pct((ly - by) / bh),
          width: pct(lw / bw),
          height: pct(lh / bh),
        });
        if (spaced && index) {
          const sep = document.createElement("span");
          sep.className = "sep";
          sep.textContent = " ";
          div.append(sep);
        }
        div.append(span);
      });
      div.append(selectButton());
      return div;
    }),
  );
  fitLines(box);
  renderSelection();
}

function fitLines(box) {
  MiningCatOcrLayer.fitLines(box, NO_SPACE.test(effectiveLanguage()));
}

function syncTextMode() {
  const mode = state.settings.text;
  spreadEl.classList.remove(...TEXT_MODES.map((item) => `mode-${item}`));
  spreadEl.classList.add(`mode-${mode}`);
}

// This colours the words of the shown pages by status unless the settings turn it off.
// The statuses are read anyway, since they give the comprehension and the recommended sentences.
function colourText() {
  if (!window.MiningCatMining) return;
  MiningCatMining.colourWords(spreadEl, effectiveLanguage(), "comic", { paint: state.settings.colors !== "off" });
}

// This section handles comprehension & recommended sentences.

const percentText = (percent) =>
  percent === null || percent === undefined
    ? ""
    : translate("comic.percent_known", { percent: percent >= 99.95 ? 100 : MiningCatI18n.decimal(percent, 1) });

// Recomputed whenever the words of the pages shown or their statuses change (a card made, a word marked known...).
function showComprehension(key) {
  if (key !== "comic") return;
  const analysis = MiningCatMining.analyse("comic");
  const recommended = analysis ? analysis.units.filter((unit) => unit.recommended) : [];
  state.recommended = recommended;
  $("comp-info").textContent =
    analysis && analysis.total
      ? `${percentText(analysis.percent)}${recommended.length ? ` · ${recommended.length} i+1` : ""}`
      : "";
  paintRecommended();
  const rarer = analysis ? analysis.units.filter((unit) => unit.i1 && !unit.recommended).length : 0;
  $("i1-summary").textContent =
    !analysis || !analysis.total
      ? translate("comic.no_dictionary_words")
      : `${percentText(analysis.percent)} · ` +
        translate("comic.learning_new_on_pages", { learning: analysis.learning, new: analysis.new }) +
        " · " +
        translate("comic.recommended_sentences_count", {
          count: recommended.length,
          s: recommended.length === 1 ? "" : "s",
        }) +
        (analysis.frequency
          ? " " +
            translate("comic.only_words_up_to", {
              limit: analysis.frequency.limit.toLocaleString(UI_LOCALE),
              title: analysis.frequency.title,
              known: analysis.frequency.known.toLocaleString(UI_LOCALE),
            }) +
            (rarer
              ? translate(rarer === 1 ? "comic.other_sentence_rarer" : "comic.other_sentences_rarer", { count: rarer })
              : "") +
            "."
          : " " + translate("comic.import_frequency_list"));
  $("i1-list").replaceChildren(
    ...recommended.map((unit) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "list-group-item list-group-item-action px-2";
      button.lang = effectiveLanguage();
      const before = document.createRange();
      before.setStart(unit.range.startContainer, unit.range.startOffset);
      before.setEnd(unit.targetRange.startContainer, unit.targetRange.startOffset);
      const after = document.createRange();
      after.setStart(unit.targetRange.endContainer, unit.targetRange.endOffset);
      after.setEnd(unit.range.endContainer, unit.range.endOffset);
      const word = document.createElement("strong");
      word.className = "text-primary-emphasis";
      word.textContent = unit.targetRange.toString();
      button.append(before.toString().trimStart(), word, after.toString().trimEnd());
      button.addEventListener("click", () => {
        togglePanel(false, "i1-panel");
        const piece = (unit.range.startContainer.parentElement || unit.range.startContainer).closest(".cs");
        if (piece) lightSentence(piece);
        flashRange(unit.range);
      });
      return button;
    }),
  );
}

function paintRecommended() {
  if (!window.CSS || !CSS.highlights || !window.Highlight) return;
  const ranges = state.settings.i1 !== false && state.recommended ? state.recommended.map((unit) => unit.range) : [];
  CSS.highlights.set("mc-i1", new Highlight(...ranges));
}

// The sentence shown for a moment, as if hovered: the text of the pages is otherwise hidden.
function flashRange(range) {
  if (!window.CSS || !CSS.highlights || !window.Highlight) return;
  const block = (range.startContainer.parentElement || range.startContainer).closest(".cb");
  if (block) block.classList.add("flash");
  CSS.highlights.set("mc-i1-focus", new Highlight(range));
  clearTimeout(state.flashTimer);
  state.flashTimer = setTimeout(() => {
    CSS.highlights.delete("mc-i1-focus");
    if (block) block.classList.remove("flash");
    if (block && !block.matches(":hover") && block !== lookedUp) unlight(block);
  }, 1800);
}

async function readAgain() {
  const token = state.token;
  state.selection = [];
  for (const page of state.views[state.view]) {
    state.texts.delete(page);
    await showText(page, token, true);
  }
  colourText();
}

// This section handles mining.

// This cuts each block's text the way mining.js cuts the card's sentence (sentenceSpans), after 。！？!?… and a "." before a space.
// It returns the sentence of each character, with the lines joined by a space in languages written with spaces.
function sentenceOfChars(text) {
  const spans = window.MiningCatMining ? MiningCatMining.sentenceSpans(text) : [[0, text.length]];
  const of = new Array(text.length).fill(0);
  let spanIndex = 0;
  for (let index = 0; index < text.length; index++) {
    while (spanIndex < spans.length - 1 && index >= spans[spanIndex + 1][0]) spanIndex++;
    of[index] = spanIndex;
  }
  return of;
}

// This writes a line as one <span class="cs"> per sentence piece, where data-s is the sentence's number in the block.
// The `offset` argument says where the line starts in the block's text, since a sentence may go on to the next line.
function appendSentencePieces(span, text, sentences, offset) {
  let start = 0;
  for (let index = 1; index <= text.length; index++) {
    if (index < text.length && sentences[offset + index] === sentences[offset + start]) continue;
    const part = document.createElement("span");
    part.className = "cs";
    part.dataset.s = sentences[offset + start];
    part.textContent = text.slice(start, index);
    span.append(part);
    start = index;
  }
}

function unlight(block) {
  for (const part of block.querySelectorAll(".cs.lit")) part.classList.remove("lit");
}

// Lights the sentence of the piece under the mouse, in all the lines it spans.
function lightSentence(piece) {
  const block = piece.closest(".cb");
  for (const part of block.querySelectorAll(".cs")) part.classList.toggle("lit", part.dataset.s === piece.dataset.s);
}

let lookedUp = null; // The bubble looked up stays shown while its popup is open.

function markLookedUp(block) {
  if (lookedUp && lookedUp !== block) {
    lookedUp.classList.remove("active");
    if (!lookedUp.matches(":hover")) unlight(lookedUp);
  }
  lookedUp = block;
  if (block) block.classList.add("active");
}

function blockOf(node) {
  const el = node && (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement);
  return el ? el.closest(".cb") : null;
}

// The card's picture: the page the bubble is on, at most PICTURE_MAX_WIDTH wide.
function getImage(node) {
  const box = blockOf(node)?.closest(".comic-page") || spreadEl.firstElementChild;
  const img = box && box.querySelector("img");
  if (!img || !img.naturalWidth) return null;
  const scale = Math.min(1, PICTURE_MAX_WIDTH / img.naturalWidth);
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(img.naturalWidth * scale);
  canvas.height = Math.round(img.naturalHeight * scale);
  canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
  const webp = canvas.toDataURL("image/webp", 0.85);
  if (webp.startsWith("data:image/webp")) return { data: webp, name: "page.webp" };
  return { data: canvas.toDataURL("image/jpeg", 0.85), name: "page.jpg" };
}

function getSource(node) {
  const block = blockOf(node);
  const box = block?.closest(".comic-page");
  const page = box ? box.dataset.page : state.views[state.view][0];
  const pages = block && inSelection(block) ? [...new Set(state.selection.map((block) => block.page))] : [];
  return `${state.comic.title} (p. ${pages.length > 1 ? `${pages[0]}–${pages[pages.length - 1]}` : page})`;
}

// This section handles bubbles selected for a card.

// A sentence split across bubbles is read as one: the user selects them with the button at their corner, then looks up a word.
// The card's sentence then goes on from one bubble to the next.
const bubbleOf = (block) => ({
  page: Number(block.closest(".comic-page").dataset.page),
  index: Number(block.dataset.index),
  text: block.dataset.text,
});
const selectedAt = (block) => {
  const bubble = bubbleOf(block);
  return state.selection.findIndex((selected) => selected.page === bubble.page && selected.index === bubble.index);
};
const inSelection = (block) => selectedAt(block) >= 0;

function selectButton() {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "cb-select";
  button.dataset.mcIgnore = "";
  const icon = document.createElement("i");
  icon.className = "bi";
  icon.setAttribute("aria-hidden", "true");
  button.append(icon);
  // A press on the button is neither a lookup nor a page turn.
  button.addEventListener("pointerdown", (event) => event.stopPropagation());
  button.addEventListener("click", (event) => {
    event.stopPropagation();
    toggleSelect(button.closest(".cb"));
  });
  return button;
}

function toggleSelect(block) {
  const at = selectedAt(block);
  if (at >= 0) state.selection.splice(at, 1);
  else state.selection.push(bubbleOf(block));
  state.selection.sort((left, right) => left.page - right.page || left.index - right.index);
  renderSelection();
}

function clearSelection() {
  if (!state.selection.length) return;
  state.selection = [];
  renderSelection();
}

function renderSelection() {
  for (const block of spreadEl.querySelectorAll(".cb")) {
    const on = inSelection(block);
    block.classList.toggle("selected", on);
    const button = block.querySelector(".cb-select");
    button.querySelector("i").className = `bi ${on ? "bi-check-circle-fill" : "bi-plus-circle-fill"}`;
    button.title = on ? translate("comic.take_bubble_out") : translate("comic.select_bubble");
    button.setAttribute("aria-label", button.title);
  }
  const count = state.selection.length;
  $("bubble-selection").hidden = !count;
  const pages = [...new Set(state.selection.map((block) => block.page))];
  $("bubble-selection-text").textContent =
    translate("comic.bubbles_for_next_card", { count, s: count > 1 ? "s" : "" }) +
    (pages.length ? ` · p. ${pages.length > 1 ? `${pages[0]}–${pages[pages.length - 1]}` : pages[0]}` : "");
}

// A lookup in a selected bubble uses the text of all selected bubbles as the card's sentence.
// This matters because a bubble that goes on in the next one often ends with …, which would cut the sentence.
function expandSentence(node, sentence) {
  const block = blockOf(node);
  const at = block ? selectedAt(block) : -1;
  if (at < 0 || state.selection.length < 2) return sentence;
  const own = block.dataset.text;
  // The word is located in the sentence of the piece clicked (data-s), since the same words may appear elsewhere too.
  const piece = sentence.before + sentence.word + sentence.after;
  const span = window.MiningCatMining && MiningCatMining.sentenceSpans(own)[Number(node.parentElement.dataset.s)];
  let from = own.indexOf(piece, span ? span[0] : 0);
  if (from < 0) from = own.indexOf(piece);
  const start = from + sentence.before.length,
    end = start + sentence.word.length;
  const sep = NO_SPACE.test(effectiveLanguage()) ? "" : " ";
  const before =
    state.selection
      .slice(0, at)
      .map((block) => block.text + sep)
      .join("") + (from < 0 ? sentence.before : own.slice(0, start));
  const after =
    (from < 0 ? sentence.after : own.slice(end)) +
    state.selection
      .slice(at + 1)
      .map((block) => sep + block.text)
      .join("");
  return { text: `${before}${sentence.word}${after}`, before, word: sentence.word, after };
}

// This section handles settings.

function syncSettingsForm() {
  const settings = state.settings;
  for (const [id, value] of [
    ["set-spread", settings.spread],
    ["set-text", settings.text],
  ]) {
    for (const button of $(id).children) {
      button.setAttribute("aria-pressed", String(button.dataset.value === value));
      button.classList.toggle("active", button.dataset.value === value);
    }
  }
  $("set-first-single").checked = settings.first_single;
  $("set-colors").value = settings.colors;
  $("set-i1").checked = settings.i1 !== false;
}

function syncComicSettings() {
  $("set-language").replaceChildren(
    new Option(translate("comic.automatic_name", { name: STUDY.tags[0] ? STUDY.tags[0].label : STUDY.name }), ""),
    ...STUDY.tags.map((tag) => new Option(tag.label, tag.tag)),
  );
  const lang = state.prefs.language || "";
  if (lang && !STUDY.tags.some((tag) => tag.tag === lang)) $("set-language").append(new Option(lang, lang));
  $("set-language").value = lang;
  $("language-setting").hidden = STUDY.tags.length <= 1;
  $("set-direction").value = state.prefs.direction || "";
}

async function saveSettings(changes) {
  Object.assign(state.settings, changes);
  syncSettingsForm();
  try {
    state.settings = await api("/reader/api/comic-settings", changes);
  } catch (err) {
    showError(err);
  }
  syncSettingsForm();
}

async function savePrefs(changes) {
  try {
    state.prefs = await api(`/reader/api/comics/${COMIC_ID}/prefs`, changes);
  } catch (err) {
    showError(err);
  }
  syncComicSettings();
}

function cycleText() {
  const mode = TEXT_MODES[(TEXT_MODES.indexOf(state.settings.text) + 1) % TEXT_MODES.length];
  saveSettings({ text: mode });
  syncTextMode();
  osd(translate(TEXT_LABEL_KEYS[mode]));
}

// The side panels (Bootstrap offcanvases): the settings, or the recommended sentences; one at a time.
function togglePanel(force, id = "settings-panel") {
  const open = force !== undefined ? force : !$(id).classList.contains("show");
  for (const panel of document.querySelectorAll(".offcanvas.show")) {
    if (panel.id !== id) bootstrap.Offcanvas.getOrCreateInstance(panel).hide();
  }
  const panel = bootstrap.Offcanvas.getOrCreateInstance($(id));
  if (open) panel.show();
  else panel.hide();
}

const closePanels = () => {
  for (const panel of document.querySelectorAll(".offcanvas.show"))
    bootstrap.Offcanvas.getOrCreateInstance(panel).hide();
};

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else document.documentElement.requestFullscreen().catch(() => {});
}

function wireSettings() {
  $("settings-btn").addEventListener("click", () => togglePanel());
  $("i1-btn").addEventListener("click", () => togglePanel(undefined, "i1-panel"));
  $("text-btn").addEventListener("click", cycleText);
  $("fullscreen-btn").addEventListener("click", toggleFullscreen);
  for (const button of $("set-spread").children) {
    button.addEventListener("click", async () => {
      await saveSettings({ spread: button.dataset.value });
      relayout();
    });
  }
  for (const button of $("set-text").children) {
    button.addEventListener("click", () => {
      saveSettings({ text: button.dataset.value });
      syncTextMode();
    });
  }
  $("set-first-single").addEventListener("change", async (event) => {
    await saveSettings({ first_single: event.target.checked });
    relayout();
  });
  $("set-colors").addEventListener("change", async (event) => {
    await saveSettings({ colors: event.target.value });
    colourText();
  });
  $("set-i1").addEventListener("change", async (event) => {
    await saveSettings({ i1: event.target.checked });
    paintRecommended();
  });
  // Another script or reading order means the pages are read, or their blocks ordered, again.
  $("set-language").addEventListener("change", async (event) => {
    await savePrefs({ language: event.target.value });
    state.texts.clear();
    state.selection = [];
    render();
  });
  $("set-direction").addEventListener("change", async (event) => {
    await savePrefs({ direction: event.target.value });
    state.texts.clear();
    state.selection = [];
    render();
  });
  $("read-again").addEventListener("click", readAgain);
  $("bubble-selection-clear").addEventListener("click", clearSelection);
}

// This section handles keyboard & wiring.

function isEditing(target) {
  return target && target.closest && (target.closest("input, select, textarea, .modal") || target.isContentEditable);
}

function onKey(event) {
  if (isEditing(event.target)) return;
  // Ctrl or ⌘ with + - 0 zooms the pages, since the browser zoom would only enlarge the bars.
  if ((event.ctrlKey || event.metaKey) && !event.altKey && ["+", "=", "-", "0"].includes(event.key)) {
    event.preventDefault();
    zoomBy(event.key === "-" ? 1 / ZOOM_STEP : event.key === "0" ? 0 : ZOOM_STEP);
    return;
  }
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  if (window.MiningCatMining && MiningCatMining.isOpen()) return; // The popup handles its own keys (mining.js).
  const actions = {
    ArrowLeft: turnLeft,
    ArrowRight: turnRight,
    " ": () => (event.shiftKey ? previous() : next()),
    PageDown: next,
    PageUp: previous,
    Home: () => go(0),
    End: () => go(state.views.length - 1),
    t: cycleText,
    T: cycleText,
    f: toggleFullscreen,
    F: toggleFullscreen,
    "+": () => zoomBy(ZOOM_STEP),
    "=": () => zoomBy(ZOOM_STEP),
    "-": () => zoomBy(1 / ZOOM_STEP),
    0: () => zoomBy(0),
    r: () => togglePanel(undefined, "i1-panel"),
    R: () => togglePanel(undefined, "i1-panel"),
    Escape: () => (document.querySelector(".offcanvas.show") ? closePanels() : clearSelection()),
  };
  const action = actions[event.key];
  if (!action) return;
  event.preventDefault();
  action();
}

function wire() {
  $("turn-left").addEventListener("click", turnLeft);
  $("turn-right").addEventListener("click", turnRight);
  $("page-slider").addEventListener("input", (event) => {
    showPosition([event.target.value]);
  });
  $("page-slider").addEventListener("change", (event) => go(viewOf(Number(event.target.value))));
  // A click on the page outside the text turns it toward the side clicked, unless the click closes a popup.
  let popupWasOpen = false;
  // The sentence under the mouse is lit and goes out when the mouse leaves its block.
  // The sentence looked up stays lit while its popup is open.
  let hovered = null;
  const popupOpen = () => Boolean(window.MiningCatMining && MiningCatMining.isOpen());
  spreadEl.addEventListener("pointermove", (event) => {
    const block = event.target.closest(".cb");
    if (hovered && hovered !== block && !(hovered === lookedUp && popupOpen())) unlight(hovered);
    hovered = block;
    const piece = event.target.closest(".cb .cs");
    if (!piece || (block === lookedUp && popupOpen())) return;
    lightSentence(piece);
  });
  spreadEl.addEventListener("pointerleave", () => {
    if (hovered && !(hovered === lookedUp && popupOpen())) unlight(hovered);
    hovered = null;
  });
  spreadEl.addEventListener("pointerdown", (event) => {
    popupWasOpen = Boolean(window.MiningCatMining && MiningCatMining.isOpen());
    const block = event.target.closest(".cb");
    const piece = event.target.closest(".cb .cs");
    if (piece) lightSentence(piece); // A touch screen has no hover.
    if (block) markLookedUp(block);
  });
  // When zoomed in, a click does not turn the page, but the sides of the stage and the keys still do.
  spreadEl.addEventListener("click", (event) => {
    const dragged = state.dragged;
    state.dragged = false;
    if (event.target.closest(".cb, .page-status") || popupWasOpen || dragged || zoomed()) return;
    const rect = spreadEl.getBoundingClientRect();
    if (event.clientX < rect.left + rect.width / 2) turnLeft();
    else turnRight();
  });
  document.addEventListener("mousedown", (event) => {
    if (!event.target.closest(".cb, .mc-popup, .modal"))
      setTimeout(() => {
        if (!window.MiningCatMining || !MiningCatMining.isOpen()) markLookedUp(null);
      }, 0);
  });
  wireZoom();
  document.addEventListener("keydown", onKey);
  document.addEventListener("fullscreenchange", () => {
    document.body.classList.toggle("fullscreen", Boolean(document.fullscreenElement));
  });
  // The stage changes size with the window, fullscreen, or the bars being hidden.
  let wasDouble = null;
  new ResizeObserver(() => {
    if (!state.comic) return;
    const double = twoPages();
    if (state.settings.spread === "auto" && wasDouble !== null && double !== wasDouble) relayout();
    else sizePages();
    wasDouble = double;
  }).observe(stageEl);
  window.addEventListener("pagehide", saveProgress);
}

async function init() {
  // The back link leads to the library folder the comic is in.
  api("/reader/api/folders")
    .then(({ items }) => {
      const folder = items[`comic:${COMIC_ID}`];
      if (folder) $("back").href = `/reader/?folder=${folder}`;
    })
    .catch(() => {});
  try {
    state.theme = (await api("/reader/api/settings")).theme;
  } catch {
    // The system's theme applies when the settings cannot be read.
  }
  applyTheme();
  wireSettings();
  wire();
  try {
    const [data, settings] = await Promise.all([
      api(`/reader/api/comics/${COMIC_ID}`),
      api("/reader/api/comic-settings"),
    ]);
    state.comic = data.comic;
    state.prefs = data.prefs || {};
    state.settings = settings;
    state.progressPage = (data.progress && data.progress.page) || 1;
  } catch (err) {
    await showError(err);
    location.href = "/reader/";
    return;
  }
  document.title = `${state.comic.title} · MiningCat`;
  $("comic-title").textContent = state.comic.title;
  syncSettingsForm();
  syncComicSettings();
  if (window.MiningCatMining) {
    MiningCatMining.attach(spreadEl, {
      getLanguage: effectiveLanguage,
      getSource,
      getMode: () => "click",
      isVertical: () => Boolean(lookedUp && lookedUp.classList.contains("vertical")),
      hasAudio: () => false,
      getImage,
      expandSentence,
      onCard: clearSelection,
    });
    MiningCatMining.onAnalysis(showComprehension);
  }
  relayout();
}

document.addEventListener("DOMContentLoaded", init);

// This is exposed for debugging and tests.
window.MiningCatComic = { state: state, buildViews, go };
