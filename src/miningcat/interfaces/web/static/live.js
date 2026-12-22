// The Live view of the video game page: the images pushed by the capture server (interfaces/game_page/live.py).
"use strict";

// biome-ignore lint/correctness/noUnusedVariables: a global, used by the other scripts
const MiningCatLive = (() => {
  const $ = (id) => document.getElementById(id);
  const liveScreenEl = $("live-screen");
  const liveTextEl = $("live-text");
  const livePillEl = $("live-pill");
  const liveMessageEl = $("live-message");
  const liveStatsEl = $("live-stats");
  const pageHeaderEl = document.querySelector(".mc-page-header");
  let headerHeight = 0;
  const HEADER_BYTES = 16; // The header holds the image number and the capture time, as two doubles.
  const FREEZE_WAIT_MS = 1500; // This is how long to wait for a click that opens no popup.
  const READ_WAIT_MS = 10000; // This is how long reading the whole image may take.
  let popupWasOpen = false;
  const NO_SPACE = /^(ja|zh|yue|nan)/;
  const STORE_CONVERT = "miningcat-live-convert";
  let chinese = ""; // The characters shown are "traditional", "simplified", or "" for the game's own.
  const images = new WeakMap(); // This maps a block of text to the image it was looked up on.
  let options = null;
  let paused = false; // The freeze key or button pauses the view until it is pressed again.
  let frozen = null; // While a word is looked up, its image stays, as {at, opened, reading}.
  let textBlocks = []; // These are the text area's blocks, as last read.
  let drawn = 0; // This is the number of the image shown.
  let clicked = null; // This marks where the whole image is being read, as {number, x, y}.
  let noticeTimer = null;
  let coloursTimer = null;
  let socket = null,
    wanted = false,
    retry = null;
  let delays = [],
    statsAt = 0;

  // The lines can leave all the width to the game.
  function showHistory(on) {
    document.body.classList.toggle("mc-live-only", wanted && !on);
    $("live-history").hidden = !wanted;
    $("live-history").classList.toggle("active", on);
    $("live-history").setAttribute("aria-pressed", String(on));
  }

  // Over the last image when there's one (the window was closed...), instead of it before the first one.
  function say(text) {
    liveMessageEl.textContent = text || "";
  }

  function notRunning() {
    const link = document.createElement("a");
    link.href = "/games/";
    link.textContent = translate("live.open_games");
    liveScreenEl.hidden = livePillEl.hidden = true;
    liveMessageEl.replaceChildren(translate("live.capture_not_running") + " ", link);
  }

  function stats(at) {
    const now = performance.now();
    delays.push(Date.now() - at);
    if (!statsAt) statsAt = now;
    if (now - statsAt < 1000) return;
    const sorted = [...delays].sort((left, right) => left - right);
    const fps = Math.round((delays.length * 1000) / (now - statsAt));
    liveStatsEl.textContent = `${fps} fps · ${Math.round(sorted[sorted.length >> 1])} ms`;
    delays = [];
    statsAt = now;
  }

  async function draw(buffer) {
    const header = new DataView(buffer);
    const number = header.getFloat64(0),
      at = header.getFloat64(8);
    const bitmap = await createImageBitmap(new Blob([new Uint8Array(buffer, HEADER_BYTES)], { type: "image/jpeg" }));
    if (frozen) {
      bitmap.close();
      return;
    }
    const canvas = $("live-canvas");
    if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      liveScreenEl.style.setProperty("--mc-live-ratio", bitmap.width / bitmap.height);
    }
    canvas.getContext("2d", { alpha: false }).drawImage(bitmap, 0, 0);
    drawn = number;
    bitmap.close();
    const shown = !liveScreenEl.hidden;
    liveScreenEl.hidden = livePillEl.hidden = false;
    if (!shown) fit();
    say("");
    stats(at);
  }

  function connect() {
    clearTimeout(retry);
    if (!wanted) return;
    if (!liveMessageEl.textContent) say(translate("live.connecting"));
    if (!options.pageUrl()) {
      retry = setTimeout(connect, 1000);
      return;
    }
    const ws = new WebSocket(`${options.pageUrl().replace(/^http/, "ws")}live`);
    socket = ws;
    ws.binaryType = "arraybuffer";
    ws.onmessage = async (event) => {
      if (typeof event.data === "string") {
        const message = JSON.parse(event.data);
        if (message.type === "text") {
          textBlocks = message.blocks;
          if (!frozen) showText(textBlocks);
          return;
        }
        if (message.type === "freeze") {
          pause(message.on);
          return;
        }
        if (message.type === "read") {
          showWhole(message);
          return;
        }
        if (message.type === "chinese") {
          offerChinese(ws, message.target);
          return;
        }
        if (message.type === "error") {
          failed = Boolean(message.message);
          say(MiningCatI18n.message(message.message));
          return; // Only images and "idle" get an answer.
        }
      } else {
        try {
          await draw(event.data);
        } catch {
          // An unreadable image is skipped for the next one.
        }
      }
      if (ws.readyState === WebSocket.OPEN) ws.send("ok");
    };
    let opened = false,
      failed = false;
    ws.onopen = () => {
      opened = true;
      tellFocus();
      if (isFullscreen()) ws.send(JSON.stringify({ fullscreen: true }));
    };
    ws.onclose = () => {
      if (socket === ws) {
        liveStatsEl.textContent = "";
        setPaused(false);
        unfreeze();
        if (!opened) notRunning();
        else if (!failed) say(translate("live.reconnecting"));
        socket = null;
        retry = setTimeout(connect, 2000);
      }
    };
  }

  function toggle() {
    wanted = !wanted;
    $("live").hidden = !wanted;
    $("live-full").hidden = !wanted;
    $("live-freeze").hidden = !wanted;
    showHistory(true);
    setPaused(false);
    if (!wanted && isFullscreen()) document.exitFullscreen();
    $("live-toggle").classList.toggle("active", wanted);
    $("live-toggle").setAttribute("aria-pressed", String(wanted));
    liveStatsEl.textContent = "";
    $("live-convert").hidden = true;
    liveScreenEl.hidden = livePillEl.hidden = true;
    unfreeze();
    textBlocks = [];
    drawn = 0;
    showText(textBlocks);
    say("");
    delays = [];
    statsAt = 0;
    clearTimeout(retry);
    const open = socket;
    socket = null;
    if (open) open.close();
    connect();
  }

  // This section handles full screen.

  // The whole page is (the popup and the card creator are in it), with only the game shown.
  const isFullscreen = () => Boolean(document.fullscreenElement);

  function toggleFullscreen() {
    if (isFullscreen()) document.exitFullscreen();
    else if (wanted) document.documentElement.requestFullscreen().catch((err) => notice(err.message));
  }

  function onFullscreen() {
    document.body.classList.toggle("mc-live-full", isFullscreen());
    document.body.classList.remove("mc-live-header");
    headerHeight = pageHeaderEl ? pageHeaderEl.offsetHeight : 0;
    if (isFullscreen() && document.activeElement) document.activeElement.blur();
    $("live-full").setAttribute("aria-pressed", String(isFullscreen()));
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ fullscreen: isFullscreen() }));
  }

  // The header comes with the mouse at the very top, and stays while it's over it: it covers none of the game otherwise.
  function onMouse(event) {
    if (!isFullscreen()) return;
    if (event.clientY <= 4) document.body.classList.add("mc-live-header");
    else if (event.clientY > headerHeight + 8) document.body.classList.remove("mc-live-header");
  }

  function onKey(event) {
    if (
      (event.key !== "f" && event.key !== " ") ||
      event.repeat ||
      event.ctrlKey ||
      event.metaKey ||
      event.altKey ||
      !wanted
    )
      return;
    if (event.target.closest && event.target.closest("input, select, textarea, button, a, [contenteditable], .modal"))
      return;
    if (event.key === "f") {
      toggleFullscreen();
      return;
    }
    event.preventDefault();
    togglePause();
  }

  // This section handles Chinese characters.

  // Each profile (game) has its own choice.
  const storeConvert = () => (options.profile() ? `${STORE_CONVERT}-${options.profile()}` : STORE_CONVERT);

  // The choice made here lasts; until one is made, it's the capture's (chosen when it was started).
  function offerChinese(ws, target) {
    let saved = null;
    try {
      saved = localStorage.getItem(storeConvert());
    } catch {
      // A private window blocks storage.
    }
    const select = $("live-convert");
    chinese = saved !== null ? saved : target;
    select.value = chinese;
    if (select.selectedIndex < 0) select.value = chinese = "";
    select.hidden = !wanted;
    if (chinese !== target) ws.send(JSON.stringify({ convert: chinese }));
  }

  function chooseChinese() {
    chinese = $("live-convert").value;
    try {
      localStorage.setItem(storeConvert(), chinese);
    } catch {
      // A private window blocks storage.
    }
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ convert: chinese }));
  }

  // Fonts draw some characters differently in each script.
  function displayLang() {
    const language = options.language();
    if (!/^(zh|yue)/.test(language) || !chinese) return language;
    if (chinese === "simplified") return "zh-Hans";
    return language.startsWith("yue") ? "zh-Hant-HK" : "zh-Hant-TW";
  }

  // This section handles the text read on the image.

  const fit = () => MiningCatOcrLayer.fitLines(liveTextEl, NO_SPACE.test(options.language()));

  // The lines whose every word is known but one new word are outlined (as in the history).
  function markRecommended() {
    for (const block of liveTextEl.querySelectorAll(".i1")) {
      block.classList.remove("i1");
      block.removeAttribute("title");
    }
    const analysis = MiningCatMining.analyse(
      "live",
      (node) => node.parentElement && node.parentElement.closest(".mc-live-line"),
    );
    for (const unit of analysis ? analysis.units : []) {
      if (!unit.recommended) continue;
      unit.element.classList.add("i1");
      unit.element.title = translate("mining.recommended_only_new", { range: unit.targetRange.toString() });
    }
  }

  // A block whose text is the same is kept, at its new place on the image: its words keep their colours (on its text).
  const textKey = (block, lang) =>
    JSON.stringify([
      options.language(),
      lang,
      Boolean(block.vertical),
      block.lines.map((line) => [line.text, Boolean(line.converted)]),
    ]);
  // What a block's text is written in: a block written otherwise is never another one's, changed.
  const frameKey = (block, lang) => JSON.stringify([options.language(), lang, Boolean(block.vertical)]);

  // Whether a block shown has one of a new block's lines, in its place: a line of it changed (a distance, a counter...), or came or went.
  // Not another block elsewhere with the same line (a name, "……"): it would be moved, out of the order read.
  const sharesLine = (div, block) => {
    const at = JSON.parse(div.dataset.at || "null");
    const [ax, ay, aw, ah] = at || [0, 0, 0, 0];
    const [bx, by, bw, bh] = block.box;
    if (!at || Math.min(ax + aw, bx + bw) <= Math.max(ax, bx) || Math.min(ay + ah, by + bh) <= Math.max(ay, by))
      return false;
    const shown = new Set([...div.querySelectorAll(".cl")].map((span) => span.textContent));
    return block.lines.some((line) => shown.has(line.text));
  };

  // Whether a box read again is where it was shown, give or take the OCR's few pixels.
  const still = (at, box, margin) => Boolean(at) && box.every((item, index) => Math.abs(item - at[index]) < margin);

  // A block's lines written in it: a line still there keeps its text node, and so the colours of its words.
  // A line kept is never moved (that's removing it first, its colours with it): the lines before or after it are added or removed around it.
  function setLines(div, lines, spaced) {
    const spans = [...div.querySelectorAll(".cl")];
    let next = 0; // This is the first shown line not used yet.
    lines.forEach((line, lineIndex) => {
      const same = spans.findIndex((span, spanIndex) => spanIndex >= next && span.textContent === line.text);
      let span;
      if (same >= 0) {
        for (const skipped of spans.slice(next, same)) skipped.remove();
        span = spans[same];
        next = same + 1;
      } else if (
        next < spans.length &&
        !lines.slice(lineIndex + 1).some((line) => line.text === spans[next].textContent)
      ) {
        span = spans[next++]; // This line was read differently, so the span is reused.
        span.textContent = line.text;
        delete span.dataset.at; // The span is placed anew.
      } else {
        span = document.createElement("span");
        span.className = "cl";
        span.textContent = line.text;
        div.insertBefore(span, spans[next] || null);
      }
      span.classList.toggle("converted", Boolean(line.converted));
    });
    for (const gone of spans.slice(next)) gone.remove();
    // The spaces between the lines are written again, since no word is in them.
    for (const sep of div.querySelectorAll(".sep")) sep.remove();
    if (spaced)
      div.querySelectorAll(".cl").forEach((span, index) => {
        if (!index) return;
        const sep = document.createElement("span");
        sep.className = "sep";
        sep.textContent = " ";
        div.insertBefore(sep, span);
      });
  }

  // Every word coloured again, its status asked anew: the cards may have changed elsewhere (in Anki...).
  function recolour() {
    clearTimeout(coloursTimer);
    coloursTimer = setTimeout(
      () => MiningCatMining.colourWords(liveTextEl, options.language(), "live", { keep: true }),
      300,
    );
  }

  function showText(blocks) {
    const spaced = !NO_SPACE.test(options.language());
    const lang = displayLang();
    const pct = (fraction) => `${(fraction * 100).toFixed(3)}%`;
    const place = (el, left, top, width, height) =>
      Object.assign(el.style, { left: pct(left), top: pct(top), width: pct(width), height: pct(height) });
    const kept = new Map(); // This maps a text key to the blocks shown with it.
    for (const div of liveTextEl.children) {
      if (!kept.has(div.dataset.text)) kept.set(div.dataset.text, []);
      kept.get(div.dataset.text).push(div);
    }
    const added = new Set();
    const rewritten = new Set(); // These are the shown blocks whose lines changed.
    // The blocks with the same text first, then those with a line of a block left (the others changed), then new ones.
    const found = blocks.map((block) => {
      const key = textKey(block, lang);
      return { block, key, div: kept.has(key) ? kept.get(key).shift() || null : null };
    });
    const left = [...kept.values()].flat();
    for (const item of found) {
      if (item.div) continue;
      const frame = frameKey(item.block, lang);
      const index = left.findIndex((div) => div.dataset.frame === frame && sharesLine(div, item.block));
      if (index < 0) continue;
      [item.div] = left.splice(index, 1);
      item.div.dataset.text = item.key;
      setLines(item.div, item.block.lines, spaced);
      rewritten.add(item.div);
    }
    const order = []; // These are the blocks in reading order.
    for (const { block, key, div: shownDiv } of found) {
      const [bx, by, bw, bh] = block.box;
      let div = shownDiv;
      if (!div) {
        div = document.createElement("div");
        div.className = `cb mc-live-line${block.vertical ? " vertical" : ""}`;
        div.dataset.text = key;
        div.dataset.frame = frameKey(block, lang);
        div.lang = lang;
        setLines(div, block.lines, spaced);
        added.add(div);
      } else images.delete(div); // The image it was clicked on belongs to another block, maybe long ago.
      order.push(div);
      if (block.id) div.dataset.capture = block.id;
      else delete div.dataset.capture;
      // The same text read again is somewhere else by a few pixels: it stays where it is, its words with their colours.
      // Still: less than half its smallest line away.
      const margin = Math.min(...block.lines.map((line) => line.box[block.vertical ? 2 : 3])) / 2;
      const at = JSON.parse(div.dataset.at || "null");
      const stays = still(at, block.box, margin);
      const [fx, fy, fw, fh] = stays ? at : block.box; // This is where the block is.
      if (!stays) {
        div.dataset.at = JSON.stringify(block.box);
        place(div, bx, by, bw, bh);
      }
      div.querySelectorAll(".cl").forEach((span, index) => {
        const line = block.lines[index];
        if (!stays || !still(JSON.parse(span.dataset.at || "null"), line.box, margin)) {
          span.dataset.at = JSON.stringify(line.box);
          const [lx, ly, lw, lh] = line.box;
          const box = [(lx - fx) / fw, (ly - fy) / fh, lw / fw, lh / fh];
          span.dataset.box = JSON.stringify(box);
          place(span, ...box);
        }
        if (line.converted) {
          span.style.setProperty("--mc-live-bg", line.bg);
          span.style.setProperty("--mc-live-fg", line.fg);
        } else {
          span.style.removeProperty("--mc-live-bg");
          span.style.removeProperty("--mc-live-fg");
        }
      });
    }
    // Only the blocks gone are removed, and the new ones put in their place in the order read.
    // A kept block isn't moved: that's removing it first, and its colours (ranges on its text) with it.
    // So two kept blocks read in the other order stay in the old one: rare, and only the text segmented is in that order.
    const shown = new Set(order);
    const gone = [...liveTextEl.children].filter((div) => !shown.has(div));
    for (const div of gone) div.remove();
    for (let index = order.length - 1; index >= 0; index--)
      if (added.has(order[index])) liveTextEl.insertBefore(order[index], order[index + 1] || null);
    fit();
    if (added.size || rewritten.size || gone.length) recolour(); // When the text is the same, its colours are already right.
  }

  function hold(reading = false) {
    liveScreenEl.classList.add("frozen");
    liveScreenEl.classList.toggle("reading", reading);
    frozen = { at: performance.now(), opened: false, reading };
    if (socket && socket.readyState === WebSocket.OPEN && drawn) socket.send(JSON.stringify({ hold: drawn }));
  }

  // A click out of the text read: the whole image is, and the word there looked up. Not a click that closes the popup.
  function readWhole(event) {
    if (event.target.closest(".cb") || popupWasOpen || clicked || event.button !== 0) return;
    if (!socket || socket.readyState !== WebSocket.OPEN || !drawn) return;
    if (frozen && !paused) {
      unfreeze();
      return;
    }
    if (paused) return; // The whole image has already been read.
    clicked = { number: drawn, x: event.clientX, y: event.clientY };
    hold(true);
    socket.send(JSON.stringify({ read: drawn }));
  }

  function showWhole(message) {
    const at = clicked;
    if (!at || at.number !== message.number) return; // Another image is being read.
    clicked = null;
    if (!frozen) return;
    hold();
    showText(withTextArea(message.blocks));
    if (at.x === null) {
      if (message.error) notice(MiningCatI18n.message(message.error));
      return;
    }
    const target = document.elementFromPoint(at.x, at.y);
    if (!target || !target.closest("#live-text .cb")) {
      unfreeze();
      notice(MiningCatI18n.message(message.error) || translate("live.no_text_there"));
      return;
    }
    const where = { bubbles: true, cancelable: true, clientX: at.x, clientY: at.y, button: 0 };
    target.dispatchEvent(new PointerEvent("pointerdown", where));
    target.dispatchEvent(new MouseEvent("click", where));
  }

  // The whole image's text, but the text area's as it was read: its lines have their voice.
  function withTextArea(blocks) {
    const inside = ([left, top, width, height], [bx, by, bw, bh]) =>
      left + width / 2 >= bx && left + width / 2 <= bx + bw && top + height / 2 >= by && top + height / 2 <= by + bh;
    const others = blocks.filter(
      (block) => !textBlocks.some((textBlock) => inside(block.box, textBlock.box) || inside(textBlock.box, block.box)),
    );
    return [...textBlocks, ...others];
  }

  // This section handles freezing on purpose.

  function pause(on) {
    if (on === paused || !wanted || (on && !drawn)) return;
    setPaused(on);
    if (!on) {
      MiningCatMining.hide();
      unfreeze();
      return;
    }
    hold();
    clicked = { number: drawn, x: null, y: null };
    socket.send(JSON.stringify({ read: drawn }));
  }

  function setPaused(on) {
    paused = on;
    $("live-freeze").classList.toggle("active", on);
    $("live-freeze").setAttribute("aria-pressed", String(on));
  }

  function togglePause() {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    pause(!paused);
    socket.send(JSON.stringify({ freeze: paused }));
  }

  // The freeze key brings back the window that had the focus with this page.
  function tellFocus() {
    setTimeout(() => {
      if (document.hasFocus() && socket && socket.readyState === WebSocket.OPEN) socket.send('{"focused": true}');
    }, 200);
  }

  function notice(text) {
    clearTimeout(noticeTimer);
    $("live-notice").textContent = text;
    $("live-notice").hidden = false;
    noticeTimer = setTimeout(() => {
      $("live-notice").hidden = true;
    }, 1500);
  }

  // The image clicked stays as long as its popup (or the card creator) is open, for the text to stay under the mouse.
  function freeze(event) {
    const block = event.target.closest(".cb");
    if (!block) return;
    hold();
    images.set(block, $("live-canvas").toDataURL("image/webp", 0.88));
  }

  function unfreeze() {
    if (!frozen) return;
    frozen = null;
    clicked = null;
    liveScreenEl.classList.remove("frozen", "reading");
    showText(textBlocks);
  }

  function watchFreeze() {
    if (!frozen || paused) return;
    const selection = window.getSelection();
    const selecting = selection && !selection.isCollapsed && liveTextEl.contains(selection.anchorNode);
    if (MiningCatMining.isOpen() || document.querySelector(".modal.show") || selecting) frozen.opened = true;
    else if (frozen.opened || performance.now() - frozen.at > (frozen.reading ? READ_WAIT_MS : FREEZE_WAIT_MS))
      unfreeze();
  }

  // The image a word of the live text was looked up on, for its card.
  function imageOf(node) {
    const block = node && node.parentElement && node.parentElement.closest(".cb");
    return block ? images.get(block) || null : null;
  }

  function init(opts) {
    options = opts;
    headerHeight = pageHeaderEl ? pageHeaderEl.offsetHeight : 0;
    $("live-full").addEventListener("click", toggleFullscreen);
    document.addEventListener("fullscreenchange", onFullscreen);
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousemove", onMouse);
    window.addEventListener("resize", () => {
      headerHeight = pageHeaderEl ? pageHeaderEl.offsetHeight : 0;
    });
    window.addEventListener("focus", () => {
      tellFocus();
      if (wanted) recolour(); // The user may be back from Anki.
    });
    // A page in the background may be put to sleep, and its timers with it: connected again as soon as it's back.
    document.addEventListener("visibilitychange", () => {
      if (document.hidden || !wanted) return;
      if (!socket) connect();
      recolour();
    });
    $("live-history").addEventListener("click", () => {
      const on = document.body.classList.contains("mc-live-only");
      showHistory(on);
      $("live-history").blur();
      if (on) $("feed").scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
    $("live-freeze").addEventListener("click", () => {
      togglePause();
      $("live-freeze").blur();
    });
    $("live-convert").addEventListener("change", chooseChinese);
    liveScreenEl.addEventListener(
      "pointerdown",
      () => {
        popupWasOpen = MiningCatMining.isOpen();
      },
      true,
    );
    liveTextEl.addEventListener("pointerdown", freeze);
    liveScreenEl.addEventListener("click", readWhole);
    setInterval(watchFreeze, 150);
    new ResizeObserver(fit).observe(liveScreenEl);
    $("live-toggle").addEventListener("click", () => {
      toggle();
      $("live-toggle").blur();
    }); // Without the blur, Space would press the button again.
  }

  return { init, imageOf, markRecommended };
})();
