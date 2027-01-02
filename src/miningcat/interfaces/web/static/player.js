"use strict";

const $ = (id) => document.getElementById(id);
const videoEl = $("video");

// The language studied (see application/study_language.py): {id, name, tag, tags: [{tag, label}]}.
const STUDY = JSON.parse(document.body.dataset.study || "null");
const SUBTITLE_EXT = /\.(srt|vtt|ass|ssa)$/i;
const SAVE_EVERY_MS = 5000;
const SEEK_STEP_S = 5;
const AUTO_PAUSE_EARLY_S = 0.05; // Pausing just before the end keeps the subtitle on screen.
const MAX_OVERLAP = 8; // At most this many lines are looked at to find the ones still on screen.
const GAP_MARGIN_S = 0.5; // At most this much is played normally on each side of a shortened gap, and a quarter of a short one.
const GAP_WORTH_S = 0.25; // Shortening less than this would save nothing and make the video jerky.
const GAP_TOLD_S = 1; // Shorter ones come too often for a message each time.
const GAP_SLOW_DOWN_S = 0.1; // The browser takes about this long to go back to the normal speed.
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
  playGap: false, // The gap the user moved into is played as it is.
  speedAfterGap: null, // This is the speed the user chose, while a gap is played faster.
  selection: null, // These are the subtitle lines selected in the list for the next card, as {first, last}.
  looping: false,
  lastSaved: 0,
  listHoldUntil: 0, // After the user scrolls the list, it is not scrolled automatically for a moment.
  pollTimer: null,
  libraryTimer: null,
  osdTimer: null,
  token: 0,
  fileVersion: 0,
  remuxes: new Map(), // These are the repackagings the setting asked for, by video id: "running" or "failed".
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
    throw Object.assign(
      new Error(MiningCatI18n.message(data.error) || translate("player.request_failed", { status: res.status })),
      {
        title: data.title || translate("common.error"),
      },
    );
  return data;
}

// Resolves to whether the button of value true was clicked (ui.js).
function showDialog(title, message, buttons) {
  return MiningCatUI.dialog(title, message, buttons).then((value) => value === "true");
}
const showError = (err) => showDialog(err.title || translate("common.error"), err.message || String(err));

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
    translate("player.remove_video"),
    translate("player.remove_video_confirm", { title: video.title }),
    [
      { label: translate("common.cancel"), value: false },
      { label: translate("common.remove"), value: true, primary: true },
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
  if (video.status === "error") return translate("common.error");
  return video.step === "encoding"
    ? translate("player.converting", { percent: Math.round(video.progress || 0) })
    : translate("player.preparing");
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
    if (video.error) overlay.title = MiningCatI18n.message(video.error);
    layers.push(overlay);
  }
  if (video.duration) layers.push(node("span", "mc-cover-length", formatTime(video.duration)));
  const tracks = video.tracks
    ? translate("player.subtitle_tracks", { count: video.tracks, s: video.tracks > 1 ? "s" : "" })
    : translate("player.no_subtitles");
  card.append(
    MiningCatLibrary.art(...layers),
    ...MiningCatLibrary.details({
      title: video.title,
      percent: video.percent,
      verb: translate("player.watched"),
      about: tracks,
    }),
    MiningCatLibrary.button("x-lg", translate("player.remove_from_library", { title: video.title }), "end", () =>
      removeVideo(video),
    ),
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
    MiningCatLibrary.showComprehension(cover, comprehensionCache.get(video.id), translate("player.subtitle_lines"));
  }
}

function downloadCard(job) {
  const card = node("div", "mc-cover");
  const failed = job.status === "error";
  card.append(
    MiningCatLibrary.art(
      thumbnailState(failed ? translate("player.download_failed") : translate("player.downloading"), failed),
    ),
    MiningCatLibrary.name(job.url),
  );
  if (job.error) {
    const dismiss = MiningCatLibrary.button("x-lg", translate("player.dismiss"), "end", async () => {
      await api(`/player/api/downloads/${job.id}/dismiss`, {}).catch(() => {});
      showLibrary();
    });
    card.append(node("div", "small text-danger text-break", MiningCatI18n.message(job.error)), dismiss);
  }
  return card;
}

