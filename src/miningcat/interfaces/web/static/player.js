"use strict";

const $ = (id) => document.getElementById(id);

// The language studied (see application/study_language.py): {id, name, tag, tags: [{tag, label}]}.
const STUDY = JSON.parse(document.body.dataset.study || "null");
const SUBTITLE_EXT = /\.(srt|vtt|ass|ssa)$/i;
const SAVE_EVERY_MS = 5000;
const SEEK_STEP_S = 5;
const AUTO_PAUSE_EARLY_S = 0.05; // Pausing just before the end keeps the subtitle on screen.
const SCREENSHOT_MAX_WIDTH = 1280;
const POLL_MS = 1500;

const playerState = {
  settings: null,
  extensions: [],
  subtitleExtensions: [],
  video: null,
  prefs: {},
  progress: {},
  audioTracks: [],
  cues: [],
  second: [],
  raw: { cues: [], second: [] },
  primaryId: "",
  secondaryId: "",
  active: null,
  activeSecond: null,
  pauseAt: null,
  selection: null, // These are the subtitle lines selected in the list for the next card, as {first, last}.
  looping: false,
  lastSaved: 0,
  listHoldUntil: 0, // After the user scrolls the list, it is not scrolled automatically for a moment.
  pollTimer: null,
  libraryTimer: null,
  osdTimer: null,
  token: 0,
  fileVersion: 0,
  translationTarget: null, // This is the language the second subtitles are translated to in the settings, as {id, name}, or null.
  translationModel: "", // This is the name of the model translating them, from the settings.
  translationTimer: null, // This changes when the video is prepared again, so the browser does not reuse the old file.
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
    throw Object.assign(new Error(data.error || `Request failed (${res.status})`), { title: data.title || "Error" });
  return data;
}

// Resolves to whether the button of value true was clicked (ui.js).
function showDialog(title, message, buttons) {
  return MiningCatUI.dialog(title, message, buttons).then((value) => value === "true");
}
const showError = (err) => showDialog(err.title || "Error", err.message || String(err));

function storageGet(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function storageSet(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // A private window blocks storage.
  }
}

function formatTime(seconds, withHours = false) {
  const totalSeconds = Math.max(0, Math.floor(seconds || 0));
  const hours = Math.floor(totalSeconds / 3600),
    minutes = Math.floor((totalSeconds % 3600) / 60),
    sec = String(totalSeconds % 60).padStart(2, "0");
  return hours || withHours ? `${hours}:${String(minutes).padStart(2, "0")}:${sec}` : `${minutes}:${sec}`;
}

function fileUrl() {
  return `/player/api/videos/${playerState.video.id}/file?v=${playerState.fileVersion}`;
}

// This section handles library.

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// Over a thumbnail: the video being prepared or downloaded, or its error.
function thumbnailState(text, error) {
  const overlay = node("div", "mc-cover-state", text);
  overlay.toggleAttribute("data-error", error);
  return overlay;
}

async function removeVideo(video) {
  const ok = await showDialog(
    "Remove video",
    `Remove “${video.title}” from the library? Your original file isn't touched.`,
    [
      { label: "Cancel", value: false },
      { label: "Remove", value: true, primary: true },
    ],
  );
  if (!ok) return;
  try {
    await api(`/player/api/videos/${video.id}/delete`, {});
    showLibrary();
  } catch (err) {
    showError(err);
  }
}

function unreadyText(video) {
  if (video.status === "error") return "Error";
  return video.step === "encoding" ? `Converting… ${Math.round(video.progress || 0)}%` : "Preparing…";
}

function videoCard(video) {
  const opens = video.status === "ready" || video.status === "error";
  const card = node(opens ? "a" : "div", "mc-cover");
  if (opens) card.href = `/player/${video.id}`;
  card.dataset.video = video.id;
  const layers = [];
  if (video.thumb) layers.push(MiningCatLibrary.picture(`/player/api/videos/${video.id}/thumb?v=${video.added}`));
  if (video.status !== "ready") {
    const overlay = thumbnailState(unreadyText(video), video.status === "error");
    if (video.error) overlay.title = video.error;
    layers.push(overlay);
  }
  if (video.duration) layers.push(node("span", "mc-cover-length", formatTime(video.duration)));
  const tracks = video.tracks ? `${video.tracks} subtitle track${video.tracks > 1 ? "s" : ""}` : "No subtitles";
  card.append(
    MiningCatLibrary.art(...layers),
    ...MiningCatLibrary.details({ title: video.title, percent: video.percent, verb: "watched", about: tracks }),
    MiningCatLibrary.button("x-lg", `Remove ${video.title} from the library`, "end", () => removeVideo(video)),
  );
  return card;
}

// Each video's comprehension is fetched one after the other, since subtitles never analysed take a moment.
// It is kept while the library refreshes during a download and fetched again when the library opens.
let comprehensionToken = 0;
const comprehensionCache = new Map();
async function loadComprehension(list) {
  const token = ++comprehensionToken;
  for (const video of list) {
    if (token !== comprehensionToken) return;
    const cover = document.querySelector(`[data-video="${video.id}"]`);
    if (!cover || video.status !== "ready" || !video.tracks) continue;
    if (!comprehensionCache.has(video.id)) {
      MiningCatLibrary.setKnown(cover, "…");
      try {
        comprehensionCache.set(video.id, (await api(`/player/api/videos/${video.id}/comprehension`)).comprehension);
      } catch {
        comprehensionCache.set(video.id, null);
      }
      if (token !== comprehensionToken) return;
    }
    MiningCatLibrary.showComprehension(cover, comprehensionCache.get(video.id), "subtitle lines");
  }
}

function downloadCard(job) {
  const card = node("div", "mc-cover");
  const failed = job.status === "error";
  card.append(
    MiningCatLibrary.art(thumbnailState(failed ? "Download failed" : "Downloading…", failed)),
    MiningCatLibrary.name(job.url),
  );
  if (job.error) {
    const dismiss = MiningCatLibrary.button("x-lg", "Dismiss", "end", async () => {
      await api(`/player/api/downloads/${job.id}/dismiss`, {}).catch(() => {});
      showLibrary();
    });
    card.append(node("div", "small text-danger text-break", job.error), dismiss);
  }
  return card;
}

async function showLibrary(refresh = false) {
  if (!refresh) comprehensionCache.clear();
  clearTimeout(playerState.libraryTimer);
  closeVideo();
  $("watch").hidden = true;
  $("library").hidden = false;
  document.title = "MiningCat Player";
  const data = await api("/player/api/videos");
  playerState.extensions = data.extensions;
  playerState.subtitleExtensions = data.subtitle_extensions;
  $("lib-formats").textContent =
    `Videos: ${data.extensions.join(", ")} · Subtitles: ${data.subtitle_extensions.join(", ")}. ` +
    "Drop a video with its subtitles, or paste a link (YouTube, Instagram, Bilibili): its captions come with it.";
  $("video-input").accept = [...data.extensions, ...data.subtitle_extensions].map((item) => `.${item}`).join(",");
  $("video-grid").replaceChildren(...data.downloads.map(downloadCard), ...data.videos.map(videoCard));
  $("lib-empty").hidden = data.videos.length + data.downloads.length > 0;
  loadComprehension(data.videos);
  const busy =
    data.downloads.some((job) => job.status === "downloading") ||
    data.videos.some((video) => video.status === "queued" || video.status === "preparing");
  if (busy)
    playerState.libraryTimer = setTimeout(() => {
      if (!$("library").hidden) showLibrary(true).catch(() => {});
    }, POLL_MS);
}

