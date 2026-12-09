// MiningCat video game page: the captures of `python -m miningcat game serve` (started from the converter's
// "Video game / Screen share" source), with the dictionary popup, word colours and the card creator.
// The capture server pushes each capture through its websocket; its screenshot becomes the card's image, and when the
// window's sound is recorded, its line's audio, chosen on the card creator's waveform.
"use strict";

const $ = (id) => document.getElementById(id);

// The captures shown, as many as the capture server keeps (_HISTORY_MAX in game_page/server.py).
// The sound of older ones is gone already, and a page opened again gets no more of them either.
const FEED_MAX = 200;
// A capture made by itself waits this long at most for its words' statuses: the next messages wait behind it.
const STATUS_WAIT_MS = 3000;

const G = {
  pageUrl: null, // the capture server, e.g. http://127.0.0.1:6677/
  language: null, // BCP-47 tag of the game's language
  sourceName: "", // the card creator's Source field, set in the converter ("Video game" when empty)
  socket: null,
  count: 0,
  images: new WeakMap(), // capture element -> screenshot data URL
  audio: new Map(), // capture id -> its clip {duration, start, end} (s), true while it's being recorded
  profile: "", // the profile (game) in use
  recording: false, // the game's sound is recorded
  lookedUp: null, // id of the capture of the last lookup: the card creator's audio is cut from its clip
  player: null, // the <audio> playing a line again
  colourTimer: null,
  noticeTimer: null,
};

function setStatus(text, live = false) {
  clearTimeout(G.noticeTimer);
  $("status").textContent = text;
  $("status").classList.toggle("text-success", live);
  $("status").classList.toggle("text-body-secondary", !live);
  $("status").classList.remove("text-warning-emphasis");
}

// A capture asked for gave nothing (no text in the text area...): said for a few seconds, then "listening" again.
function notice(text) {
  setStatus(text);
  $("status").classList.add("text-warning-emphasis");
  G.noticeTimer = setTimeout(() => setStatus("listening", true), 5000);
}

function resetFeed() {
  for (const el of document.querySelectorAll(".mc-capture")) el.remove();
  MiningCatMining.clearColours("main");
  G.count = 0;
  G.audio.clear();
  $("count").textContent = "";
  $("empty").hidden = false;
  $("empty").innerHTML =
    "Waiting for a capture.<br>Press the capture key in the game, or click <b>Capture</b> above.<br>" +
    "Click a word to look it up, then <b>+ Card</b>: the screenshot goes on the card.";
}

// Colours every line again once captures stop arriving (cheap: segmentations are cached by the server).
// The lines already there keep their colours meanwhile.
function scheduleColours() {
  clearTimeout(G.colourTimer);
  G.colourTimer = setTimeout(() => MiningCatMining.colourWords($("feed"), G.language, "main", { keep: true }), 300);
}

// Captures whose every word is known but one new word (i+1) are marked: the best ones to make a card with.
function markRecommended(key) {
  if (key === "live") {
    MiningCatLive.markRecommended();
    return;
  }
  if (key !== "main") return;
  const a = MiningCatMining.analyse("main", (node) => node.parentElement && node.parentElement.closest(".mc-capture"));
  for (const article of $("feed").querySelectorAll(".mc-capture")) {
    article.classList.remove("i1");
    article.removeAttribute("title");
  }
  for (const unit of a ? a.units : []) {
    if (!unit.recommended) continue;
    unit.element.classList.add("i1");
    unit.element.title = `Recommended: “${unit.targetRange.toString()}” is the only new word`;
  }
}

// A live line that went on after a pause: its entry is replaced by the whole line.
function replaceLine(data) {
  const article = data.live && [...$("feed").querySelectorAll(".mc-capture")].find((a) => a.dataset.live === data.id);
  if (!article) return false;
  article.querySelector(".mc-text").textContent = data.text;
  article.querySelector(".mc-capture-shot").src = data.image;
  G.images.set(article, data.image);
  if (data.audio) G.audio.set(data.id, data.audio);
  scheduleColours();
  return true;
}