async function showLibrary(refresh = false) {
  if (!refresh) comprehensionCache.clear();
  clearTimeout(playerState.libraryTimer);
  closeVideo();
  $("watch").hidden = true;
  $("library").hidden = false;
  document.title = `MiningCat ${translate("player.title")}`;
  const data = await api("/player/api/videos");
  playerState.extensions = data.extensions;
  playerState.subtitleExtensions = data.subtitle_extensions;
  $("lib-formats").textContent =
    translate("player.formats", {
      videos: data.extensions.join(", "),
      subtitles: data.subtitle_extensions.join(", "),
    }) +
    " " +
    translate("player.drop_video_hint");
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
          Object.assign(
            new Error(
              MiningCatI18n.message(data.error) || translate("player.upload_failed_status", { status: xhr.status }),
            ),
            {
              title: data.title || translate("player.upload"),
            },
          ),
        );
    });
    xhr.addEventListener("error", () => reject(new Error(translate("player.upload_failed_network"))));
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
  if (!res.ok)
    throw Object.assign(new Error(MiningCatI18n.message(data.error) || translate("player.upload_failed")), {
      title: data.title || translate("player.subtitles"),
    });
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
    showDialog(translate("player.subtitles"), translate("player.drop_subtitles_with_video"));
    return;
  }
  for (const file of vids) {
    try {
      const video = await uploadVideo(file, (ratio) => {
        status.textContent = translate("player.uploading", { name: file.name, percent: Math.round(ratio * 100) });
      });
      const own = subs.filter((subtitle) => stem(subtitle.name).startsWith(stem(file.name)) || vids.length === 1);
      if (own.length) {
        status.textContent = translate("player.adding_subtitles", { name: file.name });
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
      ? translate("player.videos_added", { count: vids.length, s: vids.length > 1 ? "s" : "" })
      : "";
  showLibrary();
}

async function fillUrlLanguages() {
  const select = $("url-language");
  try {
    // The converter's variants of the language studied: only worth a choice when there are several.
    const { languages, default_language: fallback } = await api("/api/options");
    select.replaceChildren(
      ...languages.map((language) => new Option(MiningCatI18n.message(language.label), language.id)),
    );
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
  clearOverlay();
}

// The lines on screen belong to the previous cues once these change, and update() draws the new ones.
function clearOverlay() {
  $("sub-primary").replaceChildren();
  $("sub-secondary").replaceChildren();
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
  const video = videoEl;
  video.pause();
  video.removeAttribute("src");
  video.load();
  playerState.video = null;
  playerState.cues = [];
  playerState.second = [];
  playerState.raw = { cues: [], second: [] };
  playerState.pauseAt = null;
  playerState.playGap = false;
  clearOverlay();
  clearTimeout(playerState.translationTimer);
  if (window.MiningCatMining) {
    MiningCatMining.hide();
    MiningCatMining.clearColours();
  }
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
}

function preparationText(video) {
  if (video.status === "queued") return translate("player.preparing_video");
  const pct = MiningCatI18n.percent((video.progress || 0) / 100);
  const left = video.eta
    ? " · " +
      translate("player.about_left", { time: video.eta >= 90 ? `${Math.round(video.eta / 60)} min` : `${video.eta} s` })
    : "";
  switch (video.step) {
    case "subtitles":
      return translate("player.reading_subtitles_inside");
    case "thumbnail":
      return translate("player.making_thumbnail");
    case "remuxing":
      return translate("player.repackaging", { percent: pct });
    case "encoding":
      return translate("player.converting_for_browser", { percent: pct, left });
    default:
      return translate("player.preparing_video");
  }
}

// A new video is prepared by the server first (thumbnail, subtitles inside it, a copy for the browser if needed).
function waitUntilReady(token) {
  clearTimeout(playerState.pollTimer);
  const video = playerState.video;
  if (video.status === "ready") {
    if (needsRemux(video)) {
      playerState.remuxes.set(video.id, "running");
      prepareAgain("remux");
      return;
    }
    if (video.play_plan) playerState.remuxes.delete(video.id);
    screenMessage("");
    loadSource();
    return;
  }
  if (video.status === "error") {
    if (playerState.remuxes.get(video.id) === "running") {
      // The original played before the setting asked for an MP4, so it is played again.
      remuxFailed(video, new Error(MiningCatI18n.message(video.error) || translate("player.unknown_error")));
      prepareAgain(null);
      return;
    }
    screenMessage(
      translate("player.video_cant_be_prepared", {
        error: MiningCatI18n.message(video.error) || translate("player.unknown_error"),
      }),
      {
        label: translate("common.try_again"),
        run: () => prepareAgain(null),
      },
    );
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
  const token = playerState.token;
  const video = playerState.video;
  try {
    playerState.progress = { time: videoEl.currentTime || playerState.progress.time || 0 };
    videoEl.removeAttribute("src");
    videoEl.load();
    playerState.video = { ...video, status: "queued" }; // The settings could otherwise start the same preparation twice.
    const data = await api(`/player/api/videos/${video.id}/prepare`, level ? { level } : {});
    if (token !== playerState.token) return; // Another page was opened in the meantime.
    playerState.video = data.video;
    playerState.fileVersion = Date.now();
    waitUntilReady(token);
  } catch (err) {
    if (token !== playerState.token) return;
    playerState.video = video;
    if (playerState.remuxes.get(video.id) === "running") {
      remuxFailed(video, err);
      waitUntilReady(token);
    } else showError(err);
  }
}

function loadSource() {
  const video = videoEl;
  if (video.getAttribute("src") === fileUrl()) return;
  video.src = fileUrl();
  video.load();
}

function onLoadedMetadata() {
  const video = videoEl;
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
  return Boolean(types[video.video_codec] && videoEl.canPlayType(types[video.video_codec]));
}

// Firefox accepts MKV, but its picture can stutter, or freeze once the window was hidden, without any error to react to.
// A video with a play_plan already has its MP4 copy.
function needsRemux(video) {
  return (
    playerState.settings.remux_mkv &&
    /\.mkv$/i.test(video.filename) &&
    !video.play_plan &&
    !playerState.remuxes.has(video.id) &&
    canDecode(video)
  );
}

function remuxFailed(video, err) {
  playerState.remuxes.set(video.id, "failed");
  showError(err);
}

// When the browser cannot play the file, the same streams are tried in an MP4 first, which takes a second or two (Safari plays HEVC, but not in MKV).
// If the browser cannot decode it at all, the video is encoded again, which takes minutes.
function unplayable() {
  const video = playerState.video;
  const level = video.level || "auto";
  const next = level === "auto" && canDecode(video) ? "remux" : level !== "encode" ? "encode" : null;
  if (!next) {
    screenMessage(translate("player.cant_play_even_converted"));
    return;
  }
  prepareAgain(next);
}

function saveProgress(now = false) {
  const video = videoEl;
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
    select.title = translate("player.select_line_for_card");
    select.setAttribute("aria-label", translate("player.select_this_line"));
    const time = document.createElement("button");
    time.type = "button";
    time.className = "cue-time";
    time.dataset.mcIgnore = "";
    time.textContent = formatTime(cue.start);
    time.title = translate("player.go_to_subtitle");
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
      keep: true, // The mastered lines stay hidden while the same list is read again.
    });
}

// This section handles comprehension & recommended lines.

const percentText = (percent) =>
  percent === null || percent === undefined
    ? ""
    : translate("player.percent_known", { percent: percent >= 99.95 ? 100 : MiningCatI18n.decimal(percent, 1) });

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
    li.classList.remove("i1", "mastered");
    li.removeAttribute("title");
  }
  for (const unit of analysis ? analysis.units : []) {
    unit.element.classList.toggle("mastered", unit.mastered);
    if (!unit.recommended) continue;
    unit.element.classList.add("i1");
    unit.element.title = translate("mining.recommended_only_new", { range: unit.targetRange.toString() });
    playerState.recommended.push(Number(unit.element.dataset.i));
  }
  playerState.recommended.sort((left, right) => left - right);
  markMastered();
  $("cue-summary").hidden = !analysis || !analysis.total;
  if (analysis && analysis.total) {
    $("comp-summary").textContent = `${percentText(analysis.percent)} · ${playerState.recommended.length} i+1`;
    const i1 = analysis.units.filter((unit) => unit.i1).length;
    $("comp-summary").title =
      translate("player.comp_words", {
        known: analysis.known,
        learning: analysis.learning,
        new: analysis.new,
      }) +
      " " +
      translate("player.lines_one_new_word", { count: i1, s: i1 > 1 ? "s" : "" }) +
      (analysis.frequency
        ? translate("player.of_them_frequent", {
            count: playerState.recommended.length,
            limit: analysis.frequency.limit.toLocaleString(UI_LOCALE),
            title: analysis.frequency.title,
          })
        : ".");
  }
}