// Raw upload with progress: a movie is sent as the request's body and written to disk as it arrives.
function uploadVideo(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/player/api/videos?name=${encodeURIComponent(file.name)}`);
    xhr.setRequestHeader("X-MiningCat", "1");
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total);
    });
    xhr.addEventListener("load", () => {
      let data = {};
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        // The answer is not JSON.
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data.video);
      else
        reject(
          Object.assign(new Error(data.error || `Upload failed (${xhr.status})`), { title: data.title || "Upload" }),
        );
    });
    xhr.addEventListener("error", () => reject(new Error("The upload failed.")));
    xhr.send(file);
  });
}

async function uploadSubtitles(videoId, files) {
  const form = new FormData();
  for (const file of files) form.append("files", file);
  const res = await fetch(`/player/api/videos/${videoId}/subtitles`, {
    method: "POST",
    body: form,
    headers: { "X-MiningCat": "1" },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || "Upload failed"), { title: data.title || "Subtitles" });
  return data;
}

const stem = (name) => name.replace(/\.[^.]+$/, "");

// Subtitles go with the video whose name starts like theirs (movie.mkv + movie.en.srt), or with the only video dropped.
async function handleFiles(fileList) {
  const files = [...fileList];
  const vids = files.filter((file) => !SUBTITLE_EXT.test(file.name));
  const subs = files.filter((file) => SUBTITLE_EXT.test(file.name));
  const status = $("lib-status");
  const errors = [];
  if (!vids.length && subs.length) {
    status.textContent = "";
    showDialog(
      "Subtitles",
      "Drop subtitles together with their video, or open the video and add them in its settings (Aa).",
    );
    return;
  }
  for (const file of vids) {
    try {
      const video = await uploadVideo(file, (ratio) => {
        status.textContent = `Uploading ${file.name}… ${Math.round(ratio * 100)}%`;
      });
      const own = subs.filter((subtitle) => stem(subtitle.name).startsWith(stem(file.name)) || vids.length === 1);
      if (own.length) {
        status.textContent = `Adding the subtitles of ${file.name}…`;
        const result = await uploadSubtitles(video.id, own);
        errors.push(...result.errors);
      }
    } catch (err) {
      errors.push(`${file.name}: ${err.message}`);
    }
  }
  status.textContent = errors.length
    ? errors.join("\n")
    : vids.length
      ? `Added ${vids.length} video${vids.length > 1 ? "s" : ""}.`
      : "";
  showLibrary();
}

async function fillUrlLanguages() {
  const select = $("url-language");
  try {
    // The converter's variants of the language studied: only worth a choice when there are several.
    const { languages, default_language: fallback } = await api("/api/options");
    select.replaceChildren(...languages.map((language) => new Option(language.label, language.id)));
    const saved = storageGet("miningcat-player-language");
    select.value = languages.some((language) => language.id === saved) ? saved : fallback || "";
    select.hidden = languages.length <= 1;
  } catch {
    select.hidden = true;
  }
}

function wireLibrary() {
  $("add-videos").addEventListener("click", () => $("video-input").click());
  $("video-input").addEventListener("change", (event) => {
    handleFiles(event.target.files);
    event.target.value = "";
  });
  const drop = $("lib-drop");
  const over = ["border-primary", "bg-primary-subtle"];
  drop.addEventListener("dragover", (event) => {
    event.preventDefault();
    drop.classList.add(...over);
  });
  drop.addEventListener("dragleave", () => drop.classList.remove(...over));
  drop.addEventListener("drop", (event) => {
    event.preventDefault();
    drop.classList.remove(...over);
    if (event.dataTransfer.files.length) handleFiles(event.dataTransfer.files);
  });
  $("url-language").addEventListener("change", (event) => storageSet("miningcat-player-language", event.target.value));
  $("url-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api("/player/api/videos/url", {
        url: $("url-input").value.trim(),
        language: $("url-language").value || null,
      });
      $("url-input").value = "";
      showLibrary();
    } catch (err) {
      showError(err);
    }
  });
  fillUrlLanguages();
}

// This section handles opening a video.

function effectiveLanguage() {
  return playerState.prefs.language || (playerState.video && playerState.video.language) || STUDY.tag;
}
// Each track has a timing where video time = scale × track time + offset.
// P.cues and P.second are in the video's time, while P.raw is in the tracks' own time.
const NO_TIMING = { offset: 0, scale: 1 };
const timingOf = (trackId) => (playerState.prefs.timings || {})[trackId] || NO_TIMING;
const timed = (cues, timing) =>
  cues.map((cue) => ({
    ...cue,
    start: timing.scale * cue.start + timing.offset,
    end: timing.scale * cue.end + timing.offset,
  }));

function applyTimings() {
  playerState.cues = timed(playerState.raw.cues, timingOf(playerState.primaryId));
  playerState.second = timed(playerState.raw.second, timingOf(playerState.secondaryId));
  playerState.active = playerState.activeSecond = null;
}

function screenMessage(text, action) {
  $("screen-msg").hidden = !text;
  $("screen-text").textContent = text || "";
  const btn = $("screen-action");
  btn.hidden = !action;
  if (action) {
    btn.textContent = action.label;
    btn.onclick = action.run;
  }
}

async function openVideo(id) {
  const token = ++playerState.token;
  clearTimeout(playerState.libraryTimer);
  $("library").hidden = true;
  $("watch").hidden = false;
  const data = await api(`/player/api/videos/${id}`);
  if (token !== playerState.token) return;
  playerState.video = data.video;
  playerState.prefs = data.prefs || {};
  playerState.progress = data.progress || {};
  playerState.audioTracks = data.audio_tracks || [];
  document.title = `${playerState.video.title} · MiningCat`;
  $("video-title").textContent = playerState.video.title;
  syncVideoSettings();
  await loadTracks();
  waitUntilReady(token);
  followTranslation(token);
}

function closeVideo() {
  playerState.token++;
  clearTimeout(playerState.pollTimer);
  if (playerState.video) saveProgress(true);
  const video = $("video");
  video.pause();
  video.removeAttribute("src");
  video.load();
  playerState.video = null;
  playerState.cues = [];
  playerState.second = [];
  playerState.raw = { cues: [], second: [] };
  clearTimeout(playerState.translationTimer);
  if (window.MiningCatMining) {
    MiningCatMining.hide();
    MiningCatMining.clearColours();
  }
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
}

function preparationText(video) {
  if (video.status === "queued") return "Preparing the video…";
  const pct = `${Math.round(video.progress || 0)}%`;
  const left = video.eta
    ? ` · about ${video.eta >= 90 ? `${Math.round(video.eta / 60)} min` : `${video.eta} s`} left`
    : "";
  switch (video.step) {
    case "subtitles":
      return "Reading the subtitles inside the video…";
    case "thumbnail":
      return "Making the thumbnail…";
    case "remuxing":
      return `Repackaging the video for your browser (no re-encoding)… ${pct}`;
    case "encoding":
      return `Your browser can't decode this video: converting it… ${pct}${left}`;
    default:
      return "Preparing the video…";
  }
}