function addCapture(data) {
  $("empty").hidden = true;
  // A card: the time on top, the screenshot as a thumbnail (a click opens it wide) and the line, which is what's mined.
  const article = document.createElement("article");
  article.className = "mc-capture card shadow-sm";
  const meta = document.createElement("div");
  meta.className = "mc-capture-meta card-header small text-body-secondary py-1";
  // shown by CSS: not text, so that it's neither coloured nor looked up
  meta.dataset.meta = data.live ? data.ts : `${data.ts} · ${data.ms} ms`;
  const body = document.createElement("div");
  body.className = "mc-capture-body card-body";
  const thumb = document.createElement("button");
  thumb.type = "button";
  thumb.className = "mc-capture-thumb rounded";
  thumb.title = "Show the screenshot larger";
  thumb.setAttribute("aria-label", "Show the screenshot larger");
  const img = document.createElement("img");
  img.className = "mc-capture-shot";
  img.src = data.image;
  img.alt = "";
  thumb.append(img);
  thumb.addEventListener("click", (e) => {
    e.stopPropagation(); // not a lookup
    const open = article.classList.toggle("open");
    thumb.title = open ? "Show the screenshot smaller" : "Show the screenshot larger";
    thumb.setAttribute("aria-label", thumb.title);
  });
  const line = document.createElement("p");
  line.className = "mc-text fs-3 lh-lg m-0";
  line.style.whiteSpace = "pre-line";
  line.lang = G.language;
  line.textContent = data.text;
  body.append(thumb, line);
  article.append(meta, body);
  G.images.set(article, data.image);
  if (data.live) article.dataset.live = data.id;
  if (data.id && data.audio) {
    article.dataset.capture = data.id;
    G.audio.set(data.id, data.audio);
    meta.append(replayButton(data.id));
  }
  const stick = $("live").hidden && window.innerHeight + window.scrollY >= document.body.offsetHeight - 80;
  $("feed").append(article);
  G.count += 1;
  trimFeed(stick);
  $("count").textContent = `${G.count} capture${G.count > 1 ? "s" : ""}`;
  if (G.count > FEED_MAX) $("count").textContent += ` (the last ${FEED_MAX} shown)`;
  if (stick) article.scrollIntoView({ behavior: "smooth", block: "end" });
  scheduleColours();
}

// Only the last FEED_MAX captures stay, their screenshots with them (G.images holds them weakly), and their colours.
// The capture being read stays where it is on the screen, as the ones above it go.
function trimFeed(stick) {
  const shown = [...$("feed").querySelectorAll(".mc-capture")];
  const old = shown.slice(0, Math.max(0, shown.length - FEED_MAX));
  if (!old.length) return;
  const anchor = stick ? null : shown.slice(old.length).find((a) => a.getBoundingClientRect().bottom > 0);
  const top = anchor ? anchor.getBoundingClientRect().top : 0;
  for (const article of old) {
    G.audio.delete(article.dataset.capture || article.dataset.live);
    article.remove();
  }
  if (anchor) window.scrollBy(0, anchor.getBoundingClientRect().top - top);
}

// Whether a text has a word that's new to the user, as the colours tell (a word missing from the dictionaries isn't).
// When it can't be told (no dictionary, MiningCat too slow...): true, the capture is kept as without this check.
async function hasNewWord(text) {
  const asked = MiningCatMining.api("/api/words/segment", { language: G.language, text }).then(
    (data) => data.tokens.some(([, , index]) => index >= 0 && data.words[index].status === "new"),
    () => true,
  );
  let timer = null;
  const late = new Promise((resolve) => {
    timer = setTimeout(() => resolve(true), STATUS_WAIT_MS);
  });
  try {
    return await Promise.race([asked, late]);
  } finally {
    clearTimeout(timer);
  }
}

