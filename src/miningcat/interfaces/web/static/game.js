// The video game page shows the captures of `python -m miningcat game serve`, with the dictionary popup, word colours and card creator.
// The capture server pushes each capture through its websocket, and its screenshot becomes the card's image.
// When the window's sound is recorded, the line's audio is chosen on the card creator's waveform.
"use strict";

const $ = (id) => document.getElementById(id);
const feedEl = $("feed");
const statusEl = $("status");
const stopEl = $("stop");
const emptyEl = $("empty");
const countEl = $("count");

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
  statusEl.textContent = text;
  statusEl.classList.toggle("text-success", live);
  statusEl.classList.toggle("text-body-secondary", !live);
  statusEl.classList.remove("text-warning-emphasis");
}

// A capture asked for gave nothing (no text in the text area...): said for a few seconds, then "listening" again.
function notice(text) {
  setStatus(text);
  statusEl.classList.add("text-warning-emphasis");
  gameState.noticeTimer = setTimeout(() => setStatus(translate("game.live"), true), 5000);
}

function resetFeed() {
  for (const el of document.querySelectorAll(".mc-capture")) el.remove();
  MiningCatMining.clearColours("main");
  gameState.count = 0;
  gameState.audio.clear();
  countEl.textContent = "";
  emptyEl.hidden = false;
  emptyEl.innerHTML = translate("game.waiting_for_capture");
}