// A new video is prepared by the server first (thumbnail, subtitles inside it, a copy for the browser if needed).
function waitUntilReady(token) {
  clearTimeout(playerState.pollTimer);
  const video = playerState.video;
  if (video.status === "ready") {
    screenMessage("");
    loadSource();
    return;
  }
  if (video.status === "error") {
    screenMessage(`This video couldn't be prepared:\n${video.error || "unknown error"}`, {
      label: "Try again",
      run: () => prepareAgain(null),
    });
    return;
  }
  screenMessage(preparationText(video));
  playerState.pollTimer = setTimeout(async () => {
    try {
      const data = await api(`/player/api/videos/${video.id}`);
      if (token !== playerState.token) return;
      const trackCount = playerState.video.tracks.length;
      playerState.video = data.video;
      playerState.audioTracks = data.audio_tracks || [];
      if (playerState.video.tracks.length !== trackCount) {
        syncVideoSettings();
        await loadTracks();
      }
      waitUntilReady(token);
    } catch (err) {
      screenMessage(err.message);
    }
  }, POLL_MS);
}

async function prepareAgain(level) {
  try {
    playerState.progress = { time: $("video").currentTime || playerState.progress.time || 0 };
    $("video").removeAttribute("src");
    $("video").load();
    playerState.video = (await api(`/player/api/videos/${playerState.video.id}/prepare`, level ? { level } : {})).video;
    playerState.fileVersion = Date.now();
    waitUntilReady(playerState.token);
  } catch (err) {
    showError(err);
  }
}

function loadSource() {
  const video = $("video");
  if (video.getAttribute("src") === fileUrl()) return;
  video.src = fileUrl();
  video.load();
}

function onLoadedMetadata() {
  const video = $("video");
  const start = Number(playerState.progress.time) || 0;
  if (start > 5 && (!video.duration || start < video.duration - 5)) video.currentTime = start;
  // Without hardware HEVC decoding, some browsers play the sound without the picture.
  if (playerState.video.video_codec && !video.videoWidth) unplayable();
  update();
}

// What the browser says about the video's codec, in an MP4 ("" when it surely can't decode it).
function canDecode(video) {
  const tenBit = /10/.test(video.pix_fmt || "");
  const types = {
    h264: `video/mp4; codecs="${tenBit ? "avc1.6e0028" : "avc1.640028"}"`,
    hevc: `video/mp4; codecs="${tenBit ? "hvc1.2.4.L120.90" : "hvc1.1.6.L120.90"}"`,
    av1: 'video/mp4; codecs="av01.0.08M.08"',
    vp9: 'video/mp4; codecs="vp09.00.40.08"',
  };
  return Boolean(types[video.video_codec] && $("video").canPlayType(types[video.video_codec]));
}

// When the browser cannot play the file, the same streams are tried in an MP4 first, which takes a second or two (Safari plays HEVC, but not in MKV).
// If the browser cannot decode it at all, the video is encoded again, which takes minutes.
function unplayable() {
  const video = playerState.video;
  const level = video.level || "auto";
  const next = level === "auto" && canDecode(video) ? "remux" : level !== "encode" ? "encode" : null;
  if (!next) {
    screenMessage(
      "Your browser can't play this video, even converted. Try another browser (Chrome plays the most formats).",
    );
    return;
  }
  prepareAgain(next);
}

function saveProgress(now = false) {
  const video = $("video");
  if (!playerState.video || !video.currentTime || (!now && Date.now() - playerState.lastSaved < SAVE_EVERY_MS)) return;
  playerState.lastSaved = Date.now();
  fetch(`/player/api/videos/${playerState.video.id}/progress`, {
    method: "POST",
    keepalive: true,
    headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
    body: JSON.stringify({ time: video.currentTime }),
  }).catch(() => {});
}

// This section handles subtitles.

// `punctuation`: the subtitles studied, in the punctuation of their language when the settings say so (, → ，).
async function fetchCues(trackId, punctuation = false) {
  if (!trackId) return [];
  const query =
    punctuation && playerState.settings.fullwidth_punctuation
      ? `?punctuation=${encodeURIComponent(effectiveLanguage())}`
      : "";
  try {
    return (await api(`/player/api/videos/${playerState.video.id}/subtitles/${trackId}${query}`)).cues;
  } catch {
    return [];
  }
}

// The displayed tracks: the ones chosen for this video, else the first one.
async function loadTracks() {
  const tracks = playerState.video.tracks || [];
  const ids = new Set(tracks.map((track) => track.id));
  const primary = ids.has(playerState.prefs.primary)
    ? playerState.prefs.primary
    : playerState.prefs.primary === undefined && tracks[0]
      ? tracks[0].id
      : "";
  const secondary =
    ids.has(playerState.prefs.secondary) && playerState.prefs.secondary !== primary ? playerState.prefs.secondary : "";
  const [cues, second] = await Promise.all([fetchCues(primary, true), fetchCues(secondary)]);
  playerState.raw = { cues, second };
  playerState.primaryId = primary;
  playerState.secondaryId = secondary;
  applyTimings();
  playerState.selection = null;
  $("set-primary").value = primary;
  $("set-secondary").value = secondary;
  $("remove-subs").disabled = !primary;
  $("timing-status").textContent = "";
  syncTimings();
  renderList();
  update();
}

function renderList() {
  const lang = effectiveLanguage();
  const items = playerState.cues.map((cue, index) => {
    const li = document.createElement("li");
    li.className = "cue";
    li.dataset.i = String(index);
    const select = document.createElement("input");
    select.type = "checkbox";
    select.className = "form-check-input cue-select";
    select.dataset.mcIgnore = "";
    select.title = "Select this line for the card (with the lines next to it, for a sentence split across lines)";
    select.setAttribute("aria-label", "Select this line");
    const time = document.createElement("button");
    time.type = "button";
    time.className = "cue-time";
    time.dataset.mcIgnore = "";
    time.textContent = formatTime(cue.start);
    time.title = "Go to this subtitle";
    const text = document.createElement("p");
    text.className = "cue-text";
    text.lang = lang;
    text.textContent = cue.text;
    li.append(select, time, text);
    return li;
  });
  $("cues").replaceChildren(...items);
  renderSelection();
  $("cues-empty").hidden = playerState.cues.length > 0 || !playerState.video;
  colourList();
}

// The list's words are read even with the colours off: they give the comprehension and the recommended lines.
function colourList() {
  if (!window.MiningCatMining) return;
  if (!playerState.cues.length) MiningCatMining.clearColours("list");
  else
    MiningCatMining.colourWords($("cues"), effectiveLanguage(), "list", {
      paint: playerState.settings.colors !== "off",
    });
}

// This section handles comprehension & recommended lines.

const percentText = (percent) =>
  percent === null || percent === undefined ? "" : `${percent >= 99.95 ? 100 : percent.toFixed(1)}% known`;

// Each subtitle line is a sentence: it's recommended (i+1) when every word but one new word is known.
// Recomputed whenever the list's words or their statuses change (a card made, a word marked known...).
function showComprehension(key) {
  if (key !== "list") return;
  const analysis = MiningCatMining.analyse(
    "list",
    (node) => node.parentElement && node.parentElement.closest("li.cue"),
  );
  playerState.recommended = [];
  for (const li of $("cues").children) {
    li.classList.remove("i1");
    li.removeAttribute("title");
  }
  for (const unit of analysis ? analysis.units : []) {
    if (!unit.recommended) continue;
    unit.element.classList.add("i1");
    unit.element.title = `Recommended: “${unit.targetRange.toString()}” is the only new word`;
    playerState.recommended.push(Number(unit.element.dataset.i));
  }
  playerState.recommended.sort((left, right) => left - right);
  $("cue-summary").hidden = !analysis || !analysis.total;
  if (analysis && analysis.total) {
    $("comp-summary").textContent = `${percentText(analysis.percent)} · ${playerState.recommended.length} i+1`;
    const i1 = analysis.units.filter((unit) => unit.i1).length;
    $("comp-summary").title =
      `${analysis.known} known, ${analysis.learning} learning and ${analysis.new} new words in these subtitles. ` +
      `${i1} lines have only one new word` +
      (analysis.frequency
        ? `, ${playerState.recommended.length} of them a frequent one (up to #${analysis.frequency.limit.toLocaleString(UI_LOCALE)} of “${analysis.frequency.title}”).`
        : ".");
  }
}