// A capture made by itself (a live line, continuous capture) only goes in the history with a new word in it.
// A game shows text everywhere (menus, names, numbers...), and only the lines with something to learn are worth keeping.
// A capture asked for (the capture key, the button) always does, as a live line already there that went on.
// `newWord`: the check, asked as soon as the capture came (the captures replayed when the page opens are checked at once).
async function receiveCapture(data, newWord) {
  if (replaceLine(data)) return;
  if (newWord && !(await newWord)) return;
  addCapture(data);
}

function receive(data, newWord) {
  if (data.type === "clear") resetFeed();
  else if (data.type === "capture") return receiveCapture(data, newWord);
  else if (data.type === "audio" && G.audio.has(data.id)) G.audio.set(data.id, data);
  else if (data.type === "skipped") notice(`Nothing captured: ${data.reason}`);
  else if (data.type === "failed") notice(`Capture failed: ${data.reason}`);
  // not for a capture that isn't shown (no new word in it)
  else if (data.type === "silent" && (!data.id || G.audio.has(data.id))) notice(`No sound: ${data.reason}`);
}

// The messages are handled in the order they came: a capture waits for its words' statuses, and its sound with it.
let arrivals = Promise.resolve();

function connect() {
  const socket = new WebSocket(`${G.pageUrl.replace(/^http/, "ws")}ws`);
  G.socket = socket;
  socket.onopen = () => setStatus("listening", true);
  socket.onmessage = (e) => {
    const data = JSON.parse(e.data);
    const newWord = data.type === "capture" && (data.live || data.auto) ? hasNewWord(data.text) : null;
    arrivals = arrivals.then(() => receive(data, newWord)).catch((err) => console.error(err));
  };
  socket.onclose = () => {
    setStatus("capture stopped - waiting for it to start again");
    setTimeout(waitForCapture, 2000);
  };
}

// The capture server only answers while the capture runs: wait for it, and learn its language.
async function waitForCapture() {
  try {
    const state = await MiningCatMining.api("/api/game/state");
    G.pageUrl = state.page_url;
    G.sourceName = state.settings.source_name;
    G.profile = state.settings.profile;
    G.recording = state.settings.record_audio;
    // A folder's screenshots are all in the history already: no live image, nothing to capture by hand.
    const source = (state.sources || []).find((s) => s.id === state.settings.source);
    $("live-toggle").hidden = $("capture").hidden = Boolean(source && source.folder);
    if (state.running && state.language_tag) {
      G.language = state.language_tag;
      setStatus("connecting…");
      connect();
      return;
    }
    setStatus("the capture isn't running: start it from MiningCat (Video game / Screen share)");
  } catch {
    setStatus("MiningCat isn't answering");
  }
  setTimeout(waitForCapture, 2000);
}

function captureOf(node) {
  const article = node && (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement);
  return article ? article.closest(".mc-capture, .mc-live-line") : null;
}

// A word of a capture is being looked up: its clip is cut now (it would be within seconds anyway), for the card creator
// to find it. If its line is still being said, the capture server cuts it again, longer, once it's over.
async function cutClip(event) {
  const article = captureOf(event.target);
  const id = article && article.dataset.capture;
  // a live line's clip is only asked for when a word of it is looked up
  if (id && article.matches(".mc-live-line") && !G.audio.has(id) && G.recording) G.audio.set(id, true);
  if (!id || G.audio.get(id) !== true || event.target.closest(".mc-replay")) return;
  try {
    await clipOf(id);
  } catch {
    G.audio.delete(id); // too old, or the capture stopped
  }
}

// The clip of a capture's line: cut now if the line is still being said. Throws when its sound is gone.
async function clipOf(id) {
  const clip = G.audio.get(id);
  if (clip && clip !== true) return clip;
  const info = await MiningCatMining.api(`/api/game/audio/${encodeURIComponent(id)}/info`, {});
  if (G.audio.has(id)) G.audio.set(id, info);
  return info;
}

