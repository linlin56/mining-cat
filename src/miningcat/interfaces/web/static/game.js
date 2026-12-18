// The video game page shows the captures of `python -m miningcat game serve`, with the dictionary popup, word colours and card creator.
// The capture server pushes each capture through its websocket, and its screenshot becomes the card's image.
// When the window's sound is recorded, the line's audio is chosen on the card creator's waveform.
"use strict";

const $ = (id) => document.getElementById(id);

// The captures shown, as many as the capture server keeps (_HISTORY_MAX in game_page/server.py).
// The sound of older ones is gone already, and a page opened again gets no more of them either.
const FEED_MAX = 200;
// A capture made by itself waits this long at most for its words' statuses: the next messages wait behind it.
const STATUS_WAIT_MS = 3000;

const gameState = {
  pageUrl: null, // This is the capture server, such as http://127.0.0.1:6677/.
  language: null, // This is the BCP-47 tag of the game's language.
  sourceName: "", // This fills the card's Source field, and it falls back to "Video game" when empty.
  socket: null,
  count: 0,
  images: new WeakMap(), // This maps a capture element to its screenshot data URL.
  audio: new Map(), // This maps a capture id to its clip {duration, start, end} in seconds, or true while it is being recorded.
  profile: "", // This is the profile (game) in use.
  recording: false, // This says whether the game's sound is being recorded.
  lookedUp: null, // The card creator cuts its audio from the clip of the capture last looked up.
  player: null, // This is the <audio> element that plays a line again.
  colourTimer: null,
  noticeTimer: null,
};

function setStatus(text, live = false) {
  clearTimeout(gameState.noticeTimer);
  $("status").textContent = text;
  $("status").classList.toggle("text-success", live);
  $("status").classList.toggle("text-body-secondary", !live);
  $("status").classList.remove("text-warning-emphasis");
}

// A capture asked for gave nothing (no text in the text area...): said for a few seconds, then "listening" again.
function notice(text) {
  setStatus(text);
  $("status").classList.add("text-warning-emphasis");
  gameState.noticeTimer = setTimeout(() => setStatus("listening", true), 5000);
}

function resetFeed() {
  for (const el of document.querySelectorAll(".mc-capture")) el.remove();
  MiningCatMining.clearColours("main");
  gameState.count = 0;
  gameState.audio.clear();
  $("count").textContent = "";
  $("empty").hidden = false;
  $("empty").innerHTML =
    "Waiting for a capture.<br>Press the capture key in the game, or click <b>Capture</b> above.<br>" +
    "Click a word to look it up, then <b>+ Card</b>: the screenshot goes on the card.";
}

// Colours every line again once captures stop arriving (cheap: segmentations are cached by the server).
// The lines already there keep their colours meanwhile.
function scheduleColours() {
  clearTimeout(gameState.colourTimer);
  gameState.colourTimer = setTimeout(
    () => MiningCatMining.colourWords($("feed"), gameState.language, "main", { keep: true }),
    300,
  );
}

// Captures whose every word is known but one new word (i+1) are marked: the best ones to make a card with.
function markRecommended(key) {
  if (key === "live") {
    MiningCatLive.markRecommended();
    return;
  }
  if (key !== "main") return;
  const analysis = MiningCatMining.analyse(
    "main",
    (node) => node.parentElement && node.parentElement.closest(".mc-capture"),
  );
  for (const article of $("feed").querySelectorAll(".mc-capture")) {
    article.classList.remove("i1");
    article.removeAttribute("title");
  }
  for (const unit of analysis ? analysis.units : []) {
    if (!unit.recommended) continue;
    unit.element.classList.add("i1");
    unit.element.title = `Recommended: “${unit.targetRange.toString()}” is the only new word`;
  }
}