function nextRecommended(cur) {
  const next = (playerState.recommended || []).find((cueIndex) => cueIndex > cur);
  if (next === undefined) osd("No recommended line after this one");
  else seekToCue(next);
}

function colourOverlay() {
  if (!window.MiningCatMining) return;
  if (playerState.settings.colors === "off") MiningCatMining.clearColours("overlay");
  else MiningCatMining.colourWords($("sub-primary"), effectiveLanguage(), "overlay");
}

// Indices of the cues shown at time t (several when they overlap).
function activeAt(cues, time) {
  let lo = 0,
    hi = cues.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (cues[mid].start <= time) lo = mid + 1;
    else hi = mid;
  }
  const out = [];
  for (let index = lo - 1; index >= 0 && index >= lo - 8; index--) if (cues[index].end > time) out.unshift(index);
  return out;
}

// Index of the last cue that started at time t, -1 before the first one.
function lastStarted(time) {
  let lo = 0,
    hi = playerState.cues.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (playerState.cues[mid].start <= time + 0.001) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}

function renderLines(box, cues, indices, lookup) {
  box.replaceChildren(
    ...indices.map((cueIndex) => {
      const paragraph = document.createElement("p");
      paragraph.textContent = cues[cueIndex].text;
      if (lookup) {
        paragraph.dataset.i = String(cueIndex);
        paragraph.lang = effectiveLanguage();
        paragraph.classList.toggle("selected", inSelection(cueIndex));
      }
      return paragraph;
    }),
  );
}

function update() {
  if (!playerState.video) return;
  const video = $("video");
  if (playerState.pauseAt !== null && video.currentTime >= playerState.pauseAt) {
    playerState.pauseAt = null;
    video.pause();
  }
  const time = video.currentTime;
  const idx = activeAt(playerState.cues, time);
  const key = idx.join(",");
  if (key !== playerState.active) {
    playerState.active = key;
    renderLines($("sub-primary"), playerState.cues, idx, true);
    colourOverlay();
    markCurrent(idx);
    if (idx.length && !video.paused && playerState.settings.auto_pause) playerState.pauseAt = cueEnd(idx);
  }
  const second = activeAt(playerState.second, time);
  const secondKey = second.join(",");
  if (secondKey !== playerState.activeSecond) {
    playerState.activeSecond = secondKey;
    renderLines($("sub-secondary"), playerState.second, second, false);
  }
}

const cueEnd = (indices) => Math.max(...indices.map((cueIndex) => playerState.cues[cueIndex].end)) - AUTO_PAUSE_EARLY_S;

function markCurrent(indices) {
  for (const el of $("cues").querySelectorAll(".cue.current")) el.classList.remove("current");
  const first = indices.length ? $("cues").children[indices[0]] : null;
  for (const cueIndex of indices) $("cues").children[cueIndex]?.classList.add("current");
  if (first && !document.body.classList.contains("no-list") && Date.now() > playerState.listHoldUntil) {
    first.scrollIntoView({ block: "center", behavior: "smooth" });
  }
}

function loop() {
  update();
  saveProgress();
  if ($("video").paused) {
    playerState.looping = false;
    return;
  }
  requestAnimationFrame(loop);
}

function onPlay() {
  // Auto-pause also applies to the subtitle already on screen, unless playback starts again at its very end.
  if (playerState.settings.auto_pause && playerState.active) {
    const end = cueEnd(playerState.active.split(",").map(Number));
    if ($("video").currentTime < end - 0.1) playerState.pauseAt = end;
  }
  if (!playerState.looping) {
    playerState.looping = true;
    requestAnimationFrame(loop);
  }
}

function seekTo(time) {
  const video = $("video");
  video.currentTime = Math.max(0, Math.min(time, (video.duration || Infinity) - 0.05));
  playerState.pauseAt = null;
  playerState.active = null;
  update();
}

function seekToCue(cueIndex) {
  if (cueIndex < 0 || cueIndex >= playerState.cues.length) return;
  seekTo(playerState.cues[cueIndex].start);
}

// Plays one subtitle and stops at its end (the popup's ▶ Sentence, ↓).
function playCue(cueIndex) {
  if (cueIndex < 0 || cueIndex >= playerState.cues.length) return;
  seekToCue(cueIndex);
  playerState.pauseAt = playerState.cues[cueIndex].end;
  $("video")
    .play()
    .catch(() => {});
}

// This section handles mining.

function cueIndexOf(node) {
  const el = node && (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement);
  const holder = el && el.closest("[data-i]");
  return holder ? Number(holder.dataset.i) : null;
}

function snapshot(video) {
  const scale = Math.min(1, SCREENSHOT_MAX_WIDTH / video.videoWidth);
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  const webp = canvas.toDataURL("image/webp", 0.85);
  if (webp.startsWith("data:image/webp")) return { data: webp, name: "screenshot.webp" };
  return { data: canvas.toDataURL("image/jpeg", 0.85), name: "screenshot.jpg" };
}

// The picture of a line that isn't on screen, taken by the server (a hidden <video> doesn't load reliably in Safari).
async function frameAt(time) {
  return api(`/player/api/videos/${playerState.video.id}/frame`, { time });
}

// The picture is the frame on screen when the looked-up line is the one shown, since it is instant and exactly what the user saw.
// Otherwise the server gives the middle of the line, and with several lines selected, the clicked line gives the picture.
function getImage(node) {
  const video = $("video");
  if (!playerState.video || !playerState.video.video_codec) return null;
  const cueIndex = cueIndexOf(node);
  const now = video.currentTime;
  if (
    video.videoWidth &&
    (cueIndex === null ||
      (playerState.cues[cueIndex].start - 0.5 <= now && now <= playerState.cues[cueIndex].end + 0.5))
  ) {
    try {
      return snapshot(video);
    } catch {
      // When the frame is not decoded yet, the server gives the picture.
    }
  }
  const time =
    cueIndex === null ? video.currentTime : (playerState.cues[cueIndex].start + playerState.cues[cueIndex].end) / 2;
  return frameAt(time);
}

// This section handles lines selected for a card.

// A sentence split across subtitle lines is selected in the list, one click per line, and the lines in between come with them.
// A word looked up in one of them then gives a card with all the lines and one piece of audio.
const inSelection = (cueIndex) =>
  Boolean(playerState.selection && cueIndex >= playerState.selection.first && cueIndex <= playerState.selection.last);

function toggleSelect(cueIndex) {
  const sel = playerState.selection;
  if (!sel) playerState.selection = { first: cueIndex, last: cueIndex };
  else if (cueIndex < sel.first) sel.first = cueIndex;
  else if (cueIndex > sel.last) sel.last = cueIndex;
  else if (sel.first === sel.last) playerState.selection = null;
  else if (cueIndex === sel.first) sel.first += 1;
  else if (cueIndex === sel.last) sel.last -= 1;
  else sel.last = cueIndex; // A line in the middle ends the selection there.
  renderSelection();
}

function clearSelection() {
  if (!playerState.selection) return;
  playerState.selection = null;
  renderSelection();
}