// Plays a capture's line again, as the card would have it (the span found in its clip, with the same margin).
async function replay(id, button) {
  if (G.player) G.player.pause();
  button.disabled = true;
  try {
    const clip = await clipOf(id);
    const start = Math.max(0, clip.start - AUDIO_MARGIN_S),
      end = Math.min(clip.duration, clip.end + AUDIO_MARGIN_S);
    const { data } = await MiningCatMining.api(`/api/game/audio/${encodeURIComponent(id)}`, {
      start,
      end,
      format: "wav",
    });
    G.player = new Audio(data);
    await G.player.play();
    button.disabled = false;
  } catch (err) {
    // Gone for good: older than the last captures kept, or the capture stopped.
    button.title = err && err.message ? err.message : "This line's sound is gone.";
  }
}

function replayButton(id) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn btn-link btn-sm p-0 ms-2 align-baseline lh-1 mc-replay";
  button.title = "Play the line again";
  button.setAttribute("aria-label", "Play the line again");
  button.innerHTML = '<i class="bi bi-play-circle" aria-hidden="true"></i>';
  button.addEventListener("click", (e) => {
    e.stopPropagation(); // not a lookup
    replay(id, button);
  });
  return button;
}

// The card creator's waveform: the line found in the capture's clip, with a little margin…
const AUDIO_MARGIN_S = 0.2;
function sentenceRange(_text, node) {
  const article = captureOf(node);
  const clip = article && G.audio.get(article.dataset.capture);
  if (!clip || clip === true) return null;
  G.lookedUp = article.dataset.capture;
  // The times are in this capture's own clip; it's longer once cut again, when its line was still being said.
  return {
    start: clip.start,
    end: clip.end,
    before: AUDIO_MARGIN_S,
    after: AUDIO_MARGIN_S,
    key: `${G.lookedUp}:${clip.duration}`,
  };
}

// …and any span of the clip: WAV for the waveform, the format of the settings for the card.
async function audioSpan(start, end, format = "card") {
  const data = await MiningCatMining.api(`/api/game/audio/${encodeURIComponent(G.lookedUp)}`, { start, end, format });
  return { data: data.data, name: data.name };
}

// The source name can be changed in the converter while capturing.
async function refreshSourceName() {
  try {
    G.sourceName = (await MiningCatMining.api("/api/game/state")).settings.source_name;
  } catch {
    /* kept */
  }
}

// The capture server has no CORS headers: these requests are fire-and-forget ("no-cors").
function post(path) {
  if (G.pageUrl) fetch(G.pageUrl + path, { method: "POST", mode: "no-cors" }).catch(() => {});
}

function init() {
  resetFeed();
  MiningCatLive.init({ pageUrl: () => G.pageUrl, language: () => G.language || "und", profile: () => G.profile });
  $("capture").addEventListener("click", () => post("capture"));
  $("clear").addEventListener("click", () => post("clear"));
  window.addEventListener("focus", refreshSourceName);
  MiningCatMining.onAnalysis(markRecommended);
  // Before the popup's own click handler, so that the clip is being cut while the definitions load.
  $("game").addEventListener("pointerdown", cutClip, true);
  MiningCatMining.attach($("game"), {
    getLanguage: () => G.language || "und",
    getSource: () => G.sourceName || "Video game",
    getMode: () => "click",
    isVertical: () => false,
    hasAudio: () => G.audio.size > 0,
    sentenceRange,
    audioSpan,
    getImage: (node) => {
      const live = MiningCatLive.imageOf(node);
      if (live) return { data: live, name: "screenshot.webp" };
      const article = captureOf(node);
      const data = article && G.images.get(article);
      return data ? { data, name: "screenshot.webp" } : null;
    },
  });
  waitForCapture();
}

document.addEventListener("DOMContentLoaded", init);