// A live line that went on after a pause: its entry is replaced by the whole line.
function replaceLine(data) {
  const article =
    data.live && [...$("feed").querySelectorAll(".mc-capture")].find((capture) => capture.dataset.live === data.id);
  if (!article) return false;
  article.querySelector(".mc-text").textContent = data.text;
  article.querySelector(".mc-capture-shot").src = data.image;
  gameState.images.set(article, data.image);
  if (data.audio) gameState.audio.set(data.id, data.audio);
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
  // CSS shows the meta line, so it is neither coloured nor looked up.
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
  thumb.addEventListener("click", (event) => {
    event.stopPropagation(); // A click on the button is not a lookup.
    const open = article.classList.toggle("open");
    thumb.title = open ? "Show the screenshot smaller" : "Show the screenshot larger";
    thumb.setAttribute("aria-label", thumb.title);
  });
  const line = document.createElement("p");
  line.className = "mc-text fs-3 lh-lg m-0";
  line.style.whiteSpace = "pre-line";
  line.lang = gameState.language;
  line.textContent = data.text;
  body.append(thumb, line);
  article.append(meta, body);
  gameState.images.set(article, data.image);
  if (data.live) article.dataset.live = data.id;
  if (data.id && data.audio) {
    article.dataset.capture = data.id;
    gameState.audio.set(data.id, data.audio);
    meta.append(replayButton(data.id));
  }
  const stick = $("live").hidden && window.innerHeight + window.scrollY >= document.body.offsetHeight - 80;
  $("feed").append(article);
  gameState.count += 1;
  trimFeed(stick);
  $("count").textContent = `${gameState.count} capture${gameState.count > 1 ? "s" : ""}`;
  if (gameState.count > FEED_MAX) $("count").textContent += ` (the last ${FEED_MAX} shown)`;
  if (stick) article.scrollIntoView({ behavior: "smooth", block: "end" });
  scheduleColours();
}

// Only the last FEED_MAX captures stay, their screenshots with them (G.images holds them weakly), and their colours.
// The capture being read stays where it is on the screen, as the ones above it go.
function trimFeed(stick) {
  const shown = [...$("feed").querySelectorAll(".mc-capture")];
  const old = shown.slice(0, Math.max(0, shown.length - FEED_MAX));
  if (!old.length) return;
  const anchor = stick ? null : shown.slice(old.length).find((article) => article.getBoundingClientRect().bottom > 0);
  const top = anchor ? anchor.getBoundingClientRect().top : 0;
  for (const article of old) {
    gameState.audio.delete(article.dataset.capture || article.dataset.live);
    article.remove();
  }
  if (anchor) window.scrollBy(0, anchor.getBoundingClientRect().top - top);
}