function renderSelection() {
  const sel = playerState.selection;
  for (const li of $("cues").children) {
    const on = inSelection(Number(li.dataset.i));
    li.classList.toggle("selected", on);
    li.firstChild.checked = on;
  }
  $("cue-selection").hidden = !sel;
  if (sel) {
    const count = sel.last - sel.first + 1;
    const start = playerState.cues[sel.first].start,
      end = rangeEnd(sel);
    $("cue-selection-text").textContent =
      `${count} line${count > 1 ? "s" : ""} for the next card · ` +
      `${formatTime(start)}–${formatTime(end)} (${(end - start).toFixed(1)} s)`;
  }
  playerState.active = null; // Clearing the active line marks the selected lines over the video too.
  update();
}

const rangeEnd = (range) => Math.max(...playerState.cues.slice(range.first, range.last + 1).map((cue) => cue.end));

// The lines a lookup in line `node` takes: the selection when the line is in it, else the line alone.
function rangeOf(node) {
  const cueIndex = cueIndexOf(node);
  if (cueIndex === null || !playerState.cues[cueIndex]) return null;
  return inSelection(cueIndex)
    ? { ...playerState.selection, clicked: cueIndex }
    : { first: cueIndex, last: cueIndex, clicked: cueIndex };
}

// The selected lines, one per line: two sentences on two lines aren't glued together.
function expandSentence(node, sentence) {
  const range = rangeOf(node);
  if (!range || range.first === range.last) return sentence;
  const before =
    playerState.cues
      .slice(range.first, range.clicked)
      .map((cue) => `${cue.text}\n`)
      .join("") + sentence.before;
  const after =
    sentence.after +
    playerState.cues
      .slice(range.clicked + 1, range.last + 1)
      .map((cue) => `\n${cue.text}`)
      .join("");
  return { text: `${before}${sentence.word}${after}`, before, word: sentence.word, after };
}

// The card's sentence translation comes from the second subtitles at the time of the lines, when the settings say so.
// It is null when there is no second track or nothing at that time, so the sentence is translated offline.
function getTranslation(node) {
  const range = rangeOf(node);
  if (!range || !playerState.settings.secondary_translation || !playerState.second.length) return null;
  const start = playerState.cues[range.first].start,
    end = rangeEnd(range);
  // Track timings differ a little, so a second line counts when it overlaps half of its own span or of the lines' span.
  const lines = playerState.second.filter(
    (cue) => Math.min(cue.end, end) - Math.max(cue.start, start) > Math.min(cue.end - cue.start, end - start) / 2,
  );
  return lines.length ? lines.map((line) => line.text).join("\n") : null;
}

function getSource(node) {
  if (!playerState.video) return "";
  const range = rangeOf(node);
  const time = range ? playerState.cues[range.first].start : $("video").currentTime;
  return `${playerState.video.title} (${formatTime(time, true)})`;
}

async function sentenceClip(_text, node) {
  const range = rangeOf(node);
  if (!range) return null;
  const data = await api(`/player/api/videos/${playerState.video.id}/clip`, {
    start: playerState.cues[range.first].start,
    end: rangeEnd(range),
  });
  return { data: data.data, name: data.name };
}

// The card creator's waveform gets the lines' span in the file, with the settings' margins around it.
function sentenceRange(_text, node) {
  const range = rangeOf(node);
  if (!range) return null;
  return {
    start: playerState.cues[range.first].start,
    end: rangeEnd(range),
    before: playerState.settings.audio_before / 1000,
    after: playerState.settings.audio_after / 1000,
  };
}

// …and any span of the audio, as is: WAV for the waveform, the format of the settings for the card.
async function audioSpan(start, end, format = "card") {
  const data = await api(`/player/api/videos/${playerState.video.id}/clip`, { start, end, exact: true, format });
  return { data: data.data, name: data.name };
}

function playSentence(_text, node) {
  const range = rangeOf(node);
  if (!range) return;
  seekToCue(range.first);
  playerState.pauseAt = rangeEnd(range);
  $("video")
    .play()
    .catch(() => {});
}

function pauseForLookup() {
  const video = $("video");
  if (!video.paused) video.pause();
  playerState.pauseAt = null;
}

// This section handles settings.

function syncSettingsForm() {
  const settings = playerState.settings;
  document.documentElement.style.setProperty("--sub-size", `${settings.sub_size}px`);
  $("set-sub-size").value = settings.sub_size;
  $("out-sub-size").textContent = `${settings.sub_size}px`;
  for (const [group, lines, display] of [
    ["set-display", "sub-primary", settings.sub_display],
    ["set-second-display", "sub-secondary", settings.second_display],
  ]) {
    for (const button of $(group).children) {
      button.setAttribute("aria-pressed", String(button.dataset.value === display));
      button.classList.toggle("active", button.dataset.value === display);
    }
    $(lines).classList.toggle("blur", display === "blur");
    $(lines).classList.toggle("hidden", display === "hidden");
  }
  $("set-auto-pause").checked = settings.auto_pause;
  $("set-secondary-translation").checked = settings.secondary_translation;
  $("set-fullwidth-punctuation").checked = settings.fullwidth_punctuation;
  $("punctuation-setting").hidden = !["zh", "yue", "nan", "ja"].includes(STUDY.id);
  $("set-colors").value = settings.colors;
  $("set-audio-before").value = settings.audio_before;
  $("set-audio-after").value = settings.audio_after;
  document.body.classList.toggle("no-list", !settings.list);
  $("list-btn").setAttribute("aria-pressed", String(settings.list));
  $("control-subtitles").classList.toggle("off", settings.sub_display === "hidden");
}

function syncVideoSettings() {
  const video = playerState.video;
  // Only the forms of the language studied (Mandarin: traditional or simplified characters).
  const detected = STUDY.tags.find((tag) => tag.tag === video.language);
  $("set-language").replaceChildren(
    new Option(`Automatic (${detected ? detected.label : video.language || STUDY.name})`, ""),
    ...STUDY.tags.map((tag) => new Option(tag.label, tag.tag)),
  );
  // A tag set elsewhere, such as zh-TW from the converter, is kept under its own name.
  const lang = playerState.prefs.language || "";
  if (lang && !STUDY.tags.some((tag) => tag.tag === lang)) $("set-language").append(new Option(lang, lang));
  $("set-language").value = lang;
  $("language-setting").hidden = STUDY.tags.length <= 1;
  const options = (none) => [
    new Option(none, ""),
    ...(video.tracks || []).map((track) => new Option(`${track.label} · ${track.cues} lines`, track.id)),
  ];
  $("set-primary").replaceChildren(...options("None"));
  $("set-secondary").replaceChildren(...options("None"));
  const from = $("second-from").value;
  $("second-from").replaceChildren(...options("None").slice(1));
  $("second-from").value = (video.tracks || []).some((item) => item.id === from)
    ? from
    : playerState.prefs.primary || ((video.tracks || [])[0] || {}).id || "";
  syncSecondGenerate();
  $("audio-setting").hidden = playerState.audioTracks.length < 2;
  $("set-audio").replaceChildren(
    ...playerState.audioTracks.map((audioTrack) => new Option(audioTrack.label, String(audioTrack.index))),
  );
  $("set-audio").value = String(playerState.prefs.audio_track || 0);
}

// This section handles second subtitles.

