// This file holds the MiningCat dictionary popup and card creator.
// MiningCatMining.attach(container, {getLanguage, getSource, getMode}) makes the text of `container` searchable.
// A click (or Shift + hover) on a word looks it up and shows a popup with the definitions, the word's status and a "+ Card" button.
// Shift with text selected looks the selection up as one word, and the popup keeps "+ Card" even without an entry.
// Optional hasAudio(), sentenceAudio(text, node) -> {url, start, end} and sentenceClip(text, node) -> {data, name} give the sentence's audio.
// With sentenceRange(text, node) -> {start, end, before, after, key} and audioSpan(start, end, format) -> {data, name}, the card creator shows a waveform.
// The optional `key` names the recording the times are in, when there are several.
// Optional playSentence(text, node), canPlaySentence() and sentenceAction() replace the popup's own player, as in the video.
// Optional getImage(node) -> {data, name}, or a promise of it, gives an image for the card, such as a game capture's screenshot.
// With blockSentence, the sentence is the whole block clicked (a subtitle), and onLookup() tells that a word was looked up.
// Elements marked data-mc-ignore are neither looked up nor coloured, such as a translation under a subtitle.
// Optional expandSentence(node, sentence) -> sentence makes a lookup's sentence {text, before, word, after} longer.
// Optional getTranslation(node) gives the sentence's translation (the second subtitles), or null to translate it offline.
// Optional onCard(card, node) tells that a card was made from the text node looked up.
"use strict";

