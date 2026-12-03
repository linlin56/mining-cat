// The Live view of the video game page: the images pushed by the capture server (interfaces/game_page/live.py).
"use strict";

const MiningCatLive = (() => {
  const $ = (id) => document.getElementById(id);
  const HEADER_BYTES = 16;  // image number and capture time, two doubles
  const FREEZE_WAIT_MS = 1500;  // a click that opens no popup
  const NO_SPACE = /^(ja|zh|yue|nan)/;
  const images = new WeakMap();  // block of text -> the image it was looked up on
  let options = null;
  let frozen = null;       // {at, opened}: a word is looked up, its image stays
  let waitingBlocks = null;  // the text read meanwhile
  let coloursTimer = null;
  let socket = null, wanted = false, retry = null;
  let delays = [], statsAt = 0;

  // Over the last image when there's one (the window was closed...), instead of it before the first one.
  function say(text) { $("live-message").textContent = text || ""; }

  function notRunning() {
    const link = document.createElement("a");
    link.href = "/converter/";
    link.textContent = "Open MiningCat";
    $("live-screen").hidden = true;
    $("live-message").replaceChildren("The capture isn't running: choose Video game / Screen share and press Start. ", link);
  }

  function stats(at) {
    const now = performance.now();
    delays.push(Date.now() - at);
    if (!statsAt) statsAt = now;
    if (now - statsAt < 1000) return;
    const sorted = [...delays].sort((a, b) => a - b);
    const fps = Math.round(delays.length * 1000 / (now - statsAt));
    $("live-stats").textContent = `${fps} fps · ${Math.round(sorted[sorted.length >> 1])} ms`;
    delays = [];
    statsAt = now;
  }

  async function draw(buffer) {
    const at = new DataView(buffer).getFloat64(8);
    const bitmap = await createImageBitmap(new Blob([new Uint8Array(buffer, HEADER_BYTES)], { type: "image/jpeg" }));
    if (frozen) { bitmap.close(); return; }
    const canvas = $("live-canvas");
    if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
    }
    canvas.getContext("2d", { alpha: false }).drawImage(bitmap, 0, 0);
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
    if (!options.pageUrl()) { retry = setTimeout(connect, 1000); return; }
    const ws = new WebSocket(`${options.pageUrl().replace(/^http/, "ws")}live`);
    socket = ws;
    ws.binaryType = "arraybuffer";
    ws.onmessage = async (e) => {
      if (typeof e.data === "string") {
        const message = JSON.parse(e.data);
        if (message.type === "text") {
          showText(message.blocks);
          return;
        }
        if (message.type === "error") {
          failed = Boolean(message.message);
          say(message.message);
          return;  // not answered: only images and "idle" are
        }
      } else {
        try { await draw(e.data); } catch { /* an unreadable image: the next one */ }
      }
      if (ws.readyState === WebSocket.OPEN) ws.send("ok");
    };
    let opened = false, failed = false;
    ws.onopen = () => { opened = true; };
    ws.onclose = () => {
      if (socket === ws) {
        $("live-stats").textContent = "";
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
    $("live-toggle").classList.toggle("active", wanted);
    $("live-toggle").setAttribute("aria-pressed", String(wanted));
    $("live-stats").textContent = "";
    $("live-screen").hidden = true;
    unfreeze();
    showText([]);
    say("");
    delays = [];
    statsAt = 0;
    clearTimeout(retry);
    const open = socket;
    socket = null;
    if (open) open.close();
    connect();
  }

  // ------------------------------------------------------------ the text read on the image

  const fit = () => MiningCatOcrLayer.fitLines($("live-text"), NO_SPACE.test(options.language()));

  function showText(blocks) {
    if (frozen) { waitingBlocks = blocks; return; }
    const spaced = !NO_SPACE.test(options.language());
    const pct = (v) => `${(v * 100).toFixed(3)}%`;
    const place = (el, x, y, w, h) => Object.assign(el.style, { left: pct(x), top: pct(y), width: pct(w), height: pct(h) });
    $("live-text").replaceChildren(...blocks.map((block) => {
      const [bx, by, bw, bh] = block.box;
      const div = document.createElement("div");
      div.className = `cb${block.vertical ? " vertical" : ""}`;
      div.lang = options.language();
      place(div, bx, by, bw, bh);
      block.lines.forEach((line, i) => {
        const [lx, ly, lw, lh] = line.box;
        const box = [(lx - bx) / bw, (ly - by) / bh, lw / bw, lh / bh];
        const span = document.createElement("span");
        span.className = "cl";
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
    }));
    fit();
    clearTimeout(coloursTimer);
    coloursTimer = setTimeout(() => MiningCatMining.colourWords($("live-text"), options.language(), "live"), 300);
  }

  // The image clicked stays as long as its popup (or the card creator) is open, for the text to stay under the mouse.
  function freeze(e) {
    const block = e.target.closest(".cb");
    if (!block) return;
    if (!frozen) $("live-screen").classList.add("frozen");
    frozen = { at: performance.now(), opened: false };
    images.set(block, $("live-canvas").toDataURL("image/webp", 0.88));
  }

  function unfreeze() {
    if (!frozen) return;
    frozen = null;
    $("live-screen").classList.remove("frozen");
    const blocks = waitingBlocks;
    waitingBlocks = null;
    if (blocks) showText(blocks);
  }

  function watchFreeze() {
    if (!frozen) return;
    const selection = window.getSelection();
    const selecting = selection && !selection.isCollapsed && $("live-text").contains(selection.anchorNode);
    if (MiningCatMining.isOpen() || document.querySelector(".modal.show") || selecting) frozen.opened = true;
    else if (frozen.opened || performance.now() - frozen.at > FREEZE_WAIT_MS) unfreeze();
  }

  // The image a word of the live text was looked up on, for its card.
  function imageOf(node) {
    const block = node && node.parentElement && node.parentElement.closest(".cb");
    return block ? images.get(block) || null : null;
  }

  function init(opts) {
    options = opts;
    $("live-text").addEventListener("pointerdown", freeze);
    setInterval(watchFreeze, 150);
    new ResizeObserver(fit).observe($("live-screen"));
    $("live-toggle").addEventListener("click", toggle);
  }

  return { init, imageOf };
})();