// "Generate second subtitles": a track translated, in the background, to the language of the settings.
function syncSecondGenerate(job = null) {
  const target = playerState.translationTarget;
  const running = Boolean(job && job.state === "running");
  const hasTracks = Boolean(playerState.video && playerState.video.tracks && playerState.video.tracks.length);
  $("second-from").disabled = running || !hasTracks;
  $("second-generate-btn").disabled = running || !hasTracks || !target;
  const status = $("second-generate-status");
  status.classList.toggle("text-danger", Boolean(job && job.state === "error"));
  if (running) {
    status.textContent = job.total
      ? `Translating to ${job.target} with ${job.model}… ${job.done}/${job.total} lines`
      : `Preparing ${job.model}…`;
  } else if (job && job.state === "error") {
    status.textContent = `The subtitles couldn't be translated:\n${job.error}`;
  } else if (!target) {
    status.replaceChildren(
      "Choose the language sentences are translated to in ",
      Object.assign(document.createElement("a"), {
        href: "/settings/#translation",
        target: "_blank",
        textContent: "Settings › Translation",
      }),
      " first.",
    );
  } else if (!hasTracks) {
    status.textContent = "Add subtitles to translate first.";
  } else {
    status.replaceChildren(
      `Second subtitles will be generated in ${target.name} with ${playerState.translationModel} (`,
      Object.assign(document.createElement("a"), {
        href: "/settings/#translation",
        target: "_blank",
        textContent: "change",
      }),
      ").",
    );
  }
}

async function generateSecondSubtitles() {
  const trackId = $("second-from").value;
  if (!playerState.video || !trackId) return;
  try {
    const { translation } = await api(`/player/api/videos/${playerState.video.id}/subtitles/${trackId}/translate`, {});
    syncSecondGenerate(translation);
    followTranslation(playerState.token);
  } catch (err) {
    showError(err);
  }
}

// This follows the translation of the video's subtitles, even one started before a page reload.
// Once it is done, the new track becomes the second subtitles.
async function followTranslation(token) {
  clearTimeout(playerState.translationTimer);
  try {
    const data = await api(`/player/api/videos/${playerState.video.id}/translation`);
    if (token !== playerState.token) return;
    const job = data.translation;
    if (job.state === "running") {
      syncSecondGenerate(job);
      playerState.translationTimer = setTimeout(() => followTranslation(token), POLL_MS);
      return;
    }
    if (job.state === "done" && job.track && !playerState.video.tracks.some((track) => track.id === job.track.id)) {
      playerState.video.tracks = data.tracks;
      playerState.prefs = data.prefs;
      syncVideoSettings();
      await loadTracks();
      osd(`Second subtitles: ${job.track.label}`);
    }
    syncSecondGenerate(job.state === "error" ? job : null);
  } catch {
    // The video was closed or deleted.
  }
}

async function loadTranslationTarget() {
  try {
    const { languages, chosen, model } = await api("/api/translate/languages");
    playerState.translationTarget = languages.find((language) => language.id === chosen) || null;
    playerState.translationModel = model;
  } catch {
    playerState.translationTarget = null;
  }
}

async function saveSettings(changes) {
  Object.assign(playerState.settings, changes);
  syncSettingsForm();
  try {
    playerState.settings = await api("/player/api/settings", changes);
  } catch (err) {
    showError(err);
  }
  syncSettingsForm();
}

async function savePrefs(changes) {
  try {
    playerState.prefs = await api(`/player/api/videos/${playerState.video.id}/prefs`, changes);
  } catch (err) {
    showError(err);
  }
}

function osd(text) {
  const box = $("osd");
  box.textContent = text;
  box.classList.add("show");
  clearTimeout(playerState.osdTimer);
  playerState.osdTimer = setTimeout(() => box.classList.remove("show"), 1400);
}

// This section handles timing of each track.

const TRACK_NAMES = { primary: "Subtitles", secondary: "Second subtitles" };
const trackOf = (which) => (which === "primary" ? playerState.primaryId : playerState.secondaryId);

function timingText(timing) {
  const text = `${timing.offset >= 0 ? "+" : "−"}${Math.abs(timing.offset).toFixed(2)} s`;
  return timing.scale === 1 ? text : `${text}, speed ×${timing.scale.toFixed(4)}`;
}

function syncTimings() {
  for (const which of ["primary", "secondary"]) {
    const id = trackOf(which);
    $(`out-timing-${which}`).textContent = id ? timingText(timingOf(id)) : "";
    for (const button of $(`timing-${which}`).querySelectorAll("button")) button.disabled = !id;
  }
  $("timing-secondary").hidden = !playerState.secondaryId;
}

function setTiming(which, timing) {
  const id = trackOf(which);
  playerState.prefs.timings = { ...(playerState.prefs.timings || {}), [id]: timing };
  applyTimings();
  syncTimings();
  if (which === "primary") {
    // The list shows the video's times.
    for (const li of $("cues").children)
      li.querySelector(".cue-time").textContent = formatTime(playerState.cues[Number(li.dataset.i)].start);
    renderSelection();
  }
  update();
}

const timingTimers = {};
function shiftOffset(which, delta) {
  const id = trackOf(which);
  if (!id) return;
  const current = timingOf(id);
  // Rounding to the millisecond keeps an auto-aligned +8.02 s on its hundredths.
  const timing = delta === 0 ? NO_TIMING : { ...current, offset: Math.round((current.offset + delta) * 1000) / 1000 };
  setTiming(which, timing);
  $("timing-status").textContent = "";
  osd(`${TRACK_NAMES[which]} ${timingText(timing)}`);
  clearTimeout(timingTimers[which]);
  timingTimers[which] = setTimeout(() => savePrefs({ timings: { [id]: timing } }), 500);
}

// On the video's own subtitles, which are timed for it (the server picks the one that matches best).
async function autoAlign(which) {
  const id = trackOf(which);
  if (!id) return;
  const status = $("timing-status");
  status.textContent = "Aligning…";
  try {
    const data = await api(`/player/api/videos/${playerState.video.id}/subtitles/${id}/align`, {});
    if (trackOf(which) !== id) return; // Another track was chosen meanwhile.
    playerState.prefs = data.prefs;
    setTiming(which, data.timing);
    status.textContent =
      `${TRACK_NAMES[which]} aligned on ${data.reference}: ${timingText(data.timing)} ` +
      `(${data.matched} of ${data.lines} lines start together).`;
    osd(`${TRACK_NAMES[which]} ${timingText(data.timing)}`);
  } catch (err) {
    status.textContent = err.message;
  }
}

const DISPLAYS = ["shown", "blur", "hidden"];
const DISPLAY_LABELS = { shown: "shown", blur: "blurred (hover to read)", hidden: "hidden" };

function cycleDisplay(key, name) {
  const next = DISPLAYS[(DISPLAYS.indexOf(playerState.settings[key]) + 1) % DISPLAYS.length];
  saveSettings({ [key]: next });
  osd(`${name} ${DISPLAY_LABELS[next]}`);
}

function toggleAutoPause() {
  saveSettings({ auto_pause: !playerState.settings.auto_pause });
  playerState.pauseAt = null;
  osd(playerState.settings.auto_pause ? "Auto-pause on" : "Auto-pause off");
}

function toggleList() {
  saveSettings({ list: !playerState.settings.list });
}

// The settings panel is a Bootstrap offcanvas.
function togglePanel(force) {
  const panel = bootstrap.Offcanvas.getOrCreateInstance($("settings-panel"));
  if (force === undefined) panel.toggle();
  else if (force) panel.show();
  else panel.hide();
}

// The top bar shows when the mouse moves and hides again after a moment of inactivity (windowed and fullscreen).
let barTimer = null;
function showBarForAWhile() {
  clearTimeout(barTimer);
  document.body.classList.add("bar-shown");
  barTimer = setTimeout(() => document.body.classList.remove("bar-shown"), 2500);
}

// The whole page goes fullscreen (not the <video>), so that the subtitles and the popup stay visible.
function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else document.documentElement.requestFullscreen().catch(() => {});
}