// Marks the mastered lines over the video, for the setting hiding them.
// Their second subtitles are marked too, since a translation would give them away.
function markMastered() {
  for (const paragraph of $("sub-primary").children)
    paragraph.classList.toggle("mastered", isMastered(Number(paragraph.dataset.i)));
  for (const paragraph of $("sub-secondary").children)
    paragraph.classList.toggle("mastered", secondMastered(playerState.second[Number(paragraph.dataset.second)]));
}

const isMastered = (cueIndex) => $("cues").children[cueIndex].classList.contains("mastered");

// A second line is mastered when every line it goes with is, and one without any such line stays visible.
function secondMastered(second) {
  const matches = [...playerState.cues.keys()].filter((cueIndex) => sameMoment(second, playerState.cues[cueIndex]));
  return matches.length > 0 && matches.every(isMastered);
}

function nextRecommended(cur) {
  const next = (playerState.recommended || []).find((cueIndex) => cueIndex > cur);
  if (next === undefined) osd(translate("player.no_recommended_line"));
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
  for (let index = lo - 1; index >= 0 && index >= lo - MAX_OVERLAP; index--)
    if (cues[index].end > time) out.unshift(index);
  return out;
}

// Track timings differ a little, so two spans {start, end} go together when they overlap over half of the shorter one.
function sameMoment(left, right) {
  const overlap = Math.min(left.end, right.end) - Math.max(left.start, right.start);
  return overlap > Math.min(left.end - left.start, right.end - right.start) / 2;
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
      } else paragraph.dataset.second = String(cueIndex); // The `i` index is kept for the lines cards are made from.
      return paragraph;
    }),
  );
  markMastered();
}