// Whether a text has a word that's new to the user, as the colours tell (a word missing from the dictionaries isn't).
// When it can't be told (no dictionary, MiningCat too slow...): true, the capture is kept as without this check.
async function hasNewWord(text) {
  const asked = MiningCatMining.api("/api/words/segment", { language: gameState.language, text }).then(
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
  else if (data.type === "audio" && gameState.audio.has(data.id)) gameState.audio.set(data.id, data);
  else if (data.type === "skipped") notice(`Nothing captured: ${data.reason}`);
  else if (data.type === "failed") notice(`Capture failed: ${data.reason}`);
  // A capture that is not shown (no new word in it) gets no notice.
  else if (data.type === "silent" && (!data.id || gameState.audio.has(data.id))) notice(`No sound: ${data.reason}`);
}

// The messages are handled in the order they came: a capture waits for its words' statuses, and its sound with it.
let arrivals = Promise.resolve();

function connect() {
  const socket = new WebSocket(`${gameState.pageUrl.replace(/^http/, "ws")}ws`);
  gameState.socket = socket;
  socket.onopen = () => setStatus("listening", true);
  socket.onmessage = (event) => {
    const data = JSON.parse(event.data);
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
    gameState.pageUrl = state.page_url;
    gameState.sourceName = state.settings.source_name;
    gameState.profile = state.settings.profile;
    gameState.recording = state.settings.record_audio;
    // A folder's screenshots are all in the history already: no live image, nothing to capture by hand.
    const source = (state.sources || []).find((source) => source.id === state.settings.source);
    $("live-toggle").hidden = $("capture").hidden = Boolean(source && source.folder);
    if (state.running && state.language_tag) {
      gameState.language = state.language_tag;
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

// The clip is cut as soon as a word of the capture is looked up, so the card creator finds it.
// If the line is still being said, the capture server cuts it again, longer, once it is over.
async function cutClip(event) {
  const article = captureOf(event.target);
  const id = article && article.dataset.capture;
  // A live line's clip is only asked for when one of its words is looked up.
  if (id && article.matches(".mc-live-line") && !gameState.audio.has(id) && gameState.recording)
    gameState.audio.set(id, true);
  if (!id || gameState.audio.get(id) !== true || event.target.closest(".mc-replay")) return;
  try {
    await clipOf(id);
  } catch {
    gameState.audio.delete(id); // The clip is too old, or the capture stopped.
  }
}

// The clip of a capture's line: cut now if the line is still being said. Throws when its sound is gone.
async function clipOf(id) {
  const clip = gameState.audio.get(id);
  if (clip && clip !== true) return clip;
  const info = await MiningCatMining.api(`/api/game/audio/${encodeURIComponent(id)}/info`, {});
  if (gameState.audio.has(id)) gameState.audio.set(id, info);
  return info;
}

// Plays a capture's line again, as the card would have it (the span found in its clip, with the same margin).
async function replay(id, button) {
  if (gameState.player) gameState.player.pause();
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
    gameState.player = new Audio(data);
    await gameState.player.play();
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
  button.addEventListener("click", (event) => {
    event.stopPropagation(); // A click on the button is not a lookup.
    replay(id, button);
  });
  return button;
}

// The card creator's waveform shows the line found in the capture's clip, with a small margin around it.
const AUDIO_MARGIN_S = 0.2;
function sentenceRange(_text, node) {
  const article = captureOf(node);
  const clip = article && gameState.audio.get(article.dataset.capture);
  if (!clip || clip === true) return null;
  gameState.lookedUp = article.dataset.capture;
  // The times are in this capture's own clip; it's longer once cut again, when its line was still being said.
  return {
    start: clip.start,
    end: clip.end,
    before: AUDIO_MARGIN_S,
    after: AUDIO_MARGIN_S,
    key: `${gameState.lookedUp}:${clip.duration}`,
  };
}

// …and any span of the clip: WAV for the waveform, the format of the settings for the card.
async function audioSpan(start, end, format = "card") {
  const data = await MiningCatMining.api(`/api/game/audio/${encodeURIComponent(gameState.lookedUp)}`, {
    start,
    end,
    format,
  });
  return { data: data.data, name: data.name };
}

// The source name can be changed in the Games page while capturing.
async function refreshSourceName() {
  try {
    gameState.sourceName = (await MiningCatMining.api("/api/game/state")).settings.source_name;
  } catch {
    // The current source name is kept.
  }
}

// The capture server has no CORS headers: these requests are fire-and-forget ("no-cors").
function post(path) {
  if (gameState.pageUrl) fetch(gameState.pageUrl + path, { method: "POST", mode: "no-cors" }).catch(() => {});
}

function init() {
  resetFeed();
  MiningCatLive.init({
    pageUrl: () => gameState.pageUrl,
    language: () => gameState.language || "und",
    profile: () => gameState.profile,
  });
  $("capture").addEventListener("click", () => post("capture"));
  $("clear").addEventListener("click", () => post("clear"));
  window.addEventListener("focus", refreshSourceName);
  MiningCatMining.onAnalysis(markRecommended);
  // Before the popup's own click handler, so that the clip is being cut while the definitions load.
  $("game").addEventListener("pointerdown", cutClip, true);
  MiningCatMining.attach($("game"), {
    getLanguage: () => gameState.language || "und",
    getSource: () => gameState.sourceName || "Video game",
    getMode: () => "click",
    isVertical: () => false,
    hasAudio: () => gameState.audio.size > 0,
    sentenceRange,
    audioSpan,
    getImage: (node) => {
      const live = MiningCatLive.imageOf(node);
      if (live) return { data: live, name: "screenshot.webp" };
      const article = captureOf(node);
      const data = article && gameState.images.get(article);
      return data ? { data, name: "screenshot.webp" } : null;
    },
  });
  waitForCapture();
}

document.addEventListener("DOMContentLoaded", init);