function changeSpeed(delta) {
  const video = $("video");
  video.playbackRate = Math.max(0.25, Math.min(3, Math.round((video.playbackRate + delta) * 100) / 100));
  osd(`Speed ${video.playbackRate}×`);
}

// This section handles the controls over the video.

function togglePlay() {
  const video = $("video");
  if (video.paused) video.play().catch(() => {});
  else video.pause();
}

// The line before the one on screen, or the one just said between two lines.
function previousCue() {
  const { index, inside } = cueAtPlayhead();
  seekToCue(inside ? index - 1 : index);
}

const nextCue = () => seekToCue(cueAtPlayhead().index + 1);

function cueAtPlayhead() {
  const time = $("video").currentTime;
  const index = lastStarted(time);
  return { index, inside: index >= 0 && playerState.cues[index].end > time };
}

function toggleMute() {
  const video = $("video");
  video.muted = !video.muted;
  osd(video.muted ? "Sound off" : "Sound on");
}

function setControl(id, icon, label) {
  const button = $(id);
  button.querySelector("i").className = `bi bi-${icon}`;
  button.title = label;
  button.setAttribute("aria-label", label);
}

function fillTrack(track, value, max) {
  track.max = String(max);
  track.value = String(value);
  track.style.setProperty("--filled", `${max ? (value / max) * 100 : 0}%`);
}

function showPosition() {
  const video = $("video");
  const duration = Number.isFinite(video.duration) ? video.duration : 0;
  $("control-time").textContent = formatTime(video.currentTime);
  $("control-duration").textContent = formatTime(duration);
  fillTrack($("control-seek"), video.currentTime, duration);
  $("control-seek").setAttribute("aria-valuetext", formatTime(video.currentTime));
}

function showPlaying() {
  const playing = !$("video").paused;
  $("screen").classList.toggle("playing", playing);
  setControl("control-play", playing ? "pause-fill" : "play-fill", playing ? "Pause (Space)" : "Play (Space)");
}

function showVolume() {
  const video = $("video");
  const silent = video.muted || !video.volume;
  setControl("control-mute", silent ? "volume-mute" : "volume-up", silent ? "Turn the sound on (M)" : "Mute (M)");
  fillTrack($("control-volume"), silent ? 0 : video.volume, 1);
}

function showSpeed() {
  const speed = $("video").playbackRate;
  $("control-speed").textContent = `${speed}×`;
  for (const button of $("controls").querySelectorAll("[data-speed]"))
    button.classList.toggle("active", Number(button.dataset.speed) === speed);
}

function wireControls() {
  const video = $("video");
  $("control-play").addEventListener("click", togglePlay);
  $("control-previous").addEventListener("click", previousCue);
  $("control-next").addEventListener("click", nextCue);
  $("control-mute").addEventListener("click", toggleMute);
  $("control-subtitles").addEventListener("click", () => cycleDisplay("sub_display", "Subtitles"));
  $("control-seek").addEventListener("input", (event) => seekTo(Number(event.target.value)));
  $("control-volume").addEventListener("input", (event) => {
    video.volume = Number(event.target.value);
    video.muted = false;
  });
  // A track clicked gives the keyboard back to the player's shortcuts.
  for (const track of $("controls").querySelectorAll(".mc-track"))
    track.addEventListener("pointerup", () => track.blur());
  for (const button of $("controls").querySelectorAll("[data-speed]"))
    button.addEventListener("click", () => {
      video.playbackRate = Number(button.dataset.speed);
    });
  for (const item of $("controls").querySelectorAll(".mc-picture")) item.hidden = !document.pictureInPictureEnabled;
  $("control-picture").addEventListener("click", () => video.requestPictureInPicture().catch(showError));

  for (const type of ["play", "pause", "emptied"]) video.addEventListener(type, showPlaying);
  for (const type of ["timeupdate", "seeked", "durationchange", "emptied"]) video.addEventListener(type, showPosition);
  video.addEventListener("volumechange", showVolume);
  video.addEventListener("ratechange", showSpeed);
  // On a touch screen, the first tap shows the controls and the next one plays or pauses.
  let controlsShown = true;
  video.addEventListener("pointerdown", () => {
    controlsShown = video.paused || document.body.classList.contains("bar-shown");
    showBarForAWhile();
  });
  video.addEventListener("click", (event) => {
    if (event.pointerType !== "touch" || controlsShown) togglePlay();
  });
  showVolume();
  showSpeed();
}

function wireSettings() {
  $("settings-btn").addEventListener("click", () => togglePanel());
  $("list-btn").addEventListener("click", toggleList);
  $("i1-only").addEventListener("change", (event) => $("cues").classList.toggle("i1-only", event.target.checked));
  if (window.MiningCatMining) MiningCatMining.onAnalysis(showComprehension);
  $("fullscreen-btn").addEventListener("click", toggleFullscreen);
  $("set-sub-size").addEventListener("input", (event) => {
    document.documentElement.style.setProperty("--sub-size", `${event.target.value}px`);
    $("out-sub-size").textContent = `${event.target.value}px`;
  });
  $("set-sub-size").addEventListener("change", (event) => saveSettings({ sub_size: Number(event.target.value) }));
  for (const button of $("set-display").children)
    button.addEventListener("click", () => saveSettings({ sub_display: button.dataset.value }));
  for (const button of $("set-second-display").children)
    button.addEventListener("click", () => saveSettings({ second_display: button.dataset.value }));
  $("set-auto-pause").addEventListener("change", (event) => {
    saveSettings({ auto_pause: event.target.checked });
    playerState.pauseAt = null;
  });
  $("set-colors").addEventListener("change", async (event) => {
    await saveSettings({ colors: event.target.value });
    colourList();
    colourOverlay();
  });
  $("set-language").addEventListener("change", async (event) => {
    await savePrefs({ language: event.target.value });
    if (playerState.settings.fullwidth_punctuation) return loadTracks(); // The punctuation follows the chosen language.
    renderList();
    playerState.active = null;
    update();
  });
  $("set-primary").addEventListener("change", async (event) => {
    await savePrefs({ primary: event.target.value });
    await loadTracks();
  });
  $("set-secondary").addEventListener("change", async (event) => {
    await savePrefs({ secondary: event.target.value });
    await loadTracks();
  });
  $("set-fullwidth-punctuation").addEventListener("change", async (event) => {
    await saveSettings({ fullwidth_punctuation: event.target.checked });
    if (playerState.video) await loadTracks();
  });
  $("set-secondary-translation").addEventListener("change", (event) =>
    saveSettings({ secondary_translation: event.target.checked }),
  );
  $("second-generate-btn").addEventListener("click", generateSecondSubtitles);
  // The translation language may have changed in the settings meanwhile.
  $("settings-panel").addEventListener("show.bs.offcanvas", async () => {
    await loadTranslationTarget();
    if (playerState.video) followTranslation(playerState.token);
  });
  for (const [id, key] of [
    ["set-audio-before", "audio_before"],
    ["set-audio-after", "audio_after"],
  ]) {
    $(id).addEventListener("change", (event) => saveSettings({ [key]: Number(event.target.value) }));
  }
  for (const button of document.querySelectorAll("[data-offset]")) {
    button.addEventListener("click", () => shiftOffset(button.dataset.timing, Number(button.dataset.offset)));
  }
  for (const button of document.querySelectorAll("[data-align]"))
    button.addEventListener("click", () => autoAlign(button.dataset.align));
  $("set-audio").addEventListener("change", async (event) => {
    await savePrefs({ audio_track: Number(event.target.value) });
    prepareAgain(null);
  });
  $("add-subs").addEventListener("click", () => $("subs-input").click());
  $("subs-input").addEventListener("change", (event) => {
    addSubtitles([...event.target.files]);
    event.target.value = "";
  });
  $("remove-subs").addEventListener("click", async () => {
    const id = $("set-primary").value;
    const track = playerState.video.tracks.find((track) => track.id === id);
    if (!track) return;
    const ok = await showDialog("Remove subtitles", `Remove the subtitles “${track.label}” from this video?`, [
      { label: "Cancel", value: false },
      { label: "Remove", value: true, primary: true },
    ]);
    if (!ok) return;
    try {
      const data = await api(`/player/api/videos/${playerState.video.id}/subtitles/${id}/delete`, {});
      playerState.video.tracks = data.tracks;
      playerState.prefs = data.prefs;
      syncVideoSettings();
      await loadTracks();
    } catch (err) {
      showError(err);
    }
  });
}