function update() {
  if (!playerState.video) return;
  const video = videoEl;
  if (playerState.pauseAt !== null && video.currentTime >= playerState.pauseAt) {
    playerState.pauseAt = null;
    video.pause();
  }
  shortenGap();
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

// The gap between two lines at this time, as {start, end}, or null when a line is on screen.
// The end of the video, after the last subtitle, isn't a gap, even when the track has lines the video is too short for.
function gapAt(time) {
  const last = lastStarted(time);
  const next = playerState.cues[last + 1];
  if (!next || next.start >= videoEl.duration) return null;
  // Lines can overlap, so the one ending last isn't always the one started last.
  const start = Math.max(
    0,
    ...playerState.cues.slice(Math.max(0, last + 1 - MAX_OVERLAP), last + 1).map((cue) => cue.end),
  );
  return time < start ? null : { start, end: next.start };
}

// How long the gap at this time can still be shortened, in seconds of the video, and 0 outside such a gap.
function gapLeft() {
  const time = videoEl.currentTime;
  if (!playerState.settings.shorten_gaps || videoEl.paused || playerState.playGap) return 0;
  if (playerState.pauseAt !== null) return 0; // A sentence played again is heard as it is, with the gaps between its lines.
  const gap = gapAt(time);
  if (!gap || gap.end - gap.start < playerState.settings.gap_min) return 0;
  const margin = Math.min(GAP_MARGIN_S, (gap.end - gap.start) / 4);
  return time < gap.start + margin ? 0 : Math.max(0, gap.end - margin - time);
}

// Skips the gaps or plays them faster, as the settings say.
function shortenGap() {
  if (playerState.playGap && !gapAt(videoEl.currentTime)) playerState.playGap = false;
  const left = gapLeft();
  if (playerState.speedAfterGap !== null) {
    if (document.hidden || left <= videoEl.playbackRate * GAP_SLOW_DOWN_S) endFastGap();
    return;
  }
  if (playerState.settings.gap_speed === "skip") {
    if (left < GAP_WORTH_S) return;
    videoEl.currentTime += left;
    if (left >= GAP_TOLD_S) osd(translate("player.gap_skipped", { seconds: Math.round(left) }));
    return;
  }
  const speed = Number(playerState.settings.gap_speed);
  // A hidden page is updated too rarely to slow down in time for the next subtitle.
  if (document.hidden || speed <= videoEl.playbackRate || left - speed * GAP_SLOW_DOWN_S < GAP_WORTH_S) return;
  playerState.speedAfterGap = videoEl.playbackRate;
  videoEl.playbackRate = speed;
  if (left >= GAP_TOLD_S) osd(translate("player.speed_value", { speed }));
}

function endFastGap() {
  if (playerState.speedAfterGap === null) return;
  videoEl.playbackRate = playerState.speedAfterGap;
  playerState.speedAfterGap = null;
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
  if (videoEl.paused) {
    playerState.looping = false;
    return;
  }
  requestAnimationFrame(loop);
}

function onPlay() {
  // Auto-pause also applies to the subtitle already on screen, unless playback starts again at its very end.
  if (playerState.settings.auto_pause && playerState.active) {
    const end = cueEnd(playerState.active.split(",").map(Number));
    if (videoEl.currentTime < end - 0.1) playerState.pauseAt = end;
  }
  if (!playerState.looping) {
    playerState.looping = true;
    requestAnimationFrame(loop);
  }
}

function seekTo(time) {
  const video = videoEl;
  video.currentTime = Math.max(0, Math.min(time, (video.duration || Infinity) - 0.05));
  playerState.pauseAt = null;
  playerState.playGap = true; // It is cleared at once when the new position is on a line.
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
  videoEl.play().catch(() => {});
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
  const video = videoEl;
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
      translate("player.lines_for_next_card", { count, s: count > 1 ? "s" : "" }) +
      " · " +
      `${formatTime(start)}–${formatTime(end)} (${MiningCatI18n.decimal(end - start, 1)} s)`;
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
  const span = { start: playerState.cues[range.first].start, end: rangeEnd(range) };
  const lines = playerState.second.filter((cue) => sameMoment(cue, span));
  return lines.length ? lines.map((line) => line.text).join("\n") : null;
}

function getSource(node) {
  if (!playerState.video) return "";
  const range = rangeOf(node);
  const time = range ? playerState.cues[range.first].start : videoEl.currentTime;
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
  videoEl.play().catch(() => {});
}

function pauseForLookup() {
  const video = videoEl;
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
  $("set-hide-mastered").checked = settings.hide_mastered;
  $("subs").classList.toggle("hide-mastered", settings.hide_mastered);
  $("set-auto-pause").checked = settings.auto_pause;
  $("set-secondary-translation").checked = settings.secondary_translation;
  $("set-fullwidth-punctuation").checked = settings.fullwidth_punctuation;
  $("punctuation-setting").hidden = !(STUDY.chinese || STUDY.id === "ja");
  $("set-colors").value = settings.colors;
  $("set-shorten-gaps").checked = settings.shorten_gaps;
  $("set-gap-speed").value = settings.gap_speed;
  $("set-gap-min").value = settings.gap_min;
  showGapMin();
  $("set-remux-mkv").checked = settings.remux_mkv;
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
    new Option(translate("player.automatic", { name: detected ? detected.label : video.language || STUDY.name }), ""),
    ...STUDY.tags.map((tag) => new Option(tag.label, tag.tag)),
  );
  // A tag set elsewhere, such as zh-TW from the converter, is kept under its own name.
  const lang = playerState.prefs.language || "";
  if (lang && !STUDY.tags.some((tag) => tag.tag === lang)) $("set-language").append(new Option(lang, lang));
  $("set-language").value = lang;
  $("language-setting").hidden = STUDY.tags.length <= 1;
  const options = (none) => [
    new Option(none, ""),
    ...(video.tracks || []).map(
      (track) =>
        new Option(
          translate("player.track_lines", { label: track.label, count: track.cues, s: track.cues > 1 ? "s" : "" }),
          track.id,
        ),
    ),
  ];
  $("set-primary").replaceChildren(...options(translate("common.none")));
  $("set-secondary").replaceChildren(...options(translate("common.none")));
  const from = $("second-from").value;
  $("second-from").replaceChildren(...options(translate("common.none")).slice(1));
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
      ? translate("player.translating_to", {
          target: job.target,
          model: job.model,
          done: job.done,
          total: job.total,
        })
      : translate("player.preparing_model", { model: job.model });
  } else if (job && job.state === "error") {
    status.textContent = translate("player.subtitles_cant_be_translated", { error: MiningCatI18n.message(job.error) });
  } else if (!target) {
    status.replaceChildren(
      translate("player.choose_translation_language") + " ",
      Object.assign(document.createElement("a"), {
        href: "/settings/#translation",
        target: "_blank",
        textContent: translate("player.settings_translation"),
      }),
      translate("player.first"),
    );
  } else if (!hasTracks) {
    status.textContent = translate("player.add_subtitles_to_translate");
  } else {
    status.replaceChildren(
      translate("player.second_subtitles_generated", { name: target.name, model: playerState.translationModel }) + " (",
      Object.assign(document.createElement("a"), {
        href: "/settings/#translation",
        target: "_blank",
        textContent: translate("player.change"),
      }),
      translate("player.close_parenthesis"),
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
      osd(translate("player.second_subtitles_label", { label: job.track.label }));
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

let lastSave = 0; // Only the latest save updates the settings, as an older answer would undo a newer change on screen.

// Resolves to whether the server saved them.
async function saveSettings(changes) {
  const number = ++lastSave;
  Object.assign(playerState.settings, changes);
  syncSettingsForm();
  try {
    const settings = await api("/player/api/settings", changes);
    if (number === lastSave) playerState.settings = settings;
    return true;
  } catch (err) {
    showError(err);
    return false;
  } finally {
    syncSettingsForm();
  }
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

const trackName = (which) => translate(which === "primary" ? "player.subtitles" : "player.second_subtitles");
const trackOf = (which) => (which === "primary" ? playerState.primaryId : playerState.secondaryId);

function timingText(timing) {
  const text = `${timing.offset >= 0 ? "+" : "−"}${MiningCatI18n.decimal(Math.abs(timing.offset), 2)} s`;
  return timing.scale === 1
    ? text
    : `${text}, ${translate("player.speed_x", { scale: MiningCatI18n.decimal(timing.scale, 4) })}`;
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
  osd(`${trackName(which)} ${timingText(timing)}`);
  clearTimeout(timingTimers[which]);
  timingTimers[which] = setTimeout(() => savePrefs({ timings: { [id]: timing } }), 500);
}

// On the video's own subtitles, which are timed for it (the server picks the one that matches best).
async function autoAlign(which) {
  const id = trackOf(which);
  if (!id) return;
  const status = $("timing-status");
  status.textContent = translate("player.aligning");
  try {
    const data = await api(`/player/api/videos/${playerState.video.id}/subtitles/${id}/align`, {});
    if (trackOf(which) !== id) return; // Another track was chosen meanwhile.
    playerState.prefs = data.prefs;
    setTiming(which, data.timing);
    status.textContent =
      translate("player.aligned_on", {
        name: trackName(which),
        reference: data.reference,
        timing: timingText(data.timing),
      }) +
      " " +
      translate("player.lines_start_together", { matched: data.matched, lines: data.lines });
    osd(`${trackName(which)} ${timingText(data.timing)}`);
  } catch (err) {
    status.textContent = err.message;
  }
}

const DISPLAYS = ["shown", "blur", "hidden"];
const DISPLAY_KEYS = { shown: "player.display_shown", blur: "player.display_blur", hidden: "player.display_hidden" };

function cycleDisplay(key, name) {
  const next = DISPLAYS[(DISPLAYS.indexOf(playerState.settings[key]) + 1) % DISPLAYS.length];
  saveSettings({ [key]: next });
  osd(`${name} ${translate(DISPLAY_KEYS[next])}`);
}

function toggleAutoPause() {
  saveSettings({ auto_pause: !playerState.settings.auto_pause });
  playerState.pauseAt = null;
  osd(playerState.settings.auto_pause ? translate("player.auto_pause_on") : translate("player.auto_pause_off"));
}

function showGapMin() {
  $("out-gap-min").textContent = `${MiningCatI18n.decimal(Number($("set-gap-min").value), 1)} s`;
}

function setShortenGaps(changes) {
  playerState.playGap = false; // Turned on in the middle of a gap, it shortens that one too.
  endFastGap();
  saveSettings(changes);
}

function toggleShortenGaps() {
  setShortenGaps({ shorten_gaps: !playerState.settings.shorten_gaps });
  osd(translate(playerState.settings.shorten_gaps ? "player.shorten_gaps_on" : "player.shorten_gaps_off"));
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

// The speed the user chose, whatever the speed of the gap being played.
const chosenSpeed = () => playerState.speedAfterGap ?? videoEl.playbackRate;

function setSpeed(speed) {
  endFastGap();
  videoEl.playbackRate = speed;
}

function changeSpeed(delta) {
  setSpeed(Math.max(0.25, Math.min(3, Math.round((chosenSpeed() + delta) * 100) / 100)));
  osd(translate("player.speed_value", { speed: chosenSpeed() }));
}

// This section handles the controls over the video.

function togglePlay() {
  const video = videoEl;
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
  const time = videoEl.currentTime;
  const index = lastStarted(time);
  return { index, inside: index >= 0 && playerState.cues[index].end > time };
}

function toggleMute() {
  const video = videoEl;
  video.muted = !video.muted;
  osd(video.muted ? translate("player.sound_off") : translate("player.sound_on"));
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
  const video = videoEl;
  const duration = Number.isFinite(video.duration) ? video.duration : 0;
  $("control-time").textContent = formatTime(video.currentTime);
  $("control-duration").textContent = formatTime(duration);
  fillTrack($("control-seek"), video.currentTime, duration);
  $("control-seek").setAttribute("aria-valuetext", formatTime(video.currentTime));
}

function showPlaying() {
  const playing = !videoEl.paused;
  $("screen").classList.toggle("playing", playing);
  setControl(
    "control-play",
    playing ? "pause-fill" : "play-fill",
    playing ? translate("player.pause_space") : translate("player.play_space"),
  );
}

function showVolume() {
  const video = videoEl;
  const silent = video.muted || !video.volume;
  setControl(
    "control-mute",
    silent ? "volume-mute" : "volume-up",
    silent ? translate("player.turn_sound_on") : translate("player.mute_shortcut"),
  );
  fillTrack($("control-volume"), silent ? 0 : video.volume, 1);
}

function showSpeed() {
  const speed = chosenSpeed();
  $("control-speed").textContent = `${speed}×`;
  for (const button of $("controls").querySelectorAll("[data-speed]"))
    button.classList.toggle("active", Number(button.dataset.speed) === speed);
}

function wireControls() {
  const video = videoEl;
  $("control-play").addEventListener("click", togglePlay);
  $("control-previous").addEventListener("click", previousCue);
  $("control-next").addEventListener("click", nextCue);
  $("control-mute").addEventListener("click", toggleMute);
  $("control-subtitles").addEventListener("click", () => cycleDisplay("sub_display", translate("player.subtitles")));
  $("control-seek").addEventListener("input", (event) => seekTo(Number(event.target.value)));
  $("control-volume").addEventListener("input", (event) => {
    video.volume = Number(event.target.value);
    video.muted = false;
  });
  // A track clicked gives the keyboard back to the player's shortcuts.
  for (const track of $("controls").querySelectorAll(".mc-track"))
    track.addEventListener("pointerup", () => track.blur());
  for (const button of $("controls").querySelectorAll("[data-speed]"))
    button.addEventListener("click", () => setSpeed(Number(button.dataset.speed)));
  for (const item of $("controls").querySelectorAll(".mc-picture")) item.hidden = !document.pictureInPictureEnabled;
  $("control-picture").addEventListener("click", () => video.requestPictureInPicture().catch(showError));

  for (const type of ["play", "pause", "emptied"]) video.addEventListener(type, showPlaying);
  for (const type of ["timeupdate", "seeked", "durationchange", "emptied"]) video.addEventListener(type, showPosition);
  video.addEventListener("volumechange", showVolume);
  video.addEventListener("ratechange", showSpeed);
  // A new file starts at the normal speed.
  video.addEventListener("emptied", () => {
    playerState.speedAfterGap = null;
  });
  document.addEventListener("visibilitychange", update);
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
  $("set-hide-mastered").addEventListener("change", (event) => saveSettings({ hide_mastered: event.target.checked }));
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
  $("set-shorten-gaps").addEventListener("change", (event) => setShortenGaps({ shorten_gaps: event.target.checked }));
  $("set-gap-min").addEventListener("input", showGapMin);
  $("set-gap-min").addEventListener("change", (event) => setShortenGaps({ gap_min: Number(event.target.value) }));
  $("set-gap-speed").addEventListener("change", (event) => setShortenGaps({ gap_speed: event.target.value }));
  $("set-remux-mkv").addEventListener("change", async (event) => {
    const saved = await saveSettings({ remux_mkv: event.target.checked });
    if (!saved || !playerState.video) return;
    if (playerState.remuxes.get(playerState.video.id) === "failed") playerState.remuxes.delete(playerState.video.id);
    waitUntilReady(playerState.token);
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
    const ok = await showDialog(
      translate("player.remove_subtitles_title"),
      translate("player.remove_subtitles_confirm", { label: track.label }),
      [
        { label: translate("common.cancel"), value: false },
        { label: translate("common.remove"), value: true, primary: true },
      ],
    );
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
    if (data.errors.length) showDialog(translate("player.subtitles"), data.errors.join("\n"));
    else osd(translate("player.tracks_added", { count: data.added.length, s: data.added.length > 1 ? "s" : "" }));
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
  const video = videoEl;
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
    s: () => cycleDisplay("sub_display", translate("player.subtitles")),
    S: () => cycleDisplay("second_display", translate("player.second_subtitles")), // This key is Shift + S.
    p: toggleAutoPause,
    P: toggleAutoPause,
    g: toggleShortenGaps,
    G: toggleShortenGaps,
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
  const video = videoEl;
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
      osd(translate("player.fullscreen_with_subtitles"));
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