(() => {
  const STATUSES = [
    ["new", translate("words.status_new")],
    ["learning", translate("words.status_learning")],
    ["known", translate("words.status_known")],
    ["ignored", translate("words.status_ignored")],
  ];
  const SCAN_CHARS = 40;
  const SELECTION_CHARS = 100; // This is the longest selection looked up with Shift.
  const CJK = /^(ja|zh|yue|nan)/;

  let options = null;
  let popup = null;
  let current = null; // This holds {language, entries, sentence, highlight}.
  let lookupToken = 0;
  let hoverTimer = null;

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
        new Error(
          data.error ? MiningCatI18n.message(data.error) : translate("ui.request_failed", { status: res.status }),
        ),
        {
          title: data.title || translate("common.error"),
          unavailable: data.unavailable,
        },
      );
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
    for (const child of children.flat())
      if (child !== null && child !== undefined && child !== false) node.append(child);
    return node;
  }

  // A Bootstrap icon, and an icon before a button's text.
  const icon = (name) => el("i", { class: `bi bi-${name}`, "aria-hidden": "true" });
  const withIcon = (name, text) => [icon(name), ` ${text}`];

  // The kind is "info", "success" or "error" (ui.js).
  const toast = (message, kind = "info") => MiningCatUI.toast(message, kind);

  // This section handles text under the cursor.

  function caretAt(pointerX, pointerY) {
    if (document.caretPositionFromPoint) {
      const pos = document.caretPositionFromPoint(pointerX, pointerY);
      return pos ? { node: pos.offsetNode, offset: pos.offset } : null;
    }
    if (document.caretRangeFromPoint) {
      const range = document.caretRangeFromPoint(pointerX, pointerY);
      return range ? { node: range.startContainer, offset: range.startOffset } : null;
    }
    return null;
  }

  // The caret API returns the nearest position, even in the margin: check the character is really under the cursor.
  function charUnder(node, offset, pointerX, pointerY) {
    const range = document.createRange();
    for (const start of [offset, offset - 1]) {
      if (start < 0 || start >= node.data.length) continue;
      range.setStart(node, start);
      range.setEnd(node, start + 1);
      for (const rect of range.getClientRects()) {
        if (
          pointerX >= rect.left - 1 &&
          pointerX <= rect.right + 1 &&
          pointerY >= rect.top - 1 &&
          pointerY <= rect.bottom + 1
        )
          return start;
      }
    }
    return -1;
  }

  const BLOCK = "p, li, h1, h2, h3, h4, h5, h6, td, th, dd, dt, blockquote, figcaption, div, section, article";

  // Text of the block around the cursor (ruby annotations excluded), with each character's position.
  function blockText(block) {
    const chars = [];
    const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        return node.parentElement.closest("rt, rp") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
      },
    });
    let text = "";
    while (walker.nextNode()) {
      const node = walker.currentNode;
      for (let index = 0; index < node.data.length; index++) chars.push({ node: node, offset: index });
      text += node.data;
    }
    return { text, chars };
  }

  const sentenceSpans = MiningCatSentences.spans;

  function sentenceAround(text, start, length) {
    if (options.blockSentence) {
      const before = text.slice(0, start),
        word = text.slice(start, start + length),
        after = text.slice(start + length);
      return { text: text.trim(), before: before.replace(/^\s+/, ""), word, after: after.trimEnd() };
    }
    const all = sentenceSpans(text);
    let spans = all.filter(([spanStart, spanEnd]) => spanStart < start + Math.max(length, 1) && spanEnd > start);
    // When the word starts between two sentences, on a space, it takes the sentence after it.
    if (!spans.length && all.length) spans = [all.find(([spanStart]) => spanStart >= start) || all[all.length - 1]];
    const from = spans.length ? Math.min(spans[0][0], start) : start;
    const to = spans.length ? Math.max(spans[spans.length - 1][1], start + length) : start + length;
    const before = text.slice(from, start),
      word = text.slice(start, start + length),
      after = text.slice(start + length, to);
    const trim = (text) => text.replace(/^\s+/, "");
    return { text: trim(before + word + after).trim(), before: trim(before), word, after: after.trimEnd() };
  }

  function scanAt(pointerX, pointerY, container) {
    const caret = caretAt(pointerX, pointerY);
    if (!caret || caret.node.nodeType !== Node.TEXT_NODE || !container.contains(caret.node)) return null;
    if (caret.node.parentElement.closest("rt, rp, a[data-chapter], [data-mc-ignore]")) return null;
    const offset = charUnder(caret.node, caret.offset, pointerX, pointerY);
    if (offset < 0) return null;
    const block = caret.node.parentElement.closest(BLOCK) || container;
    const { text, chars } = blockText(block);
    let start = chars.findIndex((character) => character.node === caret.node && character.offset === offset);
    if (start < 0) return null;
    const language = options.getLanguage();
    if (!/\S/.test(text[start]) || (/[\s\p{P}]/u.test(text[start]) && !/[ー〜]/.test(text[start]))) return null;
    if (!CJK.test(language)) {
      while (start > 0 && /[\p{L}\p{M}'’-]/u.test(text[start - 1])) start--;
    }
    return { text, chars, start, language };
  }

  // The text selected in `container` (in the block where the selection starts), as a scan and its length.
  function selectionScan(container) {
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || !selection.rangeCount) return null;
    const range = selection.getRangeAt(0);
    const startNode =
      range.startContainer.nodeType === Node.TEXT_NODE ? range.startContainer.parentElement : range.startContainer;
    if (!container.contains(startNode) || startNode.closest("[data-mc-ignore]")) return null;
    const { text, chars } = blockText(startNode.closest(BLOCK) || container);
    const inside = (character) =>
      range.comparePoint(character.node, character.offset) === 0 &&
      range.comparePoint(character.node, character.offset + 1) === 0;
    let start = chars.findIndex(inside);
    if (start < 0) return null;
    let end = start;
    while (end < chars.length && inside(chars[end])) end++;
    while (start < end && /\s/.test(text[start])) start++;
    while (end > start && /\s/.test(text[end - 1])) end--;
    if (start === end) return null;
    return {
      scan: { text, chars, start, language: options.getLanguage() },
      length: Math.min(end - start, SELECTION_CHARS),
    };
  }

  // This section handles highlight.

  function highlight(scan, length) {
    if (!window.CSS || !CSS.highlights || !window.Highlight) return;
    const first = scan.chars[scan.start],
      last = scan.chars[Math.min(scan.start + length, scan.chars.length) - 1];
    if (!first || !last) return;
    const range = document.createRange();
    range.setStart(first.node, first.offset);
    range.setEnd(last.node, last.offset + 1);
    const lookup = new Highlight(range);
    lookup.priority = 10; // The lookup is drawn above the status colours.
    CSS.highlights.set("mc-lookup", lookup);
    return range;
  }

  function clearHighlight() {
    if (window.CSS && CSS.highlights) CSS.highlights.delete("mc-lookup");
  }

  // This section handles word colours.

  // Words are coloured with CSS highlights, so the DOM is not touched.
  // This keeps the reader's character offsets, its pagination, and tools like Yomitan seeing the same text.
  const COLOURED = ["new", "learning"];
  // Two touching words of the same colour would read as one: every other one gets the "-alt" shade.
  const COLOUR_HIGHLIGHTS = COLOURED.flatMap((status) => [`mc-${status}`, `mc-${status}-alt`]);
  // Each coloured area (a reader chapter, the subtitle over a video, the subtitle list) has one set under its key.
  // A set is {language, words: [{headword, form, status}], tokens: [{index, start, end, range}], sentences: [[start, end]], seg, paint}.
  const colourSets = new Map();
  const analysisListeners = []; // Each listener fn(key) runs when the words of a set or their statuses change (see analyse()).
  const colourTokens = new Map(); // This maps a key to the number of its latest request.

  // The text of `root` is sent for segmentation from its text nodes, ruby annotations excluded.
  // A line break separates blocks so no word spans two paragraphs, and `starts[k]` is where node k begins in `text`.
  function segmentText(root) {
    const nodes = [],
      starts = [];
    let text = "",
      lastBlock = null;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        return node.parentElement.closest("rt, rp, [data-mc-ignore]")
          ? NodeFilter.FILTER_REJECT
          : NodeFilter.FILTER_ACCEPT;
      },
    });
    while (walker.nextNode()) {
      const node = walker.currentNode;
      const block = node.parentElement.closest(BLOCK);
      if (text && block !== lastBlock) text += "\n";
      lastBlock = block;
      nodes.push(node);
      starts.push(text.length);
      text += node.data;
    }
    return { text, nodes, starts };
  }

  function nodeAt(seg, offset) {
    let lo = 0,
      hi = seg.nodes.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (seg.starts[mid] <= offset) lo = mid;
      else hi = mid - 1;
    }
    const node = seg.nodes[lo];
    return { node, at: Math.min(offset - seg.starts[lo], node.data.length) };
  }

  function paintColours() {
    if (!window.CSS || !CSS.highlights || !window.Highlight) return;
    const groups = Object.fromEntries(COLOUR_HIGHLIGHTS.map((name) => [name, []]));
    for (const colours of colourSets.values()) {
      if (!colours.paint) continue;
      let previous = null; // This holds {status, end, alt} of the last coloured word.
      for (const token of colours.tokens) {
        const status = colours.words[token.index].status;
        if (!COLOURED.includes(status)) {
          previous = null;
          continue;
        }
        const alt = Boolean(previous && previous.status === status && previous.end === token.start && !previous.alt);
        groups[`mc-${status}${alt ? "-alt" : ""}`].push(token.range);
        previous = { status, end: token.end, alt };
      }
    }
    for (const name of COLOUR_HIGHLIGHTS) CSS.highlights.set(name, new Highlight(...groups[name]));
  }

  // Without a key: removes every set.
  function clearColours(key) {
    const keys = key === undefined ? [...new Set([...colourSets.keys(), ...colourTokens.keys()])] : [key];
    for (const key of keys) {
      colourTokens.set(key, (colourTokens.get(key) || 0) + 1);
      colourSets.delete(key);
    }
    paintColours();
    for (const key of keys) notifyAnalysis(key);
  }

  // The words of a set whose text left `root` (a removed node's ranges collapse onto its parent, out of its text).
  function dropGone(key, root) {
    const colours = colourSets.get(key);
    if (!colours) return;
    const here = (token) =>
      token.range.startContainer.nodeType === Node.TEXT_NODE && root.contains(token.range.startContainer);
    const tokens = colours.tokens.filter(here);
    if (tokens.length === colours.tokens.length) return;
    // The sentences are offsets in the old text: without them, analyse() needs a unitOf, which every kept area gives.
    colourSets.set(key, { ...colours, tokens, sentences: [] });
    notifyAnalysis(key);
  }

  function notifyAnalysis(key) {
    for (const fn of analysisListeners) {
      try {
        fn(key);
      } catch (err) {
        console.error(err);
      }
    }
  }

  // This colours the words of `root` (such as a reader chapter) by status, and words missing from the dictionaries stay as they are.
  // Areas coloured under different keys keep their colours side by side.
  // With paint set to false, the words are only read for analyse(), when the user turned the colours off.
  // With keep, the words still on screen keep their colours until the new ones come.
  // That suits text replaced often, as in the Live view, while the words of the text gone are dropped at once.
  async function colourWords(root, language, key = "main", { paint = true, keep = false } = {}) {
    if (keep) {
      colourTokens.set(key, (colourTokens.get(key) || 0) + 1);
      dropGone(key, root);
    } else clearColours(key);
    if (!window.CSS || !CSS.highlights || !window.Highlight) return;
    const token = colourTokens.get(key);
    const seg = segmentText(root);
    if (!seg.text.trim()) {
      if (keep) clearColours(key);
      return;
    }
    let data;
    try {
      data = await api("/api/words/segment", { language, text: seg.text });
    } catch {
      if (keep && token === colourTokens.get(key)) clearColours(key);
      return; // Without a dictionary language, for example, the text simply stays uncoloured.
    }
    if (token !== colourTokens.get(key)) return;
    const tokens = [];
    for (const [start, length, index] of data.tokens) {
      if (index < 0) continue;
      const startNode = nodeAt(seg, start),
        endNode = nodeAt(seg, start + length);
      const range = document.createRange();
      range.setStart(startNode.node, startNode.at);
      range.setEnd(endNode.node, endNode.at);
      tokens.push({ index, start, end: start + length, range });
    }
    colourSets.set(key, {
      language: data.language,
      words: data.words,
      tokens,
      sentences: data.sentences || [],
      seg,
      paint,
      frequency: data.frequency || null,
    });
    paintColours();
    notifyAnalysis(key);
  }

  // This section handles comprehension (same rule as application/mining/comprehension.py).

  // This measures the comprehension of a coloured area from its word statuses: {known, learning, new, total, percent, units}.
  // Units are the sentences of the text or, with `unitOf(textNode) -> element`, the elements holding the words (a subtitle line).
  // A unit is recommended (i+1) when exactly one of its words is unknown and that word is new.
  // Then `target` is that word ({headword, form, status}) and `targetRange` is where it first appears in the unit.
  // With a frequency list, only units whose new word ranks within its limit are recommended, and `frequency` is {dictionary, known, limit}.
  // The `i1` flag is set for every unit with one new word, and `mastered` for every unit without a new or learning word.
  function analyse(key, unitOf) {
    const colours = colourSets.get(key);
    if (!colours) return null;
    const totals = { known: 0, learning: 0, new: 0 };
    const units = [];
    if (unitOf) {
      const byElement = new Map();
      for (const token of colours.tokens) {
        const element = unitOf(token.range.startContainer);
        if (!element) continue;
        if (!byElement.has(element)) {
          const unit = { element, tokens: [] };
          byElement.set(element, unit);
          units.push(unit);
        }
        byElement.get(element).tokens.push(token);
      }
    } else {
      let tokenIndex = 0;
      for (const [start, end] of colours.sentences) {
        const unit = { start, end, tokens: [] };
        while (tokenIndex < colours.tokens.length && colours.tokens[tokenIndex].start < end) {
          if (colours.tokens[tokenIndex].start >= start) unit.tokens.push(colours.tokens[tokenIndex]);
          tokenIndex++;
        }
        if (!unit.tokens.length) continue;
        const startNode = nodeAt(colours.seg, start),
          endNode = nodeAt(colours.seg, end);
        unit.range = document.createRange();
        unit.range.setStart(startNode.node, startNode.at);
        unit.range.setEnd(endNode.node, endNode.at);
        units.push(unit);
      }
    }
    for (const token of colours.tokens) {
      const status = colours.words[token.index].status;
      if (status in totals) totals[status]++;
    }
    for (const unit of units) {
      const missing = new Map();
      for (const token of unit.tokens) {
        const word = colours.words[token.index];
        if ((word.status === "new" || word.status === "learning") && !missing.has(word.form))
          missing.set(word.form, { word, token });
      }
      const only = missing.size === 1 ? [...missing.values()][0].word : null;
      unit.target = only;
      unit.targetRange = only ? [...missing.values()][0].token.range : null;
      unit.i1 = Boolean(only && only.status === "new");
      unit.mastered = missing.size === 0;
      const limit = colours.frequency ? colours.frequency.limit : null;
      unit.recommended =
        unit.i1 && (limit === null || (only.rank !== null && only.rank !== undefined && only.rank <= limit));
      delete unit.tokens;
    }
    const total = totals.known + totals.learning + totals.new;
    return {
      ...totals,
      total,
      percent: total ? (100 * totals.known) / total : null,
      units,
      language: colours.language,
      frequency: colours.frequency || null,
    };
  }

  // Whether the word looked up at `node` is in a recommended (i+1) sentence of its text, for the achievements.
  function inRecommended(node) {
    if (!node) return false;
    for (const [key, colours] of colourSets) {
      if (!colours.sentences || !colours.sentences.length) continue;
      const analysis = analyse(key);
      const unit = analysis && analysis.units.find((one) => one.range && one.range.intersectsNode(node));
      if (unit) return Boolean(unit.recommended);
    }
    return false;
  }

  // The page a card is made on (application/achievements.py ORIGINS).
  function cardOrigin() {
    const page = location.pathname;
    if (page.startsWith("/reader/comic/")) return "comic";
    for (const [prefix, origin] of [
      ["/reader/", "reader"],
      ["/player/", "player"],
      ["/game/", "game"],
      ["/clipboard/", "clipboard"],
      ["/inbox/", "inbox"],
    ])
      if (page.startsWith(prefix)) return origin;
    return "";
  }

  function onAnalysis(fn) {
    analysisListeners.push(fn);
  }

  // A status changed in the popup or through a new card: recolour that word everywhere in the text.
  function updateColour(form, status) {
    const changed = [];
    for (const [key, colours] of colourSets) {
      for (const word of colours.words) {
        if (word.form === form && word.status !== status) {
          word.status = status;
          if (!changed.includes(key)) changed.push(key);
        }
      }
    }
    if (changed.length) paintColours();
    for (const key of changed) notifyAnalysis(key);
  }

  // This section handles dictionary content.

  // biome-ignore format: a table, kept dense
  const SC_TAGS = new Set(["br", "ruby", "rt", "rp", "table", "thead", "tbody", "tfoot", "tr", "td", "th", "span",
    "div", "ol", "ul", "li", "details", "summary", "a", "img", "b", "i", "em", "strong", "sub", "sup"]);
  // biome-ignore format: a table, kept dense
  const SC_STYLES = ["fontStyle", "fontWeight", "fontSize", "color", "backgroundColor", "textDecorationLine",
    "textDecorationStyle", "textDecorationColor", "verticalAlign", "textAlign", "textEmphasis", "textShadow",
    "marginTop", "marginLeft", "marginRight", "marginBottom", "paddingTop", "paddingLeft", "paddingRight", "paddingBottom",
    "padding", "margin", "listStyleType", "borderStyle", "borderWidth", "borderColor", "borderRadius", "wordBreak",
    "whiteSpace", "cursor", "clipPath"];

  function imageNode(spec, dictId) {
    const img = el("img", {
      src: `/api/dict/${dictId}/media/${spec.path.split("/").map(encodeURIComponent).join("/")}`,
      alt: spec.alt || spec.description || "",
      title: spec.title || undefined,
      loading: "lazy",
      class: "mc-gloss-img",
    });
    if (spec.width) img.style.maxWidth = `${Math.min(spec.width, 260)}${spec.sizeUnits === "em" ? "em" : "px"}`;
    return img;
  }

  function renderSC(node, dictId) {
    if (node === null || node === undefined) return document.createTextNode("");
    if (typeof node === "string" || typeof node === "number") return document.createTextNode(String(node));
    if (Array.isArray(node)) {
      const frag = document.createDocumentFragment();
      for (const child of node) frag.append(renderSC(child, dictId));
      return frag;
    }
    if (typeof node !== "object") return document.createTextNode("");
    if (node.tag === "img" && node.path) return imageNode(node, dictId);
    const tag = SC_TAGS.has(node.tag) ? node.tag : "span";
    const out = document.createElement(tag);
    if (node.style && typeof node.style === "object") {
      for (const key of SC_STYLES)
        if (typeof node.style[key] === "string" || typeof node.style[key] === "number")
          out.style[key] = node.style[key];
      // A list marker of its own ("①", Jitendex's senses) is dropped, since the lists already have theirs.
      if (typeof node.style.listStyleType === "string" && /^["']/.test(node.style.listStyleType.trim()))
        out.style.listStyleType = "none";
    }
    if (node.data && typeof node.data === "object") {
      for (const [key, value] of Object.entries(node.data)) {
        const name = `sc${key.charAt(0).toUpperCase()}${key.slice(1)}`.replace(/[^\w]/g, "");
        if (name) out.dataset[name] = String(value);
      }
    }
    if (node.lang) out.lang = node.lang;
    if (node.title) out.title = node.title;
    if (node.colSpan) out.colSpan = node.colSpan;
    if (node.rowSpan) out.rowSpan = node.rowSpan;
    if (tag === "a" && node.href) {
      if (node.href.startsWith("?")) {
        const query = new URLSearchParams(node.href.slice(1)).get("query");
        out.href = "#";
        if (query) out.dataset.query = query;
      } else if (/^https?:/.test(node.href)) {
        out.href = node.href;
        out.target = "_blank";
        out.rel = "noopener noreferrer";
      }
    }
    if (node.content !== undefined) out.append(renderSC(node.content, dictId));
    return out;
  }

  // A sense's text, its 【word】 references clickable like the cross references of structured content.
  function senseText(text) {
    const out = el("span", { class: "mc-sense-text" });
    for (const part of text.split(/(【[^】]+】)/)) {
      if (/^【[^】]+】$/.test(part)) out.append(el("a", { href: "#", "data-query": part.slice(1, -1), text: part }));
      else if (part) out.append(part);
    }
    return out;
  }

  // Examples one per line, short ones without a translation (兩岸詞典's 美好│完好) together on one line.
  function examplesList(examples) {
    const list = el("ul", { class: "mc-examples" });
    let run = null;
    for (const example of examples) {
      if (!example.translation && example.text.length <= 12) {
        if (run) run.append(" · ");
        else {
          run = el("li", { class: "mc-inline" });
          list.append(run);
        }
        run.append(el("span", { class: "mc-example", text: example.text }));
        continue;
      }
      run = null;
      list.append(
        el(
          "li",
          {},
          el("span", { class: "mc-example", text: example.text }),
          example.translation ? el("span", { class: "mc-example-tr", text: example.translation }) : null,
        ),
      );
    }
    return list;
  }

  // An entry's definitions fall into six blocks: translations, definitions in the word's language, examples, forms of other words, notes and sources.
  // Forms of other words are Wiktionary's "non-lemma" entries, as casa is also a form of casar.
  // Notes cover grammar, etymology and spellings, and sources link to the entries on the dictionaries' sites.
  // A block lists senses {tags, text | sc | items, dictId, subs} and {reading} markers, after which senses are of that pronunciation.
  // Each dictionary says which blocks the popup shows and which ones its cards take (definition.display, Settings › Dictionaries).
  const BLOCKS = [
    ["translations", translate("mining.block_translations")],
    ["monolingual", translate("mining.block_definitions")],
    ["examples", translate("mining.block_examples")],
    ["forms", translate("mining.forms_of_other_words")],
    ["notes", translate("mining.block_notes")],
    ["source", translate("mining.block_source")],
  ];
  const ALL_BLOCKS = BLOCKS.map(([key]) => key);
  const MONOLINGUAL = {
    zh: translate("mining.chinese_definitions"),
    yue: translate("mining.cantonese_definitions"),
    ja: translate("mining.japanese_definitions"),
    ko: translate("mining.korean_definitions"),
  };
  const SCRIPTS = {
    zh: /[\u3400-\u9fff\uf900-\ufaff]/gu,
    yue: /[\u3400-\u9fff\uf900-\ufaff]/gu,
    ja: /[\u3040-\u30ff\u3400-\u9fff]/gu,
    ko: /[\uac00-\ud7af]/gu,
  };

  // These tags tell how common the word is, not a sense (the JMdict star, ichi, news13k), so the popup shows a frequency rank instead.
  const WORD_TAG_CATEGORIES = new Set(["popular", "frequent", "frequency"]);

  // This tells whether a definition part marked with its language (glossary.py) is in the word's language.
  // Cantonese and Mandarin explain each other's words.
  const CHINESE = new Set(["zh", "yue", "cmn"]);
  function sameLanguage(lang, language) {
    return lang === language || (CHINESE.has(lang) && CHINESE.has(language));
  }

  // Whether a definition is written in the word's language: more of its script than Latin letters.
  function isMonolingual(text, language) {
    const script = SCRIPTS[language];
    if (!script) return false;
    return (text.match(script) || []).length > (text.match(/[A-Za-z\u00c0-\u024f]/g) || []).length;
  }

  function scText(node) {
    if (node === null || node === undefined) return "";
    if (typeof node === "string" || typeof node === "number") return String(node);
    if (Array.isArray(node)) return node.map(scText).join("");
    return typeof node === "object" ? scText(node.content) : "";
  }

  function glossText(item) {
    if (typeof item === "string") return item;
    if (item && item.type === "text") return item.text || "";
    if (item && item.type === "structured-content") return scText(item.content);
    return "";
  }

  // The items of structured content that is only a list (CC-CEDICT's), so they can join the other senses; else null.
  function scListItems(node) {
    if (Array.isArray(node)) {
      const parts = node.filter((child) => !(typeof child === "string" && !child.trim()));
      return parts.length === 1 ? scListItems(parts[0]) : null;
    }
    if (!node || typeof node !== "object") return null;
    if (node.tag === "ul" || node.tag === "ol") {
      const items = Array.isArray(node.content) ? node.content : [node.content];
      return items.every((li) => li && li.tag === "li") ? items.map((li) => li.content) : null;
    }
    return (!node.tag || node.tag === "div") && node.content !== undefined ? scListItems(node.content) : null;
  }

  function senseAllText(sense) {
    return [sense.text || "", ...(sense.subs || []).map(senseAllText)].join(" ");
  }

  function definitionBlocks(entry, language) {
    const blocks = { translations: [], monolingual: [], examples: [], forms: [], notes: [], source: [] };
    blocks.display = {}; // This maps a dictionary id to {popup, card}.
    const add = (piece, text, lang) =>
      blocks[
        (lang ? sameLanguage(lang, language) : isMonolingual(text, language)) ? "monolingual" : "translations"
      ].push(piece);
    for (const entryDefinition of entry.definitions) {
      blocks.display[entryDefinition.dict_id] = entryDefinition.display || { popup: ALL_BLOCKS, card: null };
      const example = (definition) => ({ ...definition, dictId: entryDefinition.dict_id });
      const stripExamples = (sense) => {
        blocks.examples.push(...sense.examples.map(example));
        return { ...sense, examples: [], subs: sense.subs.map(stripExamples) };
      };
      const tags = [...new Set([...entryDefinition.tags, ...entryDefinition.term_tags])]
        .filter((tag) => !/^\d+$/.test(tag))
        .filter((tag) => !WORD_TAG_CATEGORIES.has((entryDefinition.tag_info[tag] || {}).category))
        .map((tag) => ({
          name: tag,
          title: (entryDefinition.tag_info[tag] && entryDefinition.tag_info[tag].notes) || undefined,
        }));
      // A definition made only of links to other words ("→ casar") is a form of another word without its "non-lemma" tag.
      if (entryDefinition.glossary.length && entryDefinition.glossary.every(Array.isArray)) {
        blocks.forms.push({
          items: entryDefinition.glossary,
          dictId: entryDefinition.dict_id,
          tags: tags.filter((tag) => tag.name !== "non-lemma"),
          subs: [],
        });
        continue;
      }
      const rest = [];
      for (const item of entryDefinition.glossary) {
        if (item && item.type === "senses") {
          let reading = null;
          for (const sense of item.senses) {
            if (sense.reading) {
              reading = sense.reading;
              continue;
            }
            const piece = {
              ...stripExamples(sense),
              tags: sense.tags.map((tag) => ({ name: tag })),
              dictId: entryDefinition.dict_id,
            };
            const text = senseAllText(sense);
            if (reading) {
              add({ reading }, text);
              reading = null;
            }
            add(piece, text);
          }
          blocks.examples.push(...item.examples.map(example));
        } else if (item && item.type === "structured-content" && (item.role === "source" || item.role === "notes")) {
          blocks[item.role].push({ items: [item], dictId: entryDefinition.dict_id, tags: [], subs: [] });
        } else if (item && item.type === "structured-content" && scListItems(item.content)) {
          for (const node of scListItems(item.content))
            add({ sc: node, dictId: entryDefinition.dict_id, tags, subs: [] }, scText(node), item.lang);
        } else if (item && item.type === "structured-content" && item.lang) {
          add({ items: [item], dictId: entryDefinition.dict_id, tags, subs: [] }, scText(item.content), item.lang);
        } else {
          rest.push(item);
        }
      }
      if (rest.length)
        add({ items: rest, dictId: entryDefinition.dict_id, tags, subs: [] }, rest.map(glossText).join(" "));
    }
    return blocks;
  }

  // The blocks with only the pieces `keep(key, piece)` takes, and the readings still followed by a sense.
  function keepPieces(blocks, keep) {
    const out = { display: blocks.display };
    for (const [key] of BLOCKS) {
      const kept = blocks[key].filter((piece) => piece.reading || keep(key, piece));
      out[key] = kept.filter((piece, index) => !piece.reading || (kept[index + 1] && !kept[index + 1].reading));
    }
    return out;
  }

  const shownInPopup = (blocks) =>
    keepPieces(blocks, (key, piece) => (blocks.display[piece.dictId] || { popup: ALL_BLOCKS }).popup.includes(key));

  // At first, the card creator takes the parts each dictionary's cards take, or the translations when none were chosen.
  // When that leaves nothing for this entry (a word only in a monolingual dictionary), it takes the first block, so a card never starts empty.
  function cardDefaults(blocks) {
    const takes = (key, piece) => ((blocks.display[piece.dictId] || {}).card || ["translations"]).includes(key);
    if (BLOCKS.some(([key]) => blocks[key].some((piece) => !piece.reading && takes(key, piece)))) return takes;
    const first = BLOCKS.find(([key]) => blocks[key].some((piece) => !piece.reading));
    return (key) => Boolean(first) && key === first[0];
  }

  function senseNode(sense) {
    let content = null;
    if (sense.text) content = senseText(sense.text);
    else if (sense.sc !== undefined) content = renderSC(sense.sc, sense.dictId);
    else if (sense.items) content = renderGlossary(sense.items, sense.dictId);
    return el(
      "li",
      { "data-dict": sense.dictId },
      ...sense.tags.flatMap((tag) => [el("span", { class: TAG, text: tag.name, title: tag.title }), " "]),
      content,
      sense.examples && sense.examples.length ? examplesList(sense.examples) : null,
      sense.subs.length ? el("ol", { class: "mc-subsenses" }, ...sense.subs.map(senseNode)) : null,
    );
  }

  // Numbered senses, each pronunciation's in its own list.
  function senseList(senses) {
    const box = el("div", { class: "mc-sense-block" });
    let list = null;
    for (const sense of senses) {
      if (sense.reading) {
        box.append(el("div", { class: "mc-sense-reading", text: sense.reading }));
        list = null;
        continue;
      }
      if (!list) {
        list = el("ol", { class: "mc-numbered" });
        box.append(list);
      }
      list.append(senseNode(sense));
    }
    for (const ol of box.querySelectorAll("ol.mc-numbered")) if (ol.children.length === 1) ol.classList.add("mc-one");
    return box;
  }

  function blockNode(key, items) {
    return key === "examples" ? examplesList(items) : senseList(items);
  }

  // A definition split into senses by the server (glossary.py), shown on its own (outside the blocks of an entry).
  function renderSenses(item) {
    const box = senseList(
      item.senses.map((sense) =>
        sense.reading ? sense : { ...sense, subs: sense.subs || [], tags: sense.tags.map((tag) => ({ name: tag })) },
      ),
    );
    if (item.examples.length) box.append(examplesList(item.examples));
    return box;
  }

  function renderGlossary(glossary, dictId) {
    const list = el("ul", { class: glossary.length > 1 ? "mc-gloss" : "mc-gloss mc-single" });
    for (const item of glossary) {
      let content;
      if (typeof item === "string") content = document.createTextNode(item);
      else if (item && item.type === "senses") content = renderSenses(item);
      else if (Array.isArray(item)) {
        // A link to another word, with its dictionary's grammatical tags as badges.
        const labels = (Array.isArray(item[1]) ? item[1] : [item[1]]).filter(
          (label) => typeof label === "string" && label,
        );
        content = el(
          "span",
          {},
          document.createTextNode(`→ ${item[0]}`),
          labels.length ? el("span", { class: "mc-inflection-badges" }, ...inflectionBadges(labels)) : null,
        );
      } else if (item && item.type === "text") content = document.createTextNode(item.text || "");
      else if (item && item.type === "image") content = imageNode(item, dictId);
      else if (item && item.type === "structured-content") content = renderSC(item.content, dictId);
      else continue;
      list.append(el("li", {}, content));
    }
    return list;
  }

  // This section handles sentence audio.

  let player = null;
  let playerEnd = 0;

  async function playSentence(text, node, button) {
    if (button) button.disabled = true;
    try {
      if (options.playSentence) {
        await options.playSentence(text, node);
        return;
      }
      const span = await options.sentenceAudio(text, node);
      if (!span) {
        toast(translate("mining.sentence_not_found_audio"), "info");
        return;
      }
      if (!player) {
        player = new Audio();
        player.addEventListener("timeupdate", () => {
          if (player.currentTime >= playerEnd) player.pause();
        });
      }
      if (!player.src.endsWith(span.url)) player.src = span.url;
      playerEnd = span.end;
      player.currentTime = span.start;
      await player.play();
    } catch (err) {
      toast(err.message || translate("mining.couldnt_play_audio"), "error");
    } finally {
      if (button) button.disabled = false;
    }
  }

  function stopSentence() {
    if (player) player.pause();
  }

  // Recordings of a word (online sources), fetched once per word.
  const wordAudioCache = new Map();
  function wordAudio(entry, language) {
    const key = `${language}|${entry.expression}|${entry.reading}`;
    if (!wordAudioCache.has(key)) {
      const query = new URLSearchParams({ language, expression: entry.expression, reading: entry.reading || "" });
      wordAudioCache.set(
        key,
        api(`/api/dict/audio?${query}`)
          .then((data) => data.sources)
          .catch((err) => {
            wordAudioCache.delete(key);
            throw err;
          }),
      );
    }
    return wordAudioCache.get(key);
  }

  // A sentence's translation, made once: ahead of time, at the lookup; the card creator asks again when that failed.
  const translationCache = new Map();
  function translateSentence(language, text, ahead = false) {
    const key = `${language}|${text}`;
    if (!translationCache.has(key)) {
      if (translationCache.size >= 20) translationCache.delete(translationCache.keys().next().value);
      const result = api("/api/translate", { language, text, ahead }).then((data) => {
        if (data.error) throw new Error(MiningCatI18n.message(data.error));
        return data.translation;
      });
      result.catch(() => translationCache.delete(key));
      translationCache.set(key, result);
    }
    return translationCache.get(key);
  }

  const givenTranslation = (node) => (options.getTranslation && node ? options.getTranslation(node) : null);

  // The text of an editable box, its line breaks (<br>) as "\n".
  function boxText(box) {
    const copy = box.cloneNode(true);
    for (const br of copy.querySelectorAll("br")) br.replaceWith("\n");
    return copy.textContent;
  }

  // What the card creator would wait for, asked while the popup is read: the card is complete when it opens.
  function prefetchCard(language, entries, sentence, node) {
    if (entries.length) wordAudio(entries[0], language).catch(() => {});
    const text = `${sentence.before}${sentence.word}${sentence.after}`;
    if (sentence.text && text.trim() && !givenTranslation(node))
      translateSentence(language, text, true).catch(() => {});
    prefetchWave(sentence, node);
  }

  // Plays the word's recordings in turn, one per click.
  async function playWord(entry, language, button) {
    button.disabled = true;
    try {
      const sources = await wordAudio(entry, language);
      if (!sources.length) {
        toast(translate("mining.no_recording_found"), "info");
        return;
      }
      const index = (Number(button.dataset.next) || 0) % sources.length;
      button.dataset.next = String(index + 1);
      button.title = `${sources[index].name}${sources.length > 1 ? translate("mining.next_source", { index: index + 1, total: sources.length }) : ""}`;
      if (!player) {
        player = new Audio();
        player.addEventListener("timeupdate", () => {
          if (player.currentTime >= playerEnd) player.pause();
        });
      }
      playerEnd = Infinity;
      player.src = sources[index].url;
      await player.play();
    } catch (err) {
      toast(err.message || translate("mining.couldnt_play_recording"), "error");
    } finally {
      button.disabled = false;
    }
  }

  // This section handles popup.

  function ensurePopup() {
    if (popup) return popup;
    popup = el("div", {
      class: "mc-popup p-3",
      id: "mc-popup",
      role: "dialog",
      "aria-label": translate("mining.dictionary"),
      hidden: true,
    });
    popup.addEventListener("click", (event) => {
      const query = event.target.closest("a[data-query]");
      if (query) {
        event.preventDefault();
        lookupText(query.dataset.query, current && current.anchorRect);
      }
    });
    document.body.append(popup);
    return popup;
  }

  function hidePopup() {
    lookupToken++;
    stopSentence();
    if (popup) popup.hidden = true;
    clearHighlight();
    current = null;
  }

  function placePopup(anchor) {
    const pad = 10;
    popup.style.left = "0px";
    popup.style.top = "0px";
    popup.hidden = false;
    const width = popup.offsetWidth,
      height = popup.offsetHeight;
    const vw = window.innerWidth,
      vh = window.innerHeight;
    let left, top;
    if (options.isVertical && options.isVertical()) {
      // The popup goes beside the vertical line, on the left if possible, following the reading direction.
      left = anchor.left - width - pad >= 0 ? anchor.left - width - pad : anchor.right + pad;
      top = Math.min(Math.max(pad, anchor.top), vh - height - pad);
    } else {
      left = Math.min(Math.max(pad, anchor.left), vw - width - pad);
      top = anchor.bottom + pad + height <= vh ? anchor.bottom + pad : Math.max(pad, anchor.top - height - pad);
    }
    popup.style.left = `${Math.max(pad, left)}px`;
    popup.style.top = `${Math.max(pad, top)}px`;
  }

  function statusControl(entry, language) {
    const group = el("div", {
      class: "mc-segments mc-status",
      role: "radiogroup",
      "aria-label": translate("words.word_status"),
    });
    const render = () => {
      for (const button of group.children) {
        button.setAttribute("aria-checked", String(button.dataset.value === entry.status.status));
        button.classList.toggle("active", button.dataset.value === entry.status.status);
      }
    };
    for (const [value, text] of STATUSES) {
      group.append(
        el("button", {
          type: "button",
          role: "radio",
          "data-value": value,
          class: `mc-status-${value}`,
          text,
          onclick: async () => {
            try {
              // A word saved under the dictionary's reading before its Taiwan one was forced keeps that reading (status_reading).
              await api("/api/words/status", {
                language,
                expression: entry.form,
                reading: entry.status_reading || entry.reading,
                status: value,
              });
              if (value === "new") delete entry.status_reading; // That record is gone, so the next status takes the reading shown.
              entry.status.status = value;
              render();
              updateColour(entry.form, value);
              if (options.onStatusChange) options.onStatusChange(entry.form, value);
            } catch (err) {
              toast(err.message, "error");
            }
          },
        }),
      );
    }
    render();
    return group;
  }

  // The book's own tag (zh-Hant, zh-Hans…) picks better glyphs than the bare language key.
  function displayLang(language) {
    const tag = options.getLanguage() || "";
    return tag.toLowerCase().startsWith(language) ? tag : language;
  }

  // A Japanese word with its reading over its kanji only: 食[た]べる, the kana it shares with its reading left bare.
  // When the kana don't line up with the reading, over the whole word.
  const KANA_RUN = /[\u3040-\u30ff\u30fc]+|[^\u3040-\u30ff\u30fc]+/g;
  const toHiragana = (text) =>
    text.replace(/[\u30a1-\u30f6]/g, (katakana) => String.fromCharCode(katakana.charCodeAt(0) - 0x60));
  const isKana = (text) => /^[\u3040-\u30ff\u30fc]+$/.test(text);
  function furigana(expression, reading, link = (text) => [text]) {
    const runs = expression.match(KANA_RUN) || [expression];
    const whole = [el("ruby", {}, link(expression), el("rt", { text: reading }))];
    if (!runs.some(isKana)) return whole;
    const escapeRegExp = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    // The match runs in hiragana but shows the reading as written (ＣＤ: シーディー).
    // Hiragana and katakana have the same length, so each part of the match sits at the same place in the reading.
    const pattern = new RegExp(
      `^${runs.map((run) => (isKana(run) ? escapeRegExp(toHiragana(run)) : "(.+?)")).join("")}$`,
    );
    const match = toHiragana(reading).match(pattern);
    if (!match) return whole;
    let group = 1,
      at = 0;
    return runs.map((run) => {
      const length = isKana(run) ? run.length : match[group++].length;
      const part = reading.slice(at, at + length);
      at += length;
      return isKana(run) ? run : el("ruby", {}, link(run), el("rt", { text: part }));
    });
  }

  function headword(entry, language) {
    const lang = displayLang(language);
    const word = el("span", { class: "mc-word", lang });
    const sheets = new Map((entry.characters || []).map((character) => [character.character, character]));
    const link = (text) => characterLinks(text, sheets, language);
    if (language === "ja" && entry.reading && entry.reading !== entry.expression) {
      word.append(...furigana(entry.expression, entry.reading, link));
    } else {
      word.append(...link(entry.expression));
    }
    const parts = [word];
    // A Korean word's hanja (學校 for 학교) is shown as big as the word and greyed.
    if (entry.hanja)
      parts.push(el("span", { class: "mc-word mc-hanja text-body-secondary", lang }, ...link(entry.hanja)));
    const written = writtenChip(entry);
    if (written) parts.push(written);
    if (language !== "ja" && entry.reading && entry.reading !== entry.expression) {
      const taiwan = entry.taiwan_reading;
      // A reading forced by "Force Taiwanese pronunciation" is coloured, with the dictionaries' reading struck through after it.
      parts.push(
        el("span", {
          class: `fs-6 ${taiwan ? "mc-tw-reading" : "text-body-secondary"}`,
          lang: `${language}-Latn`,
          text: entry.display_reading || entry.reading,
        }),
      );
      if (taiwan && taiwan.replaced)
        parts.push(
          el("s", {
            class: "mc-tw-replaced",
            lang: `${language}-Latn`,
            text: taiwan.display_replaced || taiwan.replaced,
          }),
        );
    }
    return el("div", { class: "mc-headword" }, ...parts);
  }

  // "#1,234" for a word's rank in the frequency lists (combined), highlighted when it's frequent enough to be recommended now.
  function frequencyText(entry) {
    const list = entry.frequency_list;
    if (!list) return null;
    if (!entry.frequency_rank)
      return {
        text: translate("mining.not_in_frequency"),
        frequent: false,
        title: translate("mining.not_in_list_rare", { title: list.title }),
      };
    const frequent = entry.frequency_rank <= list.limit;
    return {
      text: `#${entry.frequency_rank.toLocaleString(UI_LOCALE)}`,
      frequent,
      title:
        translate("mining.rank_in_list", { title: list.title, known: list.known.toLocaleString(UI_LOCALE) }) +
        translate("mining.rank_sentences_recommended", { limit: list.limit.toLocaleString(UI_LOCALE) }) +
        translate(frequent ? "mining.rank_like_this_one" : "mining.rank_further_down"),
    };
  }

  const CHIP = "badge rounded-pill fw-normal";
  const TAG = "badge bg-body-tertiary text-body-secondary border fw-normal";

  // The wiktionary-to-yomitan dictionaries write a form's grammatical tags as one label, its alternatives joined with "/" and sharing an affix.
  // The inflectionTags helper expands such a label into atomic tags.
  // The inflectionBadges helper shows each tag translated by the interface, with its full term as its tooltip when the badge is short.
  function inflectionTags(label) {
    const tags = [];
    for (const word of label.split(/[\s,]+/)) {
      if (!word) continue;
      // A roman numeral on its own ("subjunctive I") extends the previous tag into "subjunctive-i".
      if (/^[IVXLCDM]+$/.test(word) && tags.length) {
        const merged = `${tags[tags.length - 1]}-${word.toLowerCase()}`;
        if (!tags.includes(merged)) tags[tags.length - 1] = merged;
        continue;
      }
      const parts = word.split("/");
      const last = parts[parts.length - 1];
      let expanded = parts;
      if (parts.length > 1 && last.includes("-")) {
        // "first/second-person": the earlier parts share the last part's suffix.
        const suffix = last.slice(last.indexOf("-"));
        expanded = [...parts.slice(0, -1).map((part) => part + suffix), last];
      } else if (parts.length > 1 && parts[0].includes("-")) {
        // "subjunctive-i/ii": the later parts share the first part's prefix.
        const prefix = parts[0].slice(0, parts[0].lastIndexOf("-") + 1);
        expanded = [parts[0], ...parts.slice(1).map((part) => prefix + part)];
      }
      for (const tag of expanded) if (!tags.includes(tag)) tags.push(tag);
    }
    return tags;
  }

  function inflectionBadges(labels) {
    const tags = [];
    for (const label of labels) for (const tag of inflectionTags(label)) if (!tags.includes(tag)) tags.push(tag);
    return tags.map((tag) => {
      const key = `inflection.${tag.toLowerCase()}`;
      const text = translate(key);
      // A tag missing from the translation files is shown raw, as the dictionaries write it.
      if (text === key) return el("span", { class: TAG, text: tag });
      const fullKey = `inflection_full.${tag.toLowerCase()}`;
      const full = translate(fullKey);
      const title = full !== fullKey && full !== text ? full : null;
      return el("span", { class: TAG, text, title });
    });
  }

  // A deinflection trace name becomes translated badges when all its words are known tags, and stays raw text otherwise.
  function inflectionNameBadges(name) {
    const allKnown = inflectionTags(name).every((tag) => {
      const key = `inflection.${tag.toLowerCase()}`;
      return translate(key) !== key;
    });
    return allKnown ? [el("span", { class: "mc-inflection-badges" }, ...inflectionBadges([name]))] : [name];
  }

  function frequencyChip(entry) {
    const frequency = frequencyText(entry);
    if (!frequency) return null;
    return frequency.frequent
      ? el("span", {
          class: `${CHIP} bg-success-subtle text-success-emphasis fw-semibold`,
          title: frequency.title,
          text: translate("mining.frequent_text", { text: frequency.text }),
        })
      : el("span", { class: `${CHIP} bg-body-secondary text-body`, title: frequency.title, text: frequency.text });
  }

  // The "TW reading" badge of a reading forced to the Taiwan one, its "?" explaining it on hover.
  function taiwanChip(entry) {
    const taiwan = entry.taiwan_reading;
    if (!taiwan) return null;
    const tip = taiwan.replaced
      ? [translate("mining.taiwanese_forced"), el("br"), translate("mining.settings_words_turn_off")]
      : [translate("mining.taiwanese_forced_short"), el("br"), translate("mining.settings_words_turn_off")];
    return el(
      "span",
      { class: `${CHIP} mc-tw-chip` },
      translate("mining.tw_reading") + " ",
      el(
        "span",
        { class: "mc-tw-help", tabindex: "0", role: "note", "aria-label": translate("mining.taiwanese_forced_aria") },
        "?",
        el("span", { class: "mc-tw-tip" }, ...tip),
      ),
    );
  }

  // This badge marks an entry found by the word's kana reading (たべる for 食べる) and shows how the word is written.
  // Its "?" explains it on hover, like the "TW reading" badge.
  function writtenChip(entry) {
    if (!entry.written || entry.written === entry.expression) return null;
    return el(
      "span",
      { class: `${CHIP} mc-tw-chip mc-written-chip align-self-center`, lang: "ja" },
      entry.written,
      " ",
      el(
        "span",
        {
          class: "mc-tw-help",
          tabindex: "0",
          role: "note",
          "aria-label": translate("mining.written", { entry: entry.written }),
        },
        "?",
        el(
          "span",
          { class: "mc-tw-tip", lang: "en" },
          translate("mining.written_explanation", { expression: entry.expression }),
        ),
      ),
    );
  }

  // Each block ends with the dictionaries its senses come from.
  function dictionaryNames(entry, pieces) {
    const ids = new Set(pieces.map((piece) => piece.dictId));
    const names = new Set(
      entry.definitions.filter((definition) => ids.has(definition.dict_id)).map((definition) => definition.dictionary),
    );
    return el("p", { class: "mc-dictionary-name", text: [...names].join(" · ") });
  }

  function renderEntries(data, language) {
    const box = ensurePopup();
    box.replaceChildren();
    const close = el("button", {
      type: "button",
      class: "btn-close",
      "aria-label": translate("common.close"),
      onclick: hidePopup,
    });
    const noDictionary = () =>
      el(
        "p",
        { class: "text-body-secondary my-1" },
        translate("mining.no_dictionary_yet") + " ",
        el("a", { href: "/settings/#dictionaries", target: "_blank", text: translate("mining.import_in_settings") }),
        ".",
      );
    if (!data.dictionaries && !data.entries.length) {
      box.append(el("div", { class: "mc-popup-head" }, noDictionary(), close));
      return;
    }
    if (!data.entries.length) {
      box.append(
        el(
          "div",
          { class: "mc-popup-head" },
          el("p", { class: "text-body-secondary my-1", text: translate("mining.no_results") }),
          close,
        ),
      );
      return;
    }
    const sentence = current && current.sentence && current.sentence.text;
    const canPlay = options.canPlaySentence ? options.canPlaySentence() : options.hasAudio && options.hasAudio();
    let play = null;
    if (sentence && (options.sentenceAudio || options.playSentence) && canPlay) {
      // The page may do something else with the sentence, such as reading the book from there.
      const [name, label] = options.sentenceAction?.() || ["sentence-audio", translate("mining.play_sentence_title")];
      play = el("button", { type: "button", class: "mc-round mc-play", title: label, "aria-label": label }, icon(name));
      const node = current.node;
      play.addEventListener("click", () => playSentence(sentence, node, play));
    }
    for (const [index, entry] of data.entries.entries()) {
      const meta = el("div", { class: "mc-popup-badges" });
      if (entry.inflections.length) {
        meta.append(
          el(
            "span",
            {
              class: "text-body-secondary",
              title: entry.inflections
                .map((inflection) => `${inflection.name}: ${inflection.description || ""}`)
                .join("\n"),
            },
            ...entry.inflections.flatMap((inflection, index) => [
              index ? " « " : "« ",
              ...inflectionNameBadges(inflection.name),
            ]),
          ),
        );
      }
      // The rank in the language's frequency list first (see frequency.py), then the other frequency dictionaries.
      entry.frequency_list = data.frequency || null;
      const chip = frequencyChip(entry);
      if (chip) meta.append(chip);
      // The Taiwan badge comes second, right after the main frequency, whatever badges follow.
      const taiwan = taiwanChip(entry);
      if (taiwan) meta.append(taiwan);
      // A single list's rank is the chip itself, while combined lists still show their own ranks.
      const used = data.frequency && data.frequency.dictionaries.length === 1 ? data.frequency.title : null;
      const others = entry.frequencies.filter((frequency) => frequency.dictionary !== used);
      for (const frequency of others.slice(0, 3))
        meta.append(
          el("span", {
            class: `${CHIP} bg-body-secondary text-body`,
            title: frequency.dictionary,
            text: `${frequency.dictionary.split(/[\s[(]/)[0]} ${frequency.display}`,
          }),
        );
      if (others.length > 3) {
        const rest = others.slice(3);
        meta.append(
          el("span", {
            class: `${CHIP} bg-body-secondary text-body`,
            title: rest.map((frequency) => `${frequency.dictionary}: ${frequency.display}`).join("\n"),
            text: `+${rest.length}`,
          }),
        );
      }
      for (const reading of entry.pronunciations || []) meta.append(pronunciation(reading, entry));

      const notes = [];
      // Selected text that no dictionary has (looked up with Shift) can still become a card.
      if (entry.free)
        notes.push(
          data.dictionaries
            ? el("p", { class: "text-body-secondary my-1", text: translate("mining.not_in_dictionaries") })
            : noDictionary(),
        );
      if (entry.form !== entry.expression)
        notes.push(
          el(
            "p",
            { class: "small text-body-secondary my-1" },
            translate("mining.saved_as") + " ",
            el("strong", { lang: displayLang(language), text: entry.form }),
            translate("mining.script_you_learn"),
          ),
        );
      // The forms this entry was clicked under (lookup.py keeps a hidden link's labels on the word it points to).
      for (const form of entry.linked_forms || [])
        notes.push(
          el(
            "p",
            { class: "small my-1" },
            el("strong", { lang: displayLang(language), text: form.expression }),
            form.labels.length ? el("span", { class: "mc-inflection-badges" }, ...inflectionBadges(form.labels)) : null,
          ),
        );
      if (entry.status.linked) {
        const linked = entry.status.linked;
        notes.push(
          el(
            "p",
            { class: "mc-inset small px-3 py-2 my-1" },
            translate(linked.status === "known" ? "mining.linked_known" : "mining.linked_learning", {
              script: translate(
                linked.script === "traditional" ? "mining.script_traditional" : "mining.script_simplified",
              ),
            }),
            el("strong", { lang: displayLang(language), text: linked.expression }),
          ),
        );
      }

      const defs = el("div", { class: "mc-definitions" });
      const blocks = shownInPopup(definitionBlocks(entry, language));
      for (const [key] of BLOCKS)
        if (blocks[key].length)
          defs.append(el("section", {}, blockNode(key, blocks[key]), dictionaryNames(entry, blocks[key])));

      const add = el(
        "button",
        {
          type: "button",
          class: "btn btn-primary flex-shrink-0 mc-add",
          onclick: () => openCreator(entry, language),
        },
        ...withIcon("plus-lg", translate("mining.card")),
      );
      const listen = el(
        "button",
        {
          type: "button",
          class: "mc-round mc-listen",
          title: translate("mining.play_word_online"),
          "aria-label": translate("mining.play_word"),
        },
        icon("volume-up"),
      );
      listen.addEventListener("click", () => playWord(entry, language, listen));
      box.append(
        el(
          "article",
          { class: "mc-entry" },
          el(
            "div",
            { class: "mc-popup-head" },
            headword(entry, language),
            el("div", { class: "mc-popup-actions" }, listen, index ? null : play, add, index ? null : close),
          ),
          meta.childNodes.length ? meta : null,
          ...notes,
          statusControl(entry, language),
          defs,
        ),
      );
    }
  }

  // The characters of a text that have a sheet (see characterSheet): each one opens it on a click.
  function characterLinks(text, sheets, language) {
    if (!sheets.size) return [text];
    return [...text].map((character) =>
      sheets.has(character)
        ? el(
            "span",
            {
              class: "mc-char",
              role: "button",
              tabindex: "0",
              title: translate("mining.readings_meanings", { character }),
              onclick: (event) => {
                // The popup's content changes under the click, so the reader must not take it for a click outside.
                event.stopPropagation();
                showCharacter(sheets.get(character), language);
              },
              onkeydown: (event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  showCharacter(sheets.get(character), language);
                }
              },
            },
            character,
          )
        : character,
    );
  }

  // A character's sheet in place of the popup's entries, which "Back" puts back as they were.
  function showCharacter(sheet, language) {
    const saved = [...popup.childNodes];
    const scroll = popup.scrollTop;
    const back = el(
      "button",
      {
        type: "button",
        class: "btn btn-sm btn-link px-0 mb-2",
        onclick: (event) => {
          event.stopPropagation();
          popup.replaceChildren(...saved);
          popup.scrollTop = scroll;
        },
      },
      ...withIcon("chevron-left", translate("common.back")),
    );
    popup.replaceChildren(back, characterSheet(sheet, language));
    popup.scrollTop = 0;
    back.focus();
  }

  // KANJIDIC's JLPT levels are those before 2010 (4 the easiest): today's nearest ones.
  const OLD_JLPT = { 4: "N5", 3: "N4", 2: "N3–N2", 1: "N1" };
  const HANJA_LISTS = {
    basic: [translate("mining.basic_hanja"), translate("mining.basic_hanja_hint")],
    names: [translate("mining.name_hanja"), translate("mining.name_hanja_hint")],
  };

  // From the character dictionaries (lookup.py, _character_sheet): its readings and meanings, its figures and forms.
  function characterSheet(sheet, language) {
    const lang = displayLang(language);
    const body = el("div", { class: "flex-grow-1 min-w-0" });
    for (const [index, sheetEntry] of sheet.entries.entries()) {
      const readings = el("div", { class: "mc-sheet-readings" });
      if (language === "ja") {
        for (const [label, list] of [
          ["On", sheetEntry.onyomi],
          ["Kun", sheetEntry.kunyomi],
        ])
          if (list.length)
            readings.append(
              el(
                "div",
                {},
                el("span", { class: "text-body-secondary small me-2", text: label }),
                el("span", { class: "fs-5 fw-semibold", lang, text: list.join("、") }),
              ),
            );
      } else if (sheetEntry.onyomi.length) {
        readings.append(el("div", { class: "fs-5 fw-semibold", lang, text: sheetEntry.onyomi.join(" · ") }));
      }
      body.append(
        el(
          "div",
          { class: index ? "border-top pt-2 mt-2" : null },
          readings,
          sheetEntry.meanings.length ? el("div", { text: sheetEntry.meanings.join("; ") }) : null,
        ),
      );
    }
    const st = sheet.stats;
    const hanja = HANJA_LISTS[st.hanja];
    const chips = [
      st.strokes && [translate("mining.strokes_n", { n: st.strokes })],
      st.grade && [translate("mining.grade_n", { n: st.grade }), translate("mining.japanese_grade_hint")],
      st.jlpt && [`JLPT ${OLD_JLPT[st.jlpt] || st.jlpt}`, translate("mining.jlpt_level_hint", { n: st.jlpt })],
      st.freq && [`#${st.freq}`, translate("mining.freq_rank_hint")],
      hanja,
      ...sheet.frequencies.map((frequency) => [frequency]),
    ].filter(Boolean);
    if (chips.length)
      body.append(
        el(
          "div",
          { class: "d-flex flex-wrap gap-1 mt-2" },
          chips.map(([text, title]) => el("span", { class: `${TAG} rounded-pill`, title, text })),
        ),
      );
    for (const [key, label] of [
      ["traditional", translate("mining.script_traditional")],
      ["simplified", translate("mining.script_simplified")],
    ])
      if (st[key])
        body.append(
          el(
            "div",
            { class: "small text-body-secondary mt-2" },
            `${label}: `,
            el("span", { class: "fs-6 text-body", lang, text: st[key] }),
          ),
        );
    // The sources and the stroke order makers are credited in the settings, where they are installed.
    return el(
      "div",
      { class: "mc-sheet d-flex align-items-start gap-3" },
      sheet.strokes
        ? strokeDrawing(sheet, language)
        : el("span", { class: "mc-sheet-char", lang, text: sheet.character }),
      body,
    );
  }

  // The character is drawn stroke by stroke in the chosen standard's order (lookup.py), with a button to draw it again.
  // Users who asked their system for less motion see it whole, without animation.
  const STROKES_SIZE = 96;
  const lessMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function strokeDrawing(sheet, language) {
    const lang = displayLang(language);
    // The character is shown as written until its strokes come, or when they cannot be drawn.
    const plain = () => el("span", { class: "mc-sheet-char", lang, text: sheet.character });
    const box = el(
      "div",
      {
        class: "mc-strokes",
        role: "img",
        "aria-label": translate("mining.stroke_order_aria", { character: sheet.character }),
      },
      plain(),
    );
    const replay = el(
      "button",
      {
        type: "button",
        class: "btn btn-sm btn-link link-secondary p-0",
        title: translate("mining.draw_again"),
        "aria-label": translate("mining.draw_strokes_again"),
        hidden: true,
      },
      icon("arrow-clockwise"),
    );
    const drawing = el("div", { class: "d-flex flex-column align-items-center flex-shrink-0" }, box, replay);
    const ready = (play, credit) => {
      replay.title = translate("mining.draw_again_credit", { credit });
      replay.hidden = false;
      replay.addEventListener("click", (event) => {
        event.stopPropagation();
        play();
      });
      requestAnimationFrame(play); // The animation starts once the sheet is in the popup, since the path lengths need layout.
    };
    // The strokes are fetched only when the sheet opens, otherwise every lookup would fetch those of every character.
    strokeOrder(language, sheet.character)
      .then(async ({ data, credit }) => {
        if (!data) return;
        if (data.paths) {
          box.replaceChildren();
          ready(kanjivgDrawing(box, data.paths), credit);
          return;
        }
        const HanziWriter = await loadHanziWriter();
        const style = getComputedStyle(document.body);
        box.replaceChildren();
        const writer = HanziWriter.create(box, sheet.character, {
          width: STROKES_SIZE,
          height: STROKES_SIZE,
          padding: 2,
          showCharacter: false,
          strokeColor: style.color,
          outlineColor: style.getPropertyValue("--bs-secondary-bg").trim() || "#ddd",
          strokeAnimationSpeed: 1.5,
          delayBetweenStrokes: 120,
          charDataLoader: (_, onLoad) => onLoad(data),
        });
        ready(() => (lessMotion() ? writer.showCharacter() : writer.animateCharacter()), credit);
      })
      .catch(() => box.replaceChildren(plain()));
    return drawing;
  }

  // The strokes of the characters whose sheet was opened, by language and character: opened again, drawn at once.
  const strokeOrders = new Map();
  function strokeOrder(language, character) {
    const key = `${language} ${character}`;
    if (!strokeOrders.has(key)) {
      const params = new URLSearchParams({ language, character });
      const fetched = api(`/api/dict/strokes?${params}`);
      fetched.catch(() => strokeOrders.delete(key)); // A failed fetch is tried again next time.
      strokeOrders.set(key, fetched);
    }
    return strokeOrders.get(key);
  }

  // Hanzi Writer (vendor/hanzi-writer), loaded with the first stroke order shown.
  let hanziWriter = null;
  function loadHanziWriter() {
    hanziWriter ??= new Promise((resolve, reject) => {
      const script = el("script", {
        src: "/static/vendor/hanzi-writer/hanzi-writer.min.js",
        onload: () => resolve(window.HanziWriter),
        onerror: () => {
          hanziWriter = null;
          reject(new Error(translate("mining.hanzi_writer_not_loaded")));
        },
      });
      document.head.append(script);
    });
    return hanziWriter;
  }

  // KanjiVG's strokes, for the users who installed them before animCJK's replaced them: SVG paths in a 109-unit square.
  // They are traced one after the other over their light outline.
  // Returns what draws them (again).
  function kanjivgDrawing(box, paths) {
    const ns = "http://www.w3.org/2000/svg";
    const group = (className) => {
      const element = document.createElementNS(ns, "g");
      element.setAttribute("class", className);
      for (const pathData of paths) {
        const path = document.createElementNS(ns, "path");
        path.setAttribute("d", pathData);
        element.append(path);
      }
      return element;
    };
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 109 109");
    svg.setAttribute("width", STROKES_SIZE);
    svg.setAttribute("height", STROKES_SIZE);
    svg.setAttribute("class", "mc-kanjivg");
    const ink = group("mc-kanjivg-ink");
    svg.append(group("mc-kanjivg-outline"), ink);
    box.append(svg);
    let animations = [];
    return () => {
      for (const animation of animations) animation.cancel();
      animations = [];
      if (lessMotion()) return;
      let delay = 0;
      for (const path of ink.children) {
        const length = path.getTotalLength();
        const duration = 150 + length * 6;
        path.style.strokeDasharray = `${length}`;
        animations.push(
          path.animate([{ strokeDashoffset: length }, { strokeDashoffset: 0 }], { duration, delay, fill: "both" }),
        );
        delay += duration + 100;
      }
    };
  }

  // Morae of a kana reading: small kana belong to the previous one (きょう = きょ + う).
  function morae(kana) {
    const out = [];
    for (const ch of kana) {
      if (/[ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ]/.test(ch) && out.length) out[out.length - 1] += ch;
      else out.push(ch);
    }
    return out;
  }

  // Pitch accent with the downstep position (0: heiban, 1: atamadaka...): high morae are overlined, ꜜ marks the drop.
  // Colored by its pattern (lookup.py), as on the cards.
  function pitchGraph(reading, position, pattern) {
    if (typeof position !== "number") return el("span", { class: "text-nowrap", text: `${reading} ${position}` });
    const box = el("span", {
      class: `text-nowrap${pattern ? ` mc-pitch-${pattern}` : ""}`,
      title: `${translate("mining.pitch_accent")} [${position}]${pattern ? `: ${pattern}` : ""}`,
      lang: "ja",
    });
    morae(reading).forEach((mora, index) => {
      const ordinal = index + 1;
      const high = position === 0 ? ordinal > 1 : position === 1 ? ordinal === 1 : ordinal > 1 && ordinal <= position;
      box.append(el("span", { class: high ? "mc-high" : "mc-low", text: mora }));
      if (ordinal === position) box.append(el("span", { class: "text-primary-emphasis", text: "ꜜ" }));
    });
    box.append(el("span", { class: "opacity-75 ms-1", text: `[${position}]` }));
    return box;
  }

  // The card creator lets the user pick the card's pitch accent among the dictionaries' ones, drawn as in the popup, or none.
  // The card gets the downstep position, with a k for a verb or an i-adjective that drops (pitch_accent.py).
  let pitchPickers = 0;
  function pitchPicker(entry) {
    const choices = [];
    for (const pronunciationItem of entry.pronunciations || []) {
      const reading =
        pronunciationItem.reading || (entry.reading !== entry.expression ? entry.reading : entry.expression);
      (pronunciationItem.pitches || []).forEach((position, index) => {
        const pattern = pronunciationItem.patterns ? pronunciationItem.patterns[index] : "";
        // A position past the reading's last mora is a dictionary's mistake.
        if (typeof position !== "number" || !pattern || choices.some((choice) => choice.position === position)) return;
        choices.push({ position, reading, pattern, dictionary: pronunciationItem.dictionary });
      });
    }
    if (!choices.length) return null;
    const name = `mc-pitch-choice-${++pitchPickers}`;
    const root = el("div", {
      class: "d-flex flex-wrap gap-2",
      role: "radiogroup",
      "aria-label": translate("mining.pitch_accent"),
    });
    let value = "";
    const option = (marker, label, title, checked) => {
      const id = `${name}-${marker || "none"}`;
      const input = el("input", {
        type: "radio",
        class: "btn-check",
        name,
        id,
        checked,
        onchange: () => (value = marker),
      });
      root.append(input, el("label", { class: "mc-pitch-choice", for: id, title }, label));
      if (checked) value = marker;
    };
    choices.forEach((choice, index) => {
      const marker = `${entry.conjugated && choice.position > 0 ? "k" : ""}${choice.position}`;
      const label = [pitchGraph(choice.reading, choice.position, choice.pattern)];
      if (choice.pattern) label.push(el("span", { class: "small text-body-secondary ms-2", text: choice.pattern }));
      option(marker, label, choice.dictionary, index === 0);
    });
    option(
      "",
      el("span", { class: "text-body-secondary", text: translate("common.none") }),
      translate("mining.no_pitch_accent"),
      false,
    );
    return { root, value: () => value };
  }

  function pronunciation(pronunciationItem, entry) {
    const reading =
      pronunciationItem.reading || (entry.reading !== entry.expression ? entry.reading : entry.expression);
    const wrap = el("span", { class: "d-inline-flex align-items-baseline gap-2", title: pronunciationItem.dictionary });
    if (pronunciationItem.pitches)
      pronunciationItem.pitches.forEach((position, index) => {
        wrap.append(pitchGraph(reading, position, pronunciationItem.patterns ? pronunciationItem.patterns[index] : ""));
      });
    if (pronunciationItem.ipa)
      for (const ipa of pronunciationItem.ipa) wrap.append(el("span", { class: "opacity-75", text: ipa }));
    return wrap;
  }

  // The `selected` argument is the length of text selected from scan.start, looked up as a whole even without definitions.
  async function lookupScan(scan, anchorRect, selected = 0) {
    const token = ++lookupToken;
    const query = scan.text.slice(scan.start, scan.start + (selected || SCAN_CHARS));
    let data;
    try {
      data = await api("/api/dict/lookup", {
        language: scan.language,
        text: query,
        ...(selected ? { exact: true } : {}),
      });
    } catch (err) {
      toast(err.message, "error");
      return;
    }
    if (token !== lookupToken) return;
    const length = selected || (data.entries.length ? data.entries[0].length : 1);
    const range = highlight(scan, length);
    const rect = range ? range.getBoundingClientRect() : anchorRect;
    current = {
      language: data.language,
      entries: data.entries,
      anchorRect: rect,
      sentence: sentenceAround(scan.text, scan.start, length),
      node: scan.chars[scan.start].node,
    };
    if (options.expandSentence) current.sentence = options.expandSentence(current.node, current.sentence);
    renderEntries(data, data.language);
    placePopup(rect);
    popup.scrollTop = 0;
    if (options.onLookup) options.onLookup();
    prefetchCard(data.language, data.entries, current.sentence, current.node);
  }

  // The card of a word of the page, as if the user had looked it up and clicked Card. `element` holds the word alone.
  async function makeCard(element) {
    const node = element.firstChild;
    const { text, chars } = blockText(element.closest(BLOCK));
    const start = chars.findIndex((character) => character.node === node);
    if (start < 0) return;
    const scan = { text, chars, start, language: options.getLanguage() };
    await lookupScan(scan, element.getBoundingClientRect(), node.data.length);
    if (current && current.node === node && current.entries.length) openCreator(current.entries[0], current.language);
  }

  // Lookup of a word clicked inside a definition (cross reference).
  async function lookupText(text, anchorRect) {
    const language = current ? current.language : options.getLanguage();
    const sentence = current ? current.sentence : { text: "", before: "", word: text, after: "" };
    const token = ++lookupToken;
    const data = await api("/api/dict/lookup", { language, text }).catch((err) => {
      toast(err.message, "error");
      return null;
    });
    if (!data || token !== lookupToken) return;
    current = {
      language: data.language,
      entries: data.entries,
      anchorRect,
      sentence,
      node: current ? current.node : null,
    };
    renderEntries(data, data.language);
    placePopup(anchorRect);
  }

  // This section handles card creator.

  let creator = null;

  // `take(key, piece)`: whether the card takes a piece of a block.
  function definitionHtml(blocks, take) {
    const box = document.createElement("div");
    const taken = keepPieces(blocks, take);
    for (const [key] of BLOCKS) if (taken[key].some((piece) => !piece.reading)) box.append(blockNode(key, taken[key]));
    // A sense's tags are shown only when they change from the sense before, since JMdict gives "v1 vt" to each sense of 食べる.
    for (const list of box.querySelectorAll("ol")) {
      let before = null;
      for (const item of list.children) {
        const tags = [...item.children].filter((node) => node.matches(".badge"));
        // Tags are compared within a dictionary, since the same tags from another dictionary are its own.
        const names = tags.length ? `${item.dataset.dict} ${tags.map((tag) => tag.textContent).join(" ")}` : "";
        if (names && names === before)
          for (const tag of tags) {
            tag.nextSibling?.nodeType === Node.TEXT_NODE && tag.nextSibling.remove();
            tag.remove();
          }
        before = names;
      }
    }
    for (const node of box.querySelectorAll("[data-dict]")) node.removeAttribute("data-dict");
    // A tag's name replaces its code, which the popup explains on hover, such as "Ichidan verb" for v1.
    for (const tag of box.querySelectorAll(".badge[title]")) if (tag.title.length <= 40) tag.textContent = tag.title;
    for (const img of box.querySelectorAll("img")) img.remove();
    for (const node of box.querySelectorAll("[data-query]")) {
      node.removeAttribute("href");
      node.removeAttribute("data-query");
    }
    for (const node of box.querySelectorAll("[class]")) node.removeAttribute("class");
    return box.innerHTML;
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }

  function readFile(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve({ data: reader.result, name: file.name });
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }

  // A field's label in the card creator, and a drop zone while files are dragged over it.
  const LABEL = "mc-creator-label";
  const DRAG_OVER = "mc-drag-over";

  // The browser's own audio player has no room for its controls here, so the recording has a button, a track and its length.
  function audioPlayer(src) {
    const audio = el("audio", { src });
    const button = el(
      "button",
      { type: "button", class: "mc-round mc-audio-play", "aria-label": translate("mining.play") },
      icon("play-fill"),
    );
    const track = el("input", {
      type: "range",
      class: "mc-track",
      min: "0",
      max: "0",
      step: "any",
      value: "0",
      "aria-label": translate("live.position_in_recording"),
    });
    const length = el("span", { class: "mc-audio-length" });
    const show = () => {
      const duration = Number.isFinite(audio.duration) ? audio.duration : 0;
      track.max = String(duration);
      track.value = String(audio.currentTime);
      track.style.setProperty("--filled", `${duration ? (audio.currentTime / duration) * 100 : 0}%`);
      const seconds = Math.round(audio.paused && !audio.currentTime ? duration : audio.currentTime);
      length.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
      button.firstChild.className = `bi bi-${audio.paused ? "play-fill" : "pause-fill"}`;
      button.setAttribute("aria-label", audio.paused ? translate("mining.play") : translate("mining.pause"));
    };
    for (const type of ["loadedmetadata", "timeupdate", "play", "pause", "ended"]) audio.addEventListener(type, show);
    audio.addEventListener("error", () => {
      length.textContent = translate("mining.audio_cant_play");
    });
    button.addEventListener("click", () => {
      if (audio.paused) audio.play().catch((err) => toast(err.message, "error"));
      else audio.pause();
    });
    track.addEventListener("input", () => {
      audio.currentTime = Number(track.value);
    });
    show();
    return el("div", { class: "mc-audio" }, audio, button, track, length);
  }

  function mediaSlot(kind, label, accept) {
    const state = { value: null };
    const preview = el("div", { class: "mc-media-preview" });
    const input = el("input", { type: "file", accept, hidden: true });
    const url = el("input", {
      type: "url",
      placeholder: translate("mining.or_paste_link"),
      class: "form-control form-control-sm",
      "aria-label": translate("mining.link_aria", { label }),
    });
    // An empty image slot shows where to drop one.
    const empty =
      kind === "image"
        ? el(
            "button",
            { type: "button", class: "mc-media-empty", onclick: () => input.click() },
            icon("image"),
            translate("mining.drop_or_paste_image"),
          )
        : null;
    const render = () => {
      // A recording that is replaced would keep playing.
      for (const audio of preview.querySelectorAll("audio")) audio.pause();
      preview.replaceChildren();
      if (empty) empty.hidden = Boolean(state.value);
      if (!state.value) return;
      const src = state.value.data || state.value.url;
      // A recording found online shows its origin, which goes away when the recording is removed or replaced.
      if (state.value.source)
        preview.append(
          el("span", {
            class: "form-text m-0",
            text: translate("mining.found_audio_from", { source: state.value.source }),
          }),
        );
      preview.append(
        state.value.wave
          ? el("span", { class: "form-text m-0", text: translate("mining.span_chosen") })
          : kind === "image"
            ? el("img", { src, alt: "", class: "img-fluid" })
            : audioPlayer(src),
        el(
          "button",
          {
            type: "button",
            class: "btn btn-sm btn-link link-danger p-0 align-self-start",
            onclick: () => {
              state.value = null;
              url.value = "";
              render();
            },
          },
          ...withIcon("x-lg", translate("common.remove")),
        ),
      );
    };
    const set = async (file) => {
      if (!file) return;
      if (file.size > 30 * 1024 * 1024) return toast(translate("mining.files_limited"), "error");
      state.value = await readFile(file);
      render();
    };
    input.addEventListener("change", () => {
      set(input.files[0]);
      input.value = "";
    });
    const setValue = (value) => {
      state.value = value;
      render();
    };
    url.addEventListener("change", () => {
      const value = url.value.trim();
      state.value = /^https?:\/\//.test(value) ? { url: value } : null;
      render();
    });
    const zone = el(
      "div",
      { class: "mc-inset mc-creator-media", "data-kind": kind },
      el(
        "div",
        { class: "d-flex align-items-center justify-content-between gap-2" },
        el("strong", { text: label }),
        el(
          "button",
          { type: "button", class: "btn btn-sm btn-outline-secondary", onclick: () => input.click() },
          translate("mining.choose_file"),
        ),
        input,
      ),
      empty,
      preview,
      url,
    );
    zone.addEventListener("dragover", (event) => {
      event.preventDefault();
      zone.classList.add(DRAG_OVER);
    });
    zone.addEventListener("dragleave", () => zone.classList.remove(DRAG_OVER));
    zone.addEventListener("drop", (event) => {
      event.preventDefault();
      zone.classList.remove(DRAG_OVER);
      const file = event.dataTransfer.files[0];
      if (file) set(file);
      else {
        const link = event.dataTransfer.getData("text/uri-list") || event.dataTransfer.getData("text/plain");
        if (/^https?:\/\//.test(link)) {
          url.value = link.trim();
          url.dispatchEvent(new Event("change"));
        }
      }
    });
    return { zone, state, set, setValue, preview };
  }

  // A voice reading the card's sentence (Edge-TTS), for sentences without audio (and words without a recording).
  // The voice set in the settings is picked first; ready resolves to it ("" when sentences aren't read automatically).
  function ttsRow(language, getText, slot) {
    const select = el("select", {
      class: "form-select form-select-sm",
      "aria-label": translate("mining.voice"),
      disabled: true,
    });
    const button = el("button", {
      type: "button",
      class: "btn btn-sm btn-outline-secondary text-nowrap",
      text: translate("mining.generate"),
      disabled: true,
    });
    const row = el(
      "div",
      { class: "d-flex align-items-center gap-2" },
      el("span", { class: `${LABEL} text-nowrap`, text: translate("mining.read_by") }),
      select,
      button,
    );
    let available = false;
    const ready = api(`/api/tts/voices?language=${encodeURIComponent(language)}`)
      .then(({ voices, default: fallback, chosen }) => {
        if (!voices.length) {
          row.hidden = true;
          return "";
        }
        available = true;
        for (const voice of voices)
          select.append(el("option", { value: voice.id, text: MiningCatI18n.message(voice.label) }));
        select.value = chosen || fallback;
        select.disabled = button.disabled = false;
        return chosen;
      })
      .catch(() => {
        row.hidden = true;
        return "";
      });
    const generate = async () => {
      const text = getText().trim();
      if (!text) return toast(translate("mining.nothing_to_read"), "info");
      button.disabled = true;
      button.textContent = translate("mining.generating");
      try {
        const audio = await api("/api/tts", { language, text, voice: select.value });
        if (row.isConnected) slot.setValue({ data: audio.data, name: audio.name });
        if (audio.notice) toast(audio.notice, "info");
      } catch (err) {
        toast(err.message, "error");
      } finally {
        button.disabled = false;
        button.textContent = translate("mining.generate");
      }
    };
    button.addEventListener("click", generate);
    return { row, ready, generate, available: () => available };
  }

  // For a video, the sentence's audio span is chosen on its waveform, starting with the lines plus the settings' margins and some context.
  // The user drags an edge or a new span, or moves a focused edge with ← →, and the moved edge is played.
  // A click plays from there, and `range` is {start, end, before, after} in seconds.
  // The card's audio is cut from the chosen span only when the card is made, so the slot holds {wave: true} until then.
  const WAVE_CONTEXT_S = 2.5;
  const WAVE_MAX_S = 170;
  const WAVE_MIN_SPAN_S = 0.1;
  const WAVE_EDGE_PLAY_S = 1.2;
  const WAVE_GRAB_PX = 10;

  function waveSpans(range) {
    const initial = { start: Math.max(0, range.start - range.before), end: range.end + range.after };
    return {
      initial,
      win: { start: Math.max(0, initial.start - WAVE_CONTEXT_S), end: initial.end + WAVE_CONTEXT_S },
      key: range.key || "",
    };
  }

  // The audio of a span, fetched once: from the lookup on, so that it's ready when the card creator opens.
  // {blob} plays it, {buffer} (decoded) draws it.
  const waveCache = new Map();
  function waveAudio(start, end, recording = "") {
    const key = `${recording}@${start.toFixed(3)}-${end.toFixed(3)}`;
    if (!waveCache.has(key)) {
      if (waveCache.size >= 6) waveCache.delete(waveCache.keys().next().value);
      const decoded = options
        .audioSpan(start, end, "wav")
        .then((wav) => fetch(wav.data))
        .then((res) => res.blob())
        .then(async (blob) => ({
          blob,
          buffer: await new OfflineAudioContext(1, 1, 16000).decodeAudioData(await blob.arrayBuffer()),
        }));
      decoded.catch(() => waveCache.delete(key));
      waveCache.set(key, decoded);
    }
    return waveCache.get(key);
  }

  function hasWave() {
    return Boolean(
      options.sentenceRange &&
        options.audioSpan &&
        options.hasAudio &&
        options.hasAudio() &&
        window.OfflineAudioContext,
    );
  }

  function prefetchWave(sentence, node) {
    if (!sentence.text || !node || !hasWave()) return;
    const range = options.sentenceRange(sentence.text, node);
    if (!range) return;
    const { win, key } = waveSpans(range);
    waveAudio(win.start, win.end, key).catch(() => {});
  }

  function waveEditor(range, slot) {
    const { initial, win, key } = waveSpans(range);
    const sel = { ...initial };
    let buffer = null,
      layers = null,
      colors = null,
      playing = null,
      keyTimer = null,
      frame = 0,
      boxRect = null;
    // Played by an <audio>, as the video is: Safari's Web Audio takes seconds to start.
    let media = null;

    const canvas = el("canvas", { class: "mc-wave-canvas", "aria-hidden": "true" });
    const handle = (label) =>
      el("div", { class: "mc-wave-handle", role: "slider", tabindex: "0", "aria-label": label });
    const startHandle = handle(translate("mining.audio_start"));
    const endHandle = handle(translate("mining.audio_end"));
    const box = el(
      "div",
      { class: "mc-wave-box loading", title: translate("mining.wave_hint") },
      canvas,
      startHandle,
      endHandle,
    );
    const message = el("p", { class: "form-text m-0", text: translate("mining.loading_waveform") });
    const play = el(
      "button",
      { type: "button", class: "btn btn-sm btn-outline-secondary", disabled: true },
      ...withIcon("play-fill", translate("mining.play")),
    );
    const info = el("span", { class: "small text-body-secondary flex-grow-1 font-monospace" });
    const reset = el("button", {
      type: "button",
      class: "btn btn-sm btn-outline-secondary",
      text: translate("player.reset"),
      disabled: true,
      title: translate("mining.subtitles_span_margins"),
    });
    const wider = el("button", {
      type: "button",
      class: "btn btn-sm btn-outline-secondary",
      text: translate("mining.more_context"),
      disabled: true,
      title: translate("mining.more_each_side", { count: WAVE_CONTEXT_S }),
    });
    const root = el(
      "div",
      { class: "d-flex flex-column gap-2" },
      box,
      message,
      el("div", { class: "d-flex flex-wrap align-items-center gap-2" }, play, info, reset, wider),
    );

    const duration = () => (buffer ? buffer.duration : win.end - win.start);
    const share = (time) => (time - win.start) / duration();
    const timeAt = (clientX, rect) =>
      win.start + Math.min(1, Math.max(0, (clientX - rect.left) / rect.width)) * duration();
    const clock = (seconds) => `${Math.floor(seconds / 60)}:${(seconds % 60).toFixed(2).padStart(5, "0")}`;

    // The waveform drawn once in each colour (on resize); a frame only copies them, the chosen span from the bright one.
    function paintLayers() {
      const { width, height } = canvas;
      layers = null;
      if (!buffer || !width) return;
      const css = getComputedStyle(box);
      colors = {
        accent: css.getPropertyValue("--bs-primary").trim() || "#ff8c42",
        dim: css.getPropertyValue("--bs-secondary-color").trim() || "#888",
        fg: css.getPropertyValue("--bs-body-color").trim() || "#000",
      };
      const data = buffer.getChannelData(0);
      const peaks = new Float32Array(width);
      let top = 0;
      for (let column = 0; column < width; column++) {
        const from = Math.floor((column * data.length) / width),
          to = Math.floor(((column + 1) * data.length) / width);
        let peak = 0;
        for (let index = from; index < to; index++) {
          const sample = data[index] < 0 ? -data[index] : data[index];
          if (sample > peak) peak = sample;
        }
        peaks[column] = peak;
        if (peak > top) top = peak;
      }
      const scale = top > 0 ? (height / 2 - 2) / top : 0; // Quiet audio is scaled up to fill the height too.
      layers = {};
      for (const name of ["dim", "accent"]) {
        const layer = document.createElement("canvas");
        layer.width = width;
        layer.height = height;
        const context = layer.getContext("2d");
        context.fillStyle = colors[name];
        context.beginPath();
        for (let column = 0; column < width; column++) {
          const barHeight = Math.max(0.5, peaks[column] * scale);
          context.rect(column, height / 2 - barHeight, 1, barHeight * 2);
        }
        context.fill();
        layers[name] = layer;
      }
    }

    function draw(head = null) {
      const context = canvas.getContext("2d");
      const { width, height } = canvas;
      context.clearRect(0, 0, width, height);
      if (layers) {
        const x0 = share(sel.start) * width,
          x1 = share(sel.end) * width;
        context.globalAlpha = 0.14;
        context.fillStyle = colors.accent;
        context.fillRect(x0, 0, x1 - x0, height);
        context.globalAlpha = 1;
        context.drawImage(layers.dim, 0, 0);
        context.save();
        context.beginPath();
        context.rect(x0, 0, x1 - x0, height);
        context.clip();
        context.drawImage(layers.accent, 0, 0);
        context.restore();
        // This draws the subtitles' own span.
        context.strokeStyle = colors.dim;
        context.lineWidth = devicePixelRatio;
        context.setLineDash([3 * devicePixelRatio, 3 * devicePixelRatio]);
        context.beginPath();
        for (const time of [range.start, range.end]) {
          const position = Math.round(share(time) * width) + 0.5;
          context.moveTo(position, 0);
          context.lineTo(position, height);
        }
        context.stroke();
        context.setLineDash([]);
        if (head !== null) {
          context.strokeStyle = colors.fg;
          context.beginPath();
          context.moveTo(share(head) * width, 0);
          context.lineTo(share(head) * width, height);
          context.stroke();
        }
      }
      startHandle.style.left = `${share(sel.start) * 100}%`;
      endHandle.style.left = `${share(sel.end) * 100}%`;
      for (const [handle, time] of [
        [startHandle, sel.start],
        [endHandle, sel.end],
      ]) {
        handle.setAttribute("aria-valuenow", time.toFixed(2));
        handle.setAttribute("aria-valuetext", clock(time));
      }
      info.textContent = `${clock(sel.start)} – ${clock(sel.end)} · ${MiningCatI18n.decimal(sel.end - sel.start, 1)} s`;
    }

    // At most one frame per screen refresh while dragging.
    function redraw() {
      if (frame || playing) return; // While playing, the playhead's loop does the drawing.
      frame = requestAnimationFrame(() => {
        frame = 0;
        draw();
      });
    }

    function resize() {
      const rect = box.getBoundingClientRect();
      if (!rect.width) return;
      boxRect = rect;
      canvas.width = Math.round(rect.width * devicePixelRatio);
      canvas.height = Math.round(rect.height * devicePixelRatio);
      paintLayers();
      draw();
    }
    new ResizeObserver(resize).observe(box);

    function stop() {
      if (!playing) return;
      cancelAnimationFrame(playing.frame);
      playing = null;
      media.pause();
      play.replaceChildren(...withIcon("play-fill", translate("mining.play")));
      draw();
    }

    // The <audio> starts at the window's start; it's stopped at `to` by the playhead's loop.
    function playSpan(from, to) {
      stop();
      if (!media || to - from <= 0.02) return;
      const zero = win.start;
      const run = { frame: 0 };
      playing = run;
      play.replaceChildren(...withIcon("stop-fill", translate("common.stop")));
      media.currentTime = from - zero;
      media.play().catch(() => {
        if (playing === run) stop();
      });
      const tick = () => {
        if (playing !== run) return;
        if (!root.isConnected) return stop();
        const head = zero + media.currentTime;
        if (head >= to || media.ended) return stop();
        draw(Math.max(from, head));
        run.frame = requestAnimationFrame(tick);
      };
      tick();
    }

    function release() {
      stop();
      if (media) URL.revokeObjectURL(media.src);
      media = null;
    }

    let closed = false;
    function dispose() {
      closed = true;
      release();
    }

    // The span was changed: the card takes it (again, if a file or a voice had replaced it), and its moved edge is played.
    function changed(edge) {
      if (!slot.state.value || !slot.state.value.wave) slot.setValue({ wave: true });
      if (edge === "start") playSpan(sel.start, Math.min(sel.end, sel.start + WAVE_EDGE_PLAY_S));
      else if (edge === "end") playSpan(Math.max(sel.start, sel.end - WAVE_EDGE_PLAY_S), sel.end);
      else playSpan(sel.start, sel.end);
    }

    function setEdge(edge, time) {
      if (edge === "start") sel.start = Math.max(win.start, Math.min(time, sel.end - WAVE_MIN_SPAN_S));
      else sel.end = Math.min(win.start + duration(), Math.max(time, sel.start + WAVE_MIN_SPAN_S));
    }

    function edgeNear(clientX, rect) {
      const dStart = Math.abs(share(sel.start) * rect.width - (clientX - rect.left));
      const dEnd = Math.abs(share(sel.end) * rect.width - (clientX - rect.left));
      if (Math.min(dStart, dEnd) > WAVE_GRAB_PX) return null;
      return dStart < dEnd ? "start" : "end";
    }

    // Pointer: near an edge drags it, elsewhere drags a new span; a click without moving plays from there.
    box.addEventListener("pointermove", (event) => {
      if (buffer && !event.buttons)
        box.style.cursor = edgeNear(event.clientX, boxRect || box.getBoundingClientRect()) ? "ew-resize" : "";
    });
    box.addEventListener("pointerdown", (event) => {
      if (!buffer || event.button !== 0) return;
      event.preventDefault();
      const rect = boxRect || box.getBoundingClientRect();
      const anchor = timeAt(event.clientX, rect);
      const edge =
        event.target === startHandle ? "start" : event.target === endHandle ? "end" : edgeNear(event.clientX, rect);
      if (edge) {
        stop();
        (edge === "start" ? startHandle : endHandle).focus(); // The focus lets ← → fine-tune the edge afterwards.
      }
      let moved = false;
      box.setPointerCapture(event.pointerId);
      const move = (ev) => {
        if (!edge && !moved && Math.abs(ev.clientX - event.clientX) < 3) return;
        moved = true;
        const time = timeAt(ev.clientX, rect);
        if (edge) setEdge(edge, time);
        else {
          stop();
          sel.start = Math.min(anchor, time);
          sel.end = Math.min(win.start + duration(), Math.max(anchor, time, sel.start + WAVE_MIN_SPAN_S));
        }
        redraw();
      };
      const up = () => {
        box.removeEventListener("pointermove", move);
        box.removeEventListener("pointerup", up);
        box.removeEventListener("pointercancel", up);
        if (moved) changed(edge);
        else playSpan(anchor, anchor < sel.end ? sel.end : win.start + duration());
      };
      box.addEventListener("pointermove", move);
      box.addEventListener("pointerup", up);
      box.addEventListener("pointercancel", up);
    });

    // Keyboard on an edge: ← → move it by 50 ms (Shift: 250 ms), Space or Enter plays the span.
    for (const [handle, edge] of [
      [startHandle, "start"],
      [endHandle, "end"],
    ]) {
      handle.addEventListener("keydown", (event) => {
        if (!buffer) return;
        const step = event.shiftKey ? 0.25 : 0.05;
        if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
          stop();
          setEdge(edge, sel[edge] + (event.key === "ArrowLeft" ? -step : step));
          redraw();
          clearTimeout(keyTimer);
          keyTimer = setTimeout(() => changed(edge), 350);
        } else if (event.key === " " || event.key === "Enter") {
          if (playing) stop();
          else playSpan(sel.start, sel.end);
        } else return;
        event.preventDefault();
        event.stopPropagation();
      });
    }

    play.addEventListener("click", () => (playing ? stop() : playSpan(sel.start, sel.end)));
    reset.addEventListener("click", () => {
      Object.assign(sel, initial);
      draw();
      changed(null);
    });

    // The waveform: the picture already there stays until the wider one is decoded.
    async function load() {
      wider.disabled = true;
      try {
        const decoded = await waveAudio(win.start, win.end, key);
        if (closed) return false;
        release();
        buffer = decoded.buffer;
        media = new Audio(URL.createObjectURL(decoded.blob));
        media.preload = "auto";
        media.load();
        sel.start = Math.max(win.start, sel.start);
        sel.end = Math.min(win.start + duration(), Math.max(sel.end, sel.start + WAVE_MIN_SPAN_S));
        message.hidden = true;
        box.classList.remove("loading");
        for (const handle of [startHandle, endHandle]) {
          handle.setAttribute("aria-valuemin", win.start.toFixed(2));
          handle.setAttribute("aria-valuemax", (win.start + duration()).toFixed(2));
        }
        play.disabled = reset.disabled = false;
        paintLayers();
        draw();
      } catch (err) {
        if (buffer) return toast(err.message, "error");
        message.textContent = translate("mining.no_waveform", { error: err.message });
        box.hidden = true;
        return false;
      } finally {
        // There is no more context before the start of the video or past its end.
        const atEdges = buffer && win.start === 0 && buffer.duration < win.end - win.start - 0.05;
        wider.disabled = !buffer || atEdges || win.end - win.start + 2 * WAVE_CONTEXT_S > WAVE_MAX_S;
      }
      return true;
    }

    wider.addEventListener("click", () => {
      win.start = Math.max(0, win.start - WAVE_CONTEXT_S);
      win.end += WAVE_CONTEXT_S;
      load();
    });

    draw();
    // The `loaded` promise tells whether the waveform could be shown, and cut() returns the card's audio from the chosen span.
    return { root, stop, dispose, loaded: load(), cut: () => options.audioSpan(sel.start, sel.end) };
  }

  // For Mandarin, each word of the card's sentence gets a reading chosen from the dictionaries by context.
  // A click on a word with several readings picks its next one.
  // The field() result is the sentence with each reading in brackets (你[ni3]<b>好[hao3]</b>), or "" while edited readings are not back yet.
  function sentenceReadings(language, sentenceBox, getReading) {
    const box = el("div", {
      class: "form-control mc-readings",
      lang: displayLang(language),
      "data-empty": translate("mining.reading_sentence"),
    });
    const picked = new Map(); // This maps "start:text" to the reading the user picked.
    let data = null,
      timer = 0,
      request = 0,
      stale = true;
    const key = (token) => `${token.start}:${token.text}`;
    const pinyinOf = (token) => picked.get(key(token)) || token.pinyin;

    const render = () => {
      box.replaceChildren();
      if (!data || !data.tokens.length) return;
      let pos = 0;
      for (const token of data.tokens) {
        if (token.start > pos) box.append(data.text.slice(pos, token.start));
        const pinyin = pinyinOf(token);
        const choice = token.choices.find((choice) => choice.pinyin === pinyin);
        let node = el("ruby", {}, token.text, el("rt", { text: choice ? choice.display : pinyin }));
        if (token.choices.length > 1) {
          node = el(
            "button",
            {
              type: "button",
              class: picked.has(key(token)) ? "mc-changed" : null,
              title: translate("mining.click_next_reading", {
                readings: token.choices.map((choice) => choice.display).join(" · "),
              }),
            },
            node,
          );
          node.addEventListener("click", () => {
            const index = token.choices.findIndex((choice) => choice.pinyin === pinyin);
            const next = token.choices[(index + 1) % token.choices.length].pinyin;
            if (next === token.pinyin) picked.delete(key(token));
            else picked.set(key(token), next);
            render();
          });
        }
        box.append(token.target ? el("b", {}, node) : node);
        pos = token.end;
      }
      if (pos < data.text.length) box.append(data.text.slice(pos));
    };

    const refresh = async () => {
      const id = ++request;
      try {
        const result = await api("/api/sentence/readings", {
          language,
          sentence: sentenceBox.innerHTML,
          reading: getReading(),
        });
        if (id !== request) return;
        data = result;
        stale = false;
        box.dataset.empty = translate("mining.no_sentence");
      } catch (err) {
        if (id !== request) return;
        data = null;
        box.dataset.empty = err.message;
      }
      render();
    };
    const schedule = () => {
      stale = true;
      clearTimeout(timer);
      timer = setTimeout(refresh, 400);
    };

    const field = () => {
      if (stale || !data || !data.tokens.length) return "";
      let out = "",
        pos = 0;
      for (const token of data.tokens) {
        out += escapeHtml(data.text.slice(pos, token.start));
        const pinyin = pinyinOf(token);
        const word = escapeHtml(token.text) + (pinyin ? `[${pinyin}]` : "");
        out += token.target ? `<b>${word}</b>` : word;
        pos = token.end;
      }
      return (out + escapeHtml(data.text.slice(pos))).replace(/\n/g, "<br>");
    };

    sentenceBox.addEventListener("input", schedule);
    refresh();
    return { box, field, schedule };
  }

  // The hanja of the card: the user chooses among those of the homonyms (사과 is 沙果 or 謝過), since a card has only one of them.
  function hanjaPicker(entry) {
    const choices = entry.hanja_choices || [];
    if (choices.length < 2) return { select: null, value: () => (choices.length ? choices[0].hanja : "") };
    const select = el("select", { class: "form-select" });
    select.append(
      new Option(translate("mining.choose_hanja"), ""),
      ...choices.map(
        ({ hanja, meanings }, index) =>
          new Option(`${hanja || translate("mining.without_hanja")} (${meanings.join(" / ")})`, String(index)),
      ),
    );
    return { select, value: () => (select.value ? choices[Number(select.value)].hanja : "") };
  }

  async function openCreator(entry, language) {
    const ctx = current;
    hidePopup();
    if (creator) creator.modal.hide();
    const sentence = ctx ? ctx.sentence : { text: "", before: "", word: entry.source, after: "" };
    const blocks = definitionBlocks(entry, language);
    const present = BLOCKS.filter(([key]) => blocks[key].some((piece) => !piece.reading));
    // Each block follows its dictionaries' choice (Settings › Dictionaries) until its box is ticked or unticked.
    const defaults = cardDefaults(blocks);
    const forced = {};
    const take = (key, piece) => forced[key] ?? defaults(key, piece);
    const taken = (key) => blocks[key].some((piece) => !piece.reading && take(key, piece));

    const word = el("input", { type: "text", class: "form-control", value: entry.form, lang: displayLang(language) });
    const reading = el("input", {
      type: "text",
      class: "form-control",
      value: entry.reading !== entry.form ? entry.display_reading || entry.reading : "",
      lang: displayLang(language),
    });
    const definition = el("div", {
      class: "form-control mc-editable",
      contenteditable: "true",
      role: "textbox",
      "aria-multiline": "true",
    });
    definition.innerHTML = definitionHtml(blocks, take);
    const sentenceBox = el("div", {
      class: "form-control mc-editable",
      contenteditable: "true",
      role: "textbox",
      lang: displayLang(language),
    });
    sentenceBox.innerHTML = sentence.text
      ? `${escapeHtml(sentence.before)}<b>${escapeHtml(sentence.word)}</b>${escapeHtml(sentence.after)}`.replace(
          /\n/g,
          "<br>",
        )
      : "";
    const readings =
      language === "zh" ? sentenceReadings(language, sentenceBox, () => reading.value.trim() || entry.reading) : null;
    if (readings) reading.addEventListener("input", readings.schedule);
    const translation = el("textarea", { class: "form-control", rows: "2", placeholder: translate("mining.optional") });
    const notes = el("textarea", { class: "form-control", rows: "2", placeholder: translate("mining.optional") });
    const freq = frequencyText(entry);
    const frequencyInput = el("input", {
      type: "text",
      class: "form-control",
      value: entry.frequency_rank ? String(entry.frequency_rank) : "",
      placeholder: entry.frequency_list ? translate("mining.not_in_the_list") : translate("mining.no_frequency_list"),
      title: freq ? freq.title : "",
    });
    const pitch = language === "ja" ? pitchPicker(entry) : null;
    const hanja = hanjaPicker(entry);
    const source = el("input", {
      type: "text",
      class: "form-control",
      value: options.getSource ? options.getSource(ctx && ctx.node) : "",
    });
    const tags = el("input", { type: "text", class: "form-control", placeholder: translate("mining.space_separated") });
    const image = mediaSlot("image", translate("mining.image"), "image/*");
    const audio = mediaSlot("audio", translate("mining.word_audio"), "audio/*");
    const wordTts = ttsRow(language, () => word.value, audio);
    wordTts.row.hidden = true; // The row is shown once the recordings are looked up.
    audio.zone.insertBefore(wordTts.row, audio.preview);
    const sentenceAudio = mediaSlot("sentence_audio", translate("mining.sentence_audio"), "audio/*,video/*");
    const range = sentence.text && ctx && ctx.node && hasWave() ? options.sentenceRange(sentence.text, ctx.node) : null;
    const wave = range ? waveEditor(range, sentenceAudio) : null;
    if (wave) {
      sentenceAudio.zone.insertBefore(wave.root, sentenceAudio.preview);
      sentenceAudio.setValue({ wave: true });
    }
    const tts = ttsRow(language, () => boxText(sentenceBox), sentenceAudio);
    sentenceAudio.zone.insertBefore(tts.row, sentenceAudio.preview);

    const dictChoice = el("div", { class: "mc-creator-choice" });
    for (const [key, label] of present) {
      const box = el("input", { type: "checkbox", class: "form-check-input", checked: taken(key) });
      box.addEventListener("change", () => {
        forced[key] = box.checked;
        definition.innerHTML = definitionHtml(blocks, take);
      });
      dictChoice.append(
        el(
          "label",
          { class: "form-check form-check-inline" },
          box,
          el("span", {
            class: "form-check-label",
            text: key === "monolingual" ? MONOLINGUAL[language] || label : label,
          }),
        ),
      );
    }

    const target = el("p", { class: "small text-body-secondary m-0" });
    api("/api/anki/config")
      .then(({ config }) => {
        const setup = config.notes[language];
        target.replaceChildren(
          setup && setup.deck && setup.model
            ? `${setup.deck} · ${setup.model}`
            : el(
                "span",
                {},
                translate("mining.no_note_type") + " ",
                el("a", { href: "/settings/#anki", target: "_blank", text: translate("common.set_it_up") }),
                translate("mining.card_will_wait"),
              ),
        );
      })
      .catch(() => {});

    const caption = (text, hint) =>
      el("span", { class: LABEL }, text, hint ? el("small", { class: "fw-normal", text: hint }) : null);
    const field = (text, control, hint) => el("label", { class: "d-block" }, caption(text, hint), control);
    const status = el("p", { class: "small text-body-secondary me-auto my-0", role: "status" });
    const send = el(
      "button",
      { type: "button", class: "btn btn-primary" },
      ...withIcon("send", translate("mining.add_to_anki")),
    );
    const later = el("button", {
      type: "button",
      class: "btn btn-outline-secondary",
      text: translate("common.save_for_later"),
    });
    const cancel = el("button", {
      type: "button",
      class: "btn btn-outline-secondary",
      "data-bs-dismiss": "modal",
      text: translate("common.cancel"),
    });

    const dialog = el(
      "div",
      { class: "modal mc-creator", tabindex: "-1", "aria-labelledby": "mc-creator-title" },
      el(
        "div",
        { class: "modal-dialog modal-dialog-centered modal-dialog-scrollable modal-fullscreen-lg-down" },
        el(
          "div",
          { class: "modal-content" },
          el(
            "div",
            { class: "modal-header" },
            el(
              "div",
              {},
              el("h2", { class: "modal-title", id: "mc-creator-title", text: translate("mining.new_card") }),
              target,
            ),
            el("button", {
              type: "button",
              class: "btn-close",
              "data-bs-dismiss": "modal",
              "aria-label": translate("common.close"),
            }),
          ),
          el(
            "div",
            { class: "modal-body" },
            el(
              "div",
              { class: "row g-4" },
              el(
                "div",
                { class: "col-lg-7 vstack gap-3" },
                el(
                  "div",
                  { class: "row g-2" },
                  el("div", { class: "col-sm" }, field(translate("mining.field_word"), word)),
                  el("div", { class: "col-sm" }, field(translate("mining.field_reading"), reading)),
                  el(
                    "div",
                    { class: "col-sm-3" },
                    field(
                      translate("mining.field_frequency"),
                      frequencyInput,
                      freq && freq.frequent ? translate("mining.star_frequent") : translate("mining.rank_hint"),
                    ),
                  ),
                ),
                hanja.select ? field(translate("mining.field_hanja"), hanja.select) : null,
                pitch
                  ? el("div", {}, caption(translate("mining.pitch_accent"), translate("mining.the_cards")), pitch.root)
                  : null,
                el(
                  "div",
                  {},
                  field(translate("mining.field_definition"), definition),
                  dictChoice.childNodes.length > 1 ? dictChoice : null,
                ),
                field(translate("mining.field_sentence"), sentenceBox),
                readings
                  ? el(
                      "div",
                      {},
                      caption(translate("mining.field_readings"), translate("mining.readings_hint")),
                      readings.box,
                    )
                  : null,
                field(translate("mining.field_sentence_translation"), translation),
                field(translate("mining.field_notes"), notes),
                el(
                  "div",
                  { class: "row g-2" },
                  el("div", { class: "col-sm" }, field(translate("mining.field_source"), source)),
                  el("div", { class: "col-sm" }, field(translate("mining.field_tags"), tags)),
                ),
              ),
              el("div", { class: "col-lg-5 vstack gap-3" }, image.zone, audio.zone, sentenceAudio.zone),
            ),
          ),
          el("div", { class: "modal-footer" }, status, cancel, later, send),
        ),
      ),
    );
    document.body.append(dialog);
    // A static backdrop keeps a click beside the dialog from losing the card.
    const modal = new bootstrap.Modal(dialog, { backdrop: "static" });
    creator = { dialog, modal };

    dialog.addEventListener("paste", (event) => {
      const file = [...((event.clipboardData && event.clipboardData.files) || [])].find((file) =>
        file.type.startsWith("image/"),
      );
      if (file && !event.target.closest(".mc-editable, input, textarea")) {
        event.preventDefault();
        image.set(file);
      } else if (file && event.target.closest(".mc-editable")) {
        // Images pasted in the text fields go to the image slot instead.
        event.preventDefault();
        image.set(file);
      }
    });
    dialog.addEventListener("dragover", (event) => event.preventDefault());
    dialog.addEventListener("drop", (event) => {
      if (event.target.closest(".mc-creator-media")) return;
      event.preventDefault();
      const file = event.dataTransfer.files[0];
      if (!file) return;
      if (file.type.startsWith("image/")) image.set(file);
      else if (file.type.startsWith("audio/") || file.type.startsWith("video/"))
        (audio.state.value ? sentenceAudio : audio).set(file);
    });
    dialog.addEventListener("hidden.bs.modal", () => {
      if (wave) wave.dispose();
      modal.dispose();
      dialog.remove();
      if (creator && creator.dialog === dialog) creator = null;
    });

    const submit = async (sendNow) => {
      send.disabled = later.disabled = true;
      status.textContent = sendNow ? translate("mining.sending_to_anki") : translate("mining.saving");
      const media = {};
      if (image.state.value) media.image = image.state.value;
      if (audio.state.value) media.audio = audio.state.value;
      if (sentenceAudio.state.value) media.sentence_audio = sentenceAudio.state.value;
      if (wave && media.sentence_audio && media.sentence_audio.wave) {
        wave.stop();
        try {
          media.sentence_audio = await wave.cut();
        } catch (err) {
          status.textContent = err.message;
          send.disabled = later.disabled = false;
          return;
        }
      }
      try {
        const { card } = await api("/api/cards", {
          language,
          send: sendNow,
          tags: tags.value,
          key_reading: entry.status_reading || (entry.reading !== entry.expression ? entry.reading : ""),
          origin: cardOrigin(),
          recommended: inRecommended(ctx && ctx.node),
          fields: {
            word: word.value.trim(),
            reading: reading.value.trim(),
            definition: definition.innerHTML,
            sentence: sentenceBox.innerHTML,
            sentence_translation: translation.value,
            notes: notes.value,
            source: source.value,
            frequency: frequencyInput.value.trim(),
            pitch: pitch ? pitch.value() : "",
            sentence_readings: readings ? readings.field() : "",
            // The hanja are those of the word looked up, not of another one typed in its place.
            hanja: word.value.trim() === entry.form ? hanja.value() : "",
          },
          media,
        });
        modal.hide();
        // Another card of the word leaves its status as it was, known for example.
        const wordStatus = card.word_status || "learning";
        updateColour(card.expression, wordStatus);
        if (options.onStatusChange) options.onStatusChange(card.expression, wordStatus);
        if (options.onCard) options.onCard(card, ctx && ctx.node);
        if (card.status === "sent" && card.duplicate)
          toast(translate("mining.added_duplicate", { expression: card.expression }), "warning");
        else if (card.status === "sent") toast(translate("mining.added_to_anki"), "success");
        else if (card.status === "failed")
          toast(translate("mining.anki_refused", { error: MiningCatI18n.message(card.error) }), "error");
        else if (card.error && !/reachable/.test(card.error))
          toast(translate("mining.saved_not_sent", { error: MiningCatI18n.message(card.error) }), "info");
        else toast(sendNow ? translate("mining.anki_unreachable") : translate("mining.saved_next_sync"), "info");
      } catch (err) {
        status.textContent = err.message;
        send.disabled = later.disabled = false;
      }
    };
    send.addEventListener("click", () => submit(true));
    later.addEventListener("click", () => submit(false));
    modal.show();
    word.focus();

    if (options.getImage && ctx && ctx.node) {
      Promise.resolve(options.getImage(ctx.node))
        .then((shot) => {
          if (shot && !image.state.value && dialog.isConnected) image.setValue(shot);
        })
        .catch(() => {});
    }

    // The word's recording comes from an online source when one has it, and the user can pick another.
    // Without one, or offline, the settings' voice reads the word, as it does a sentence without audio.
    const showWordTts = (read) =>
      wordTts.ready.then((voice) => {
        if (!dialog.isConnected || !wordTts.available()) return;
        wordTts.row.hidden = false;
        if (read && voice && word.value.trim() && !audio.state.value) wordTts.generate();
      });
    wordAudio(entry, language)
      .catch(() => [])
      .then((sources) => {
        if (!dialog.isConnected) return;
        showWordTts(!sources.length);
        if (!sources.length) return;
        const recording = (source) => ({ url: source.url, source: source.name });
        if (!audio.state.value) audio.setValue(recording(sources[0]));
        if (sources.length < 2) return;
        const pick = el("select", { class: "form-select form-select-sm", "aria-label": translate("mining.recording") });
        sources.forEach((source, index) => {
          pick.append(el("option", { value: String(index), text: `${index + 1}. ${source.name}` }));
        });
        pick.addEventListener("change", () => {
          audio.setValue(recording(sources[Number(pick.value)]));
          audio.preview
            .querySelector("audio")
            ?.play()
            .catch(() => {});
        });
        audio.zone.insertBefore(
          el(
            "div",
            { class: "d-flex align-items-center gap-2" },
            el("span", { class: LABEL, text: translate("mining.recording") }),
            pick,
          ),
          audio.preview,
        );
      })
      .catch(() => {});

    // A translation of the sentence: given (the second subtitles), else made offline in the language of the settings.
    const given = sentence.text ? givenTranslation(ctx && ctx.node) : null;
    if (given !== null) translation.value = given;
    else if (sentence.text) {
      translation.placeholder = translate("mining.translating");
      const text = boxText(sentenceBox);
      translateSentence(language, text)
        .then((text) => {
          if (text && !translation.value) translation.value = text;
          translation.placeholder = translate("mining.optional");
        })
        .catch((err) => {
          translation.placeholder = translate("mining.optional_no_translation", { error: err.message });
        });
    }

    // The sentence's audio is cut from the book's audio when there is one, else read by the settings' voice.
    // For a video, it is the span chosen on the waveform when the waveform can be shown.
    const bookClip = wave
      ? wave.loaded.then((shown) => {
          if (shown) return true;
          if (sentenceAudio.state.value && sentenceAudio.state.value.wave) sentenceAudio.setValue(null);
          return null;
        })
      : sentence.text && options.sentenceClip && options.hasAudio && options.hasAudio()
        ? (() => {
            const wait = el("p", { class: "form-text m-0", text: translate("mining.cutting_audio") });
            sentenceAudio.preview.append(wait);
            return options
              .sentenceClip(sentence.text, ctx && ctx.node)
              .then((clipped) => {
                wait.remove();
                if (clipped && !sentenceAudio.state.value) sentenceAudio.setValue(clipped);
                else if (!clipped)
                  sentenceAudio.preview.append(
                    el("p", { class: "form-text m-0", text: translate("mining.sentence_not_found_in_audio") }),
                  );
                return clipped;
              })
              .catch((err) => {
                wait.textContent = err.message;
                return null;
              });
          })()
        : Promise.resolve(null);
    Promise.all([bookClip, tts.ready]).then(([clipped, voice]) => {
      if (!clipped && voice && sentence.text && !sentenceAudio.state.value && dialog.isConnected) tts.generate();
    });
  }

  // This section handles keyboard.

  // While the popup is open, ↑ ↓ (or K J) pick a result, Enter or C makes a card, and A plays the word.
  // P plays the sentence, 1-4 set the status, and Esc closes.
  function selectedEntry() {
    return popup.querySelector(".mc-entry.mc-selected") || popup.querySelector(".mc-entry");
  }

  function moveSelection(step) {
    const entries = [...popup.querySelectorAll(".mc-entry")];
    if (!entries.length) return;
    const current = entries.indexOf(selectedEntry());
    const next = entries[Math.max(0, Math.min(entries.length - 1, current + step))];
    for (const entry of entries) entry.classList.toggle("mc-selected", entry === next);
    next.scrollIntoView({ block: "nearest" });
  }

  const clickIn = (selector) => () => {
    const target = selectedEntry() && selectedEntry().querySelector(selector);
    if (target) target.click();
  };
  const popupKeys = {
    Escape: hidePopup,
    ArrowDown: () => moveSelection(1),
    j: () => moveSelection(1),
    ArrowUp: () => moveSelection(-1),
    k: () => moveSelection(-1),
    Enter: clickIn(".mc-add"),
    c: clickIn(".mc-add"),
    a: clickIn(".mc-listen"),
    p: () => {
      const play = popup.querySelector(".mc-play");
      if (play) play.click();
    },
    1: clickIn(".mc-status-new"),
    2: clickIn(".mc-status-learning"),
    3: clickIn(".mc-status-known"),
    4: clickIn(".mc-status-ignored"),
  };

  // This section handles wiring.

  function attach(container, opts) {
    options = opts;
    ensurePopup();
    let down = null;
    container.addEventListener("pointerdown", (event) => {
      down = { x: event.clientX, y: event.clientY };
    });
    container.addEventListener("click", (event) => {
      if (options.getMode() !== "click" || event.button !== 0) return;
      if (event.target.closest("a")) return;
      if (down && Math.hypot(event.clientX - down.x, event.clientY - down.y) > 4) return; // A drag selects text instead of looking a word up.
      const selection = window.getSelection();
      if (selection && String(selection).length > 0) return;
      const scan = scanAt(event.clientX, event.clientY, container);
      if (!scan) {
        hidePopup();
        return;
      }
      event.stopPropagation();
      lookupScan(scan, { left: event.clientX, right: event.clientX, top: event.clientY, bottom: event.clientY });
    });
    // Shift with text selected: looks the selection up as one word, even one no dictionary has (to make a card of it).
    // Until Shift is released, hovering doesn't replace it.
    let selectionShift = false;
    document.addEventListener("keydown", (event) => {
      if (
        event.key !== "Shift" ||
        event.repeat ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        options.getMode() === "off"
      )
        return;
      if (event.target.closest && event.target.closest("input, select, textarea, [contenteditable], .modal")) return;
      const selected = selectionScan(container);
      if (!selected) return;
      selectionShift = true;
      const rect = window.getSelection().getRangeAt(0).getBoundingClientRect();
      window.getSelection().removeAllRanges(); // The lookup's highlight already shows the word.
      lookupScan(selected.scan, rect, selected.length);
    });
    document.addEventListener("keyup", (event) => {
      if (event.key === "Shift") selectionShift = false;
    });
    container.addEventListener("mousemove", (event) => {
      if (options.getMode() !== "shift" || !event.shiftKey || selectionShift) return;
      clearTimeout(hoverTimer);
      const { clientX, clientY } = event;
      hoverTimer = setTimeout(() => {
        const scan = scanAt(clientX, clientY, container);
        if (scan) lookupScan(scan, { left: clientX, right: clientX, top: clientY, bottom: clientY });
      }, 60);
    });
    document.addEventListener("mousedown", (event) => {
      if (popup && !popup.hidden && !popup.contains(event.target) && !container.contains(event.target)) hidePopup();
    });
    document.addEventListener(
      "keydown",
      (event) => {
        if (!popup || popup.hidden || event.ctrlKey || event.metaKey || event.altKey) return;
        if (event.target.closest && event.target.closest("input, select, textarea, [contenteditable], .modal")) return;
        const action = popupKeys[event.key];
        if (!action) return;
        event.stopImmediatePropagation();
        event.preventDefault();
        action();
      },
      true,
    );
  }

  // This exposes what the card creator fills a card with, for cards made without it such as a CSV import.
  // It gives the definition blocks of a language ([key, label]), an entry's chosen blocks as HTML, the recordings, and the translation.
  const cardParts = {
    definitionKinds: (language) =>
      BLOCKS.map(([key, label]) => [key, key === "monolingual" ? MONOLINGUAL[language] || label : label]),
    definitionHtml: (entry, language, keys) =>
      definitionHtml(definitionBlocks(entry, language), (key) => keys.includes(key)),
    wordAudio,
    translateSentence,
  };

  window.MiningCatMining = {
    attach,
    makeCard,
    hide: hidePopup,
    isOpen: () => Boolean(popup && !popup.hidden),
    renderGlossary,
    api,
    colourWords,
    clearColours,
    updateColour,
    analyse,
    onAnalysis,
    cardParts,
    sentenceSpans,
  };
})();
