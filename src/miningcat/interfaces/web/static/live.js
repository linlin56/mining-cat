// The Live view of the video game page: the images pushed by the capture server (interfaces/game_page/live.py).
"use strict";

// biome-ignore lint/correctness/noUnusedVariables: a global, used by the other scripts
const MiningCatLive = (() => {
  const $ = (id) => document.getElementById(id);
  const HEADER_BYTES = 16; // image number and capture time, two doubles
  const FREEZE_WAIT_MS = 1500; // a click that opens no popup
  const READ_WAIT_MS = 10000; // the whole image being read
  let popupWasOpen = false;
  const NO_SPACE = /^(ja|zh|yue|nan)/;
  const STORE_CONVERT = "miningcat-live-convert";
  let chinese = ""; // the characters shown: "traditional", "simplified", "" for the game's
  const images = new WeakMap(); // block of text -> the image it was looked up on
  let options = null;
  let paused = false; // frozen by the freeze key (or button), until it's pressed again
  let frozen = null; // {at, opened, reading}: a word is looked up, its image stays
  let textBlocks = []; // the text area's, as last read
  let drawn = 0; // number of the image shown
  let clicked = null; // {number, x, y}: where the whole image is being read
  let noticeTimer = null;
  let coloursTimer = null;
  let socket = null,
    wanted = false,
    retry = null;
  let delays = [],
    statsAt = 0;

  // The history is out of the way while the game is shown, until it's asked for.
  function showHistory(on) {
    document.body.classList.toggle("mc-live-only", wanted && !on);
    $("live-history").hidden = !wanted;
    $("live-history").classList.toggle("active", on);
    $("live-history").setAttribute("aria-pressed", String(on));
  }

  // Over the last image when there's one (the window was closed...), instead of it before the first one.
  function say(text) {
    $("live-message").textContent = text || "";
  }

  function notRunning() {
    const link = document.createElement("a");
    link.href = "/converter/";
    link.textContent = "Open MiningCat";
    $("live-screen").hidden = true;
    $("live-message").replaceChildren(
      "The capture isn't running: choose Video game / Screen share and press Start. ",
      link,
    );
  }

  function stats(at) {
    const now = performance.now();
    delays.push(Date.now() - at);
    if (!statsAt) statsAt = now;
    if (now - statsAt < 1000) return;
    const sorted = [...delays].sort((a, b) => a - b);
    const fps = Math.round((delays.length * 1000) / (now - statsAt));
    $("live-stats").textContent = `${fps} fps · ${Math.round(sorted[sorted.length >> 1])} ms`;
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
      $("live-screen").style.setProperty("--mc-live-ratio", bitmap.width / bitmap.height);
    }
    canvas.getContext("2d", { alpha: false }).drawImage(bitmap, 0, 0);
    drawn = number;
    bitmap.close();
    const shown = !$("live-screen").hidden;
    $("live-screen").hidden = false;
    if (!shown) fit();
    say("");
    stats(at);
  }

  function connect() {
    clearTimeout(retry);
    if (!wanted) return;
    if (!$("live-message").textContent) say("Connecting…");
    if (!options.pageUrl()) {
      retry = setTimeout(connect, 1000);
      return;
    }
    const ws = new WebSocket(`${options.pageUrl().replace(/^http/, "ws")}live`);
    socket = ws;
    ws.binaryType = "arraybuffer";
    ws.onmessage = async (e) => {
      if (typeof e.data === "string") {
        const message = JSON.parse(e.data);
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
          say(message.message);
          return; // not answered: only images and "idle" are
        }
      } else {
        try {
          await draw(e.data);
        } catch {
          /* an unreadable image: the next one */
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
        $("live-stats").textContent = "";
        setPaused(false);
        unfreeze();
        if (!opened) notRunning();
        else if (!failed) say("The live view stopped: connecting again…");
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
    showHistory(false);
    setPaused(false);
    if (!wanted && isFullscreen()) document.exitFullscreen();
    $("live-toggle").classList.toggle("active", wanted);
    $("live-toggle").setAttribute("aria-pressed", String(wanted));
    $("live-stats").textContent = "";
    $("live-convert").hidden = true;
    $("live-screen").hidden = true;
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

  // ------------------------------------------------------------ full screen

  // The whole page is (the popup and the card creator are in it), with only the game shown.
  const isFullscreen = () => Boolean(document.fullscreenElement);

  function toggleFullscreen() {
    if (isFullscreen()) document.exitFullscreen();
    else if (wanted) document.documentElement.requestFullscreen().catch((err) => notice(err.message));
  }

  function onFullscreen() {
    document.body.classList.toggle("mc-live-full", isFullscreen());
    document.body.classList.remove("mc-live-header");
    if (isFullscreen() && document.activeElement) document.activeElement.blur();
    $("live-full").setAttribute("aria-pressed", String(isFullscreen()));
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ fullscreen: isFullscreen() }));
  }

  // The header comes with the mouse at the very top, and stays while it's over it: it covers none of the game otherwise.
  function onMouse(e) {
    if (!isFullscreen()) return;
    const header = document.querySelector("body > header");
    if (e.clientY <= 4) document.body.classList.add("mc-live-header");
    else if (e.clientY > header.offsetHeight + 8) document.body.classList.remove("mc-live-header");
  }

  function onKey(e) {
    if ((e.key !== "f" && e.key !== " ") || e.repeat || e.ctrlKey || e.metaKey || e.altKey || !wanted) return;
    if (e.target.closest && e.target.closest("input, select, textarea, button, a, [contenteditable], .modal")) return;
    if (e.key === "f") {
      toggleFullscreen();
      return;
    }
    e.preventDefault();
    togglePause();
  }

  // ------------------------------------------------------------ Chinese characters

  // Each profile (game) has its own choice.
  const storeConvert = () => (options.profile() ? `${STORE_CONVERT}-${options.profile()}` : STORE_CONVERT);

  // The choice made here lasts; until one is made, it's the capture's (chosen when it was started).
  function offerChinese(ws, target) {
    let saved = null;
    try {
      saved = localStorage.getItem(storeConvert());
    } catch {
      /* private window */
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
      /* private window */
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

  // ------------------------------------------------------------ the text read on the image

  const fit = () => MiningCatOcrLayer.fitLines($("live-text"), NO_SPACE.test(options.language()));

  // The lines whose every word is known but one new word are outlined (as in the history).
  function markRecommended() {
    for (const block of $("live-text").querySelectorAll(".i1")) {
      block.classList.remove("i1");
      block.removeAttribute("title");
    }
    const a = MiningCatMining.analyse(
      "live",
      (node) => node.parentElement && node.parentElement.closest(".mc-live-line"),
    );
    for (const unit of a ? a.units : []) {
      if (!unit.recommended) continue;
      unit.element.classList.add("i1");
      unit.element.title = `Recommended: “${unit.targetRange.toString()}” is the only new word`;
    }
  }

  function showText(blocks) {
    const spaced = !NO_SPACE.test(options.language());
    const pct = (v) => `${(v * 100).toFixed(3)}%`;
    const place = (el, x, y, w, h) =>
      Object.assign(el.style, { left: pct(x), top: pct(y), width: pct(w), height: pct(h) });
    $("live-text").replaceChildren(
      ...blocks.map((block) => {
        const [bx, by, bw, bh] = block.box;
        const div = document.createElement("div");
        div.className = `cb mc-live-line${block.vertical ? " vertical" : ""}`;
        if (block.id) div.dataset.capture = block.id;
        div.lang = displayLang();
        place(div, bx, by, bw, bh);
        block.lines.forEach((line, i) => {
          const [lx, ly, lw, lh] = line.box;
          const box = [(lx - bx) / bw, (ly - by) / bh, lw / bw, lh / bh];
          const span = document.createElement("span");
          span.className = "cl";
          if (line.converted) {
            span.classList.add("converted");
            span.style.setProperty("--mc-live-bg", line.bg);
            span.style.setProperty("--mc-live-fg", line.fg);
          }
          span.textContent = line.text;
          span.dataset.box = JSON.stringify(box);
          place(span, ...box);
          if (spaced && i) {
            const sep = document.createElement("span");
            sep.className = "sep";
            sep.textContent = " ";
            div.append(sep);
          }
          div.append(span);
        });
        return div;
      }),
    );
    fit();
    clearTimeout(coloursTimer);
    coloursTimer = setTimeout(() => MiningCatMining.colourWords($("live-text"), options.language(), "live"), 300);
  }

  function hold(reading = false) {
    $("live-screen").classList.add("frozen");
    $("live-screen").classList.toggle("reading", reading);
    frozen = { at: performance.now(), opened: false, reading };
    if (socket && socket.readyState === WebSocket.OPEN && drawn) socket.send(JSON.stringify({ hold: drawn }));
  }

  // A click out of the text read: the whole image is, and the word there looked up. Not a click that closes the popup.
  function readWhole(e) {
    if (e.target.closest(".cb") || popupWasOpen || clicked || e.button !== 0) return;
    if (!socket || socket.readyState !== WebSocket.OPEN || !drawn) return;
    if (frozen && !paused) {
      unfreeze();
      return;
    }
    if (paused) return; // the whole image is read already
    clicked = { number: drawn, x: e.clientX, y: e.clientY };
    hold(true);
    socket.send(JSON.stringify({ read: drawn }));
  }

  function showWhole(message) {
    const at = clicked;
    if (!at || at.number !== message.number) return; // another one is being read
    clicked = null;
    if (!frozen) return;
    hold();
    showText(withTextArea(message.blocks));
    if (at.x === null) {
      if (message.error) notice(message.error);
      return;
    }
    const target = document.elementFromPoint(at.x, at.y);
    if (!target || !target.closest("#live-text .cb")) {
      unfreeze();
      notice(message.error || "No text there");
      return;
    }
    const where = { bubbles: true, cancelable: true, clientX: at.x, clientY: at.y, button: 0 };
    target.dispatchEvent(new PointerEvent("pointerdown", where));
    target.dispatchEvent(new MouseEvent("click", where));
  }

  // The whole image's text, but the text area's as it was read: its lines have their voice.
  function withTextArea(blocks) {
    const inside = ([x, y, w, h], [bx, by, bw, bh]) =>
      x + w / 2 >= bx && x + w / 2 <= bx + bw && y + h / 2 >= by && y + h / 2 <= by + bh;
    const others = blocks.filter((b) => !textBlocks.some((t) => inside(b.box, t.box) || inside(t.box, b.box)));
    return [...textBlocks, ...others];
  }

  // ------------------------------------------------------------ freezing on purpose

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
  function freeze(e) {
    const block = e.target.closest(".cb");
    if (!block) return;
    hold();
    images.set(block, $("live-canvas").toDataURL("image/webp", 0.88));
  }

  function unfreeze() {
    if (!frozen) return;
    frozen = null;
    clicked = null;
    $("live-screen").classList.remove("frozen", "reading");
    showText(textBlocks);
  }

  function watchFreeze() {
    if (!frozen || paused) return;
    const selection = window.getSelection();
    const selecting = selection && !selection.isCollapsed && $("live-text").contains(selection.anchorNode);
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
    $("live-full").addEventListener("click", toggleFullscreen);
    document.addEventListener("fullscreenchange", onFullscreen);
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousemove", onMouse);
    window.addEventListener("focus", tellFocus);
    // A page in the background may be put to sleep, and its timers with it: connected again as soon as it's back.
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && wanted && !socket) connect();
    });
    $("live-history").addEventListener("click", () => {
      const on = document.body.classList.contains("mc-live-only");
      showHistory(on);
      $("live-history").blur();
      if (on) $("feed").scrollIntoView({ behavior: "smooth" });
    });
    $("live-freeze").addEventListener("click", () => {
      togglePause();
      $("live-freeze").blur();
    });
    $("live-convert").addEventListener("change", chooseChinese);
    $("live-screen").addEventListener(
      "pointerdown",
      () => {
        popupWasOpen = MiningCatMining.isOpen();
      },
      true,
    );
    $("live-text").addEventListener("pointerdown", freeze);
    $("live-screen").addEventListener("click", readWhole);
    setInterval(watchFreeze, 150);
    new ResizeObserver(fit).observe($("live-screen"));
    $("live-toggle").addEventListener("click", () => {
      toggle();
      $("live-toggle").blur();
    }); // else Space would press it again
  }

  return { init, imageOf, markRecommended };
})();