// Colours every line again once captures stop arriving (cheap: segmentations are cached by the server).
// The lines already there keep their colours meanwhile.
function scheduleColours() {
  clearTimeout(gameState.colourTimer);
  gameState.colourTimer = setTimeout(
    () => MiningCatMining.colourWords(feedEl, gameState.language, "main", { keep: true }),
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
  for (const article of feedEl.querySelectorAll(".mc-capture")) {
    article.classList.remove("i1");
    article.removeAttribute("title");
  }
  for (const unit of analysis ? analysis.units : []) {
    if (!unit.recommended) continue;
    unit.element.classList.add("i1");
    unit.element.title = translate("mining.recommended_only_new", { range: unit.targetRange.toString() });
  }
}

// A live line that went on after a pause: its entry is replaced by the whole line.
function replaceLine(data) {
  const article =
    data.live && [...feedEl.querySelectorAll(".mc-capture")].find((capture) => capture.dataset.live === data.id);
  if (!article) return false;
  article.querySelector(".mc-text").textContent = data.text;
  article.querySelector(".mc-capture-shot").src = data.image;
  gameState.images.set(article, data.image);
  if (data.audio) gameState.audio.set(data.id, data.audio);
  scheduleColours();
  return true;
}

function addCapture(data) {
  emptyEl.hidden = true;
  // The line is what is mined, with its time and its buttons under it.
  const article = document.createElement("article");
  article.className = "mc-capture";
  const line = document.createElement("p");
  line.className = "mc-text";
  line.lang = gameState.language;
  line.textContent = data.text;
  const meta = document.createElement("div");
  meta.className = "mc-capture-meta";
  // CSS shows the meta line, so it is neither coloured nor looked up.
  meta.dataset.meta = data.live ? data.ts : `${data.ts} · ${data.ms} ms`;
  const img = document.createElement("img");
  img.className = "mc-capture-shot";
  img.src = data.image;
  img.alt = "";
  article.append(line, meta, img);
  gameState.images.set(article, data.image);
  if (data.live) article.dataset.live = data.id;
  if (data.id && data.audio) {
    article.dataset.capture = data.id;
    gameState.audio.set(data.id, data.audio);
    meta.append(replayButton(data.id));
  }
  meta.append(imageButton(article));
  const feed = feedEl;
  const stick = feed.scrollTop + feed.clientHeight >= feed.scrollHeight - 80;
  feed.append(article);
  gameState.count += 1;
  trimFeed(stick);
  countEl.textContent = translate("game.captures_count", {
    count: gameState.count,
    s: gameState.count > 1 ? "s" : "",
  });
  if (gameState.count > FEED_MAX) countEl.textContent += " " + translate("game.last_shown", { count: FEED_MAX });
  if (stick) requestAnimationFrame(() => (feed.scrollTop = feed.scrollHeight));
  scheduleColours();
}

// Only the last FEED_MAX captures stay, their screenshots with them (G.images holds them weakly), and their colours.
// The capture being read stays where it is on the screen, as the ones above it go.
function trimFeed(stick) {
  const shown = [...feedEl.querySelectorAll(".mc-capture")];
  const old = shown.slice(0, Math.max(0, shown.length - FEED_MAX));
  if (!old.length) return;
  // All layout reads happen here, before any DOM write, so the browser computes layout once.
  const edge = feedEl.getBoundingClientRect().top;
  const rects = shown.map((article) => article.getBoundingClientRect());
  const anchorIndex = stick ? -1 : rects.findIndex((rect, index) => index >= old.length && rect.bottom > edge);
  // The anchor shifts up by the total vertical span of the removed articles above it.
  const shift = anchorIndex >= 0 ? rects[old.length - 1].bottom - rects[0].top : 0;
  for (const article of old) {
    gameState.audio.delete(article.dataset.capture || article.dataset.live);
    article.remove();
  }
  if (anchorIndex >= 0) feedEl.scrollBy(0, -shift);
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
  else if (data.type === "skipped") notice(translate("game.nothing_captured", { reason: data.reason }));
  else if (data.type === "failed") notice(translate("game.capture_failed", { reason: data.reason }));
  // A capture that is not shown (no new word in it) gets no notice.
  else if (data.type === "silent" && (!data.id || gameState.audio.has(data.id)))
    notice(translate("game.no_sound_reason", { reason: data.reason }));
}

// The messages are handled in the order they came: a capture waits for its words' statuses, and its sound with it.
let arrivals = Promise.resolve();

function connect() {
  const socket = new WebSocket(`${gameState.pageUrl.replace(/^http/, "ws")}ws`);
  gameState.socket = socket;
  socket.onopen = () => setStatus(translate("game.live"), true);
  socket.onmessage = (event) => {
    const data = JSON.parse(event.data);
    const newWord = data.type === "capture" && (data.live || data.auto) ? hasNewWord(data.text) : null;
    arrivals = arrivals.then(() => receive(data, newWord)).catch((err) => console.error(err));
  };
  socket.onclose = () => {
    setStatus(translate("game.capture_stopped"));
    setTimeout(waitForCapture, 2000);
  };
}

// What is captured is chosen in Games, and only shown here.
function showCapture(state) {
  const { settings } = state;
  $("game-facts").hidden = !settings.has_window;
  $("fact-window").textContent = settings.window_label || translate("game.selected");
  $("fact-window").title = settings.window_label;
  $("fact-trigger").textContent = settings.continuous ? translate("game.when_text_changes") : settings.hotkey;
  $("fact-area").textContent = settings.text_region ? translate("game.selected") : translate("game.not_selected");
  stopEl.hidden = !state.running;
}

async function stopCapture() {
  stopEl.disabled = true;
  try {
    await MiningCatMining.api("/api/game/stop", {});
    stopEl.hidden = true;
  } catch (err) {
    notice(err.message);
  } finally {
    stopEl.disabled = false;
  }
}

// The capture server only answers while the capture runs: wait for it, and learn its language.
async function waitForCapture() {
  try {
    const state = await MiningCatMining.api("/api/game/state");
    gameState.pageUrl = state.page_url;
    gameState.sourceName = state.settings.source_name;
    gameState.profile = state.settings.profile;
    gameState.recording = state.settings.record_audio;
    showCapture(state);
    // A folder's screenshots are all in the history already: no live image, nothing to capture by hand.
    const source = (state.sources || []).find((source) => source.id === state.settings.source);
    $("live-toggle").hidden = $("capture").hidden = Boolean(source && source.folder);
    if (state.running && state.language_tag) {
      gameState.language = state.language_tag;
      setStatus(translate("game.connecting"));
      connect();
      return;
    }
    setStatus(translate("game.capture_not_running"));
  } catch {
    setStatus(translate("game.miningcat_not_answering"));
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
    button.title = err && err.message ? err.message : translate("game.sound_is_gone");
  }
}

function captureButton(name, icon, title, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = name;
  button.title = title;
  button.setAttribute("aria-label", title);
  button.innerHTML = `<i class="bi bi-${icon}" aria-hidden="true"></i>`;
  button.addEventListener("click", (event) => {
    event.stopPropagation(); // A click on the button is not a lookup.
    action(button);
  });
  return button;
}

const replayButton = (id) =>
  captureButton("mc-replay", "volume-up", translate("mining.play_sentence"), (button) => replay(id, button));

const imageButton = (article) =>
  captureButton("mc-capture-image", "image", translate("common.show_screenshot"), (button) => {
    const open = article.classList.toggle("open");
    button.title = open ? translate("common.hide_screenshot") : translate("common.show_screenshot");
    button.setAttribute("aria-label", button.title);
    if (open) article.scrollIntoView({ block: "nearest" });
  });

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
  stopEl.addEventListener("click", stopCapture);
  $("clear").addEventListener("click", () => post("clear"));
  window.addEventListener("focus", refreshSourceName);
  MiningCatMining.onAnalysis(markRecommended);
  // Before the popup's own click handler, so that the clip is being cut while the definitions load.
  $("game").addEventListener("pointerdown", cutClip, true);
  MiningCatMining.attach($("game"), {
    getLanguage: () => gameState.language || "und",
    getSource: () => gameState.sourceName || translate("tools_games.source_name_placeholder"),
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