async function addSubtitles(files) {
  const subs = files.filter((file) => SUBTITLE_EXT.test(file.name));
  if (!subs.length || !playerState.video) return;
  try {
    const data = await uploadSubtitles(playerState.video.id, subs);
    playerState.video.tracks = data.tracks;
    if (data.added.length) {
      playerState.prefs = await api(`/player/api/videos/${playerState.video.id}/prefs`, { primary: data.added[0].id });
    }
    syncVideoSettings();
    await loadTracks();
    if (data.errors.length) showDialog("Subtitles", data.errors.join("\n"));
    else osd(`${data.added.length} subtitle track${data.added.length > 1 ? "s" : ""} added`);
  } catch (err) {
    showError(err);
  }
}

// This section handles keyboard & wiring.

function isEditing(target) {
  return target && target.closest && (target.closest("input, select, textarea, .modal") || target.isContentEditable);
}

function onKey(event) {
  if (
    $("watch").hidden ||
    !playerState.video ||
    event.ctrlKey ||
    event.metaKey ||
    event.altKey ||
    isEditing(event.target)
  )
    return;
  const video = $("video");
  const popupOpen = window.MiningCatMining && MiningCatMining.isOpen();
  if (popupOpen && event.key !== " ") return; // The popup handles its own keys (mining.js).
  const cur = cueAtPlayhead().index;
  const actions = {
    " ": () => {
      if (popupOpen) MiningCatMining.hide();
      togglePlay();
    },
    ArrowLeft: () => (event.shiftKey ? seekTo(video.currentTime - SEEK_STEP_S) : previousCue()),
    ArrowRight: () => (event.shiftKey ? seekTo(video.currentTime + SEEK_STEP_S) : nextCue()),
    ArrowDown: () => playCue(Math.max(0, cur)),
    "[": () => shiftOffset("primary", -0.1),
    "]": () => shiftOffset("primary", 0.1),
    "{": () => shiftOffset("secondary", -0.1), // These keys are Shift + [ and Shift + ].
    "}": () => shiftOffset("secondary", 0.1),
    "-": () => changeSpeed(-0.1),
    "+": () => changeSpeed(0.1),
    "=": () => changeSpeed(0.1),
    s: () => cycleDisplay("sub_display", "Subtitles"),
    S: () => cycleDisplay("second_display", "Second subtitles"), // This key is Shift + S.
    p: toggleAutoPause,
    P: toggleAutoPause,
    m: toggleMute,
    M: toggleMute,
    l: toggleList,
    L: toggleList,
    n: () => nextRecommended(cur),
    N: () => nextRecommended(cur),
    f: toggleFullscreen,
    F: toggleFullscreen,
    Escape: clearSelection,
  };
  const action = actions[event.key];
  if (!action) return;
  event.preventDefault();
  event.stopPropagation(); // The focused <video> would otherwise play and pause a second time on its own keys.
  action();
}

function wireWatch() {
  const video = $("video");
  video.addEventListener("loadedmetadata", onLoadedMetadata);
  video.addEventListener("play", onPlay);
  video.addEventListener("pause", () => saveProgress(true));
  video.addEventListener("seeked", () => {
    playerState.active = null;
    update();
  });
  video.addEventListener("timeupdate", update);
  video.addEventListener("error", () => {
    if (playerState.video && playerState.video.status === "ready" && video.getAttribute("src")) unplayable();
  });
  // A double click would put the <video> alone in fullscreen, without the subtitles.
  video.addEventListener("dblclick", (event) => {
    event.preventDefault();
    toggleFullscreen();
  });
  document.addEventListener("fullscreenchange", () => {
    if (document.fullscreenElement === video) {
      document.exitFullscreen().catch(() => {});
      osd("Press F (or the fullscreen button) for fullscreen with the subtitles");
    }
    document.body.classList.toggle("fullscreen", document.fullscreenElement === document.documentElement);
    showBarForAWhile();
  });
  $("watch").addEventListener("pointermove", showBarForAWhile);
  showBarForAWhile();
  // The clicked subtitle must not move on while it is looked up.
  $("sub-primary").addEventListener("pointerdown", (event) => {
    if (event.button === 0) pauseForLookup();
  });
  $("cues").addEventListener("click", (event) => {
    const time = event.target.closest(".cue-time");
    if (time) seekToCue(Number(time.closest(".cue").dataset.i));
    const select = event.target.closest(".cue-select");
    if (select) toggleSelect(Number(select.closest(".cue").dataset.i));
  });
  for (const type of ["wheel", "touchmove"]) {
    $("cue-panel").addEventListener(
      type,
      () => {
        playerState.listHoldUntil = Date.now() + 4000;
      },
      { passive: true },
    );
  }
  $("cue-selection-clear").addEventListener("click", clearSelection);
  $("back").addEventListener("click", (event) => {
    event.preventDefault();
    history.pushState({}, "", "/player/");
    route();
  });
  document.addEventListener("keydown", onKey, true); // Capturing runs this before the focused <video> gets the key.
  window.addEventListener("dragover", (event) => event.preventDefault());
  window.addEventListener("drop", (event) => {
    event.preventDefault();
    if (!$("watch").hidden && event.dataTransfer.files.length) addSubtitles([...event.dataTransfer.files]);
  });
  window.addEventListener("pagehide", () => saveProgress(true));
}

// This section handles routing.

async function route() {
  const match = location.pathname.match(/^\/player\/([0-9a-f]{16})\/?$/);
  try {
    if (match) await openVideo(match[1]);
    else await showLibrary();
  } catch (err) {
    await showError(err);
    if (match) {
      history.replaceState({}, "", "/player/");
      showLibrary();
    }
  }
}

async function init() {
  playerState.settings = await api("/player/api/settings");
  await loadTranslationTarget();
  syncSettingsForm();
  wireLibrary();
  wireSettings();
  wireControls();
  wireWatch();
  if (window.MiningCatMining) {
    MiningCatMining.attach($("watch-body"), {
      getLanguage: effectiveLanguage,
      getSource,
      getMode: () => "click",
      isVertical: () => false,
      blockSentence: true,
      hasAudio: () => Boolean(playerState.video && playerState.video.audio && playerState.video.audio.length),
      playSentence,
      expandSentence,
      getTranslation,
      onCard: clearSelection,
      sentenceClip,
      sentenceRange,
      audioSpan,
      getImage,
      onLookup: pauseForLookup,
    });
  }
  window.addEventListener("popstate", route);
  route();
}

document.addEventListener("DOMContentLoaded", init);

// This is exposed for debugging and tests.
window.MiningCatPlayer = { state: playerState, activeAt, seekTo, playCue };
