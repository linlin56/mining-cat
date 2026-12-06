// MiningCat web GUI - the converter page (its API: interfaces/web/blueprints/converter*.py).
"use strict";

const $ = (id) => document.getElementById(id);

const MODE_HELP = {
  Standard: "Audio files + book: one MP4 per chapter, with subtitles aligned on the book's text.",
  "Generate subtitles":
    "Audio files only: subtitles are transcribed by Whisper or Qwen3-ASR (less accurate than with the book).",
  "Generate audio": "Book only: audio is generated with a text-to-speech voice, with matching subtitles.",
};

const S = {
  opts: null,
  lang: null, // language options object from /api/options
  source: "Audiobook / Ebook",
  precision: "Base (default)",
  audio: [], // [{path, name}]
  ebook: [], // [{path, name}]
  chapters: [], // [{index, title}]
  selected: new Set(),
  chaptersLoading: false,
  uploads: 0,
  // biome-ignore format: the fields grouped by line, kept as written
  video: {
    mode: "From web", website: "Instagram", url: "",
    file: null, tracks: [], track: null,
    ocr: false, region: null, fps: 4,
    subtitles: [],            // [{index, label}]: the subtitle tracks of the local file
    second: false, secondFrom: "main",
  },
  running: false,
  jobKind: null, // kind of the running job ("audiobook", "video" or "game")
  lastVideoSrt: null,
  replayUntil: 0, // events up to this id are a replay (page reload): no dialogs
};

// ---------------------------------------------------------------- API

class ApiError extends Error {
  constructor(title, message) {
    super(message);
    this.title = title;
  }
}

async function api(path, body) {
  const init =
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
          body: JSON.stringify(body),
        };
  let res;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError("Server unreachable", "MiningCat isn't answering. Is it still running?");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(data.title || "Error", data.error || `Request failed (${res.status})`);
  return data;
}

// Uploads with a progress readout (audiobooks can weigh hundreds of MB).
function upload(kind, fileList, statusEl) {
  const form = new FormData();
  for (const f of fileList) form.append("files", f, f.name);
  S.uploads += 1;
  refreshBusy();
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/upload/${kind}`);
    xhr.setRequestHeader("X-MiningCat", "1");
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && statusEl) statusEl.textContent = `Copying… ${Math.round((e.loaded / e.total) * 100)}%`;
    };
    xhr.onload = () => {
      let data = {};
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* keep {} */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new ApiError(data.title || "Upload failed", data.error || `Upload failed (${xhr.status})`));
    };
    xhr.onerror = () => reject(new ApiError("Upload failed", "The file could not be sent to MiningCat."));
    xhr.send(form);
  }).finally(() => {
    S.uploads -= 1;
    if (statusEl) statusEl.textContent = "";
    refreshBusy();
  });
}

// ---------------------------------------------------------------- dialogs

// Resolves to whether the button of value true was clicked (ui.js).
function showDialog(title, message, buttons) {
  return MiningCatUI.dialog(title, message, buttons).then((value) => value === "true");
}

// Like showDialog, but resolves to the value of the button that was clicked ("" if the dialog was dismissed).
const chooseDialog = (title, message, buttons) => MiningCatUI.dialog(title, message, buttons);

const alertBox = (title, message) => showDialog(title, message);
const askYesNo = (title, message) =>
  showDialog(title, message, [
    { label: "No", value: false },
    { label: "Yes", value: true, primary: true },
  ]);
const showError = (err) => alertBox(err.title || "Error", err.message || String(err));

async function offerOpenFolder(title, message, which) {
  if (await askYesNo(title, `${message}\n\nOpen the output folder?`)) {
    try {
      await api("/api/open-folder", { which });
    } catch (err) {
      showError(err);
    }
  }
}

// A converted book can be read in the reader, with each sentence's audio at hand.
async function offerReader() {
  const choice = await chooseDialog(
    "Done",
    "Processing complete!\n\nRead the book in MiningCat's reader, with its audio? Click a word to hear its sentence, and get the sentence's audio on your cards.",
    [
      { label: "Close", value: "" },
      { label: "Open output folder", value: "folder" },
      { label: "Read with audio", value: "reader", primary: true },
    ],
  );
  try {
    if (choice === "folder") await api("/api/open-folder", { which: "final" });
    if (choice === "reader") {
      const { id } = await api("/api/reader/from-output", { ebook: S.ebook.map((f) => f.path) });
      location.href = `/reader/${id}`;
    }
  } catch (err) {
    showError(err);
  }
}

// A converted video can be watched in the player, with its subtitles to mine from.
async function offerPlayer() {
  const choice = await chooseDialog(
    "Done",
    "Video processing complete!\n\nWatch it in MiningCat's player? Click a word in the subtitles to look it up, and make cards with the screenshot and the line's audio.",
    [
      { label: "Close", value: "" },
      { label: "Open output folder", value: "folder" },
      { label: "Watch in the player", value: "player", primary: true },
    ],
  );
  try {
    if (choice === "folder") await api("/api/open-folder", { which: "final" });
    if (choice === "player") {
      const { id } = await api("/api/player/from-output", { language: $("language").value });
      location.href = `/player/${id}`;
    }
  } catch (err) {
    showError(err);
  }
}

// ---------------------------------------------------------------- helpers

// A file or window label: dimmed until something is chosen.
function setSelected(label, selected) {
  label.classList.toggle("text-body-secondary", !selected);
  label.classList.toggle("fw-medium", selected);
}

function fillSelect(select, values, value) {
  select.replaceChildren(...values.map((v) => new Option(v, v)));
  select.value = values.includes(value) ? value : values[0];
}

// ---------------------------------------------------------------- language / source / mode

function onLanguageChange() {
  S.lang = S.opts.languages.find((l) => l.id === $("language").value);
  const convert = $("convert");
  fillSelect(convert, S.lang.convert, "No conversion");
  convert.disabled = S.lang.convert.length <= 1;
  fillSelect($("voice"), S.lang.voices, S.lang.default_voice);
  renderSecondSubtitles();
  if (!S.lang.precision.includes(S.precision)) S.precision = S.lang.precision[0];
  fillPrecision();
  updateFreqButtons();
  if (S.lang.needs_install) offerInstall();
}

// The language's speech engines aren't installed (Taigi's): offered once per page load, the installation then runs as
// a job (its log is the page's).
async function offerInstall() {
  if (S.installOffered || S.running) return;
  S.installOffered = true;
  const install = await askInstall();
  if (!install) return;
  try {
    await api("/api/install-engines", { engines: S.lang.needs_install });
  } catch (err) {
    showError(err);
  }
}

// What each install brings (see engine_install.py).
const INSTALL_ENGINES = {
  qwen: "transcribed with Qwen3-ASR, which isn't installed yet",
  taigi: "transcribed with Qwen3-ASR, and read and aligned with Meta's MMS, which aren't installed yet",
};

const askInstall = () =>
  showDialog(
    "Install the speech engines?",
    `${S.lang.label} is ${INSTALL_ENGINES[S.lang.needs_install]}. ` +
      "The install is large (several GB with the models, a few minutes) and runs on your computer.\n\n" +
      `Install them now? You can also run \`make install-${S.lang.needs_install}\`.`,
    [
      { label: "Not now", value: false },
      { label: "Install", value: true, primary: true },
    ],
  );

// Qwen3-ASR's models only transcribe: they aren't offered to align a book (the Standard mode)
function fillPrecision() {
  const aligning = $("mode").value === "Standard";
  for (const sel of document.querySelectorAll(".precision-select")) {
    const values = aligning && sel.id === "precision" ? S.lang.align_precision : S.lang.precision;
    // like the server: a model not offered gives the default one
    fillSelect(sel, values, values.includes(S.precision) ? S.precision : S.opts.default_precision);
  }
}

function renderSource() {
  for (const btn of $("source").children) {
    btn.setAttribute("aria-checked", String(btn.dataset.value === S.source));
    btn.classList.toggle("active", btn.dataset.value === S.source);
  }
  $("screen-audiobook").hidden = S.source !== "Audiobook / Ebook";
  $("screen-video").hidden = S.source !== "Video";
  $("screen-game").hidden = S.source !== "Video game / Screen share";
  $("game-actions").hidden = S.source !== "Video game / Screen share";
  const csv = S.source === "CSV to cards";
  $("screen-csv").hidden = $("csv-actions").hidden = !csv;
  // cards are made in the language studied: its variant and script conversions don't apply
  $("convert-field").hidden = csv;
  $("language-field").hidden = csv || S.opts.languages.length <= 1;
}

function renderMode() {
  const mode = $("mode").value;
  $("mode-help").textContent = MODE_HELP[mode] || "";
  // Precision is only used when Whisper runs (not in TTS mode)
  $("precision-field").hidden = mode === "Generate audio";
  if (S.lang) fillPrecision();
  $("audio-panel").hidden = mode === "Generate audio";
  $("voice-panel").hidden = mode !== "Generate audio";
  $("ebook-panel").hidden = mode === "Generate subtitles";
  $("freq-panel").hidden = mode === "Generate subtitles";
}

// ---------------------------------------------------------------- audio files

function renderAudio() {
  const list = $("audio-list");
  list.replaceChildren(
    ...S.audio.map((f) => {
      const item = document.createElement("div");
      item.className = "list-group-item d-flex align-items-center gap-2 py-1";
      const name = document.createElement("span");
      name.className = "text-truncate flex-grow-1";
      name.textContent = f.name;
      name.title = f.name;
      const rm = document.createElement("button");
      rm.type = "button";
      rm.className = "btn btn-sm btn-link link-secondary";
      rm.innerHTML = '<i class="bi bi-x-lg" aria-hidden="true"></i>';
      rm.title = `Remove ${f.name}`;
      rm.setAttribute("aria-label", `Remove ${f.name}`);
      rm.addEventListener("click", () => removeAudio(f));
      item.append(name, rm);
      return item;
    }),
  );
  list.hidden = S.audio.length === 0;
  $("audio-empty").hidden = S.audio.length > 0;
}

async function addAudio(fileList) {
  if (!fileList.length) return;
  try {
    const { files, rejected } = await upload("audio", fileList, $("audio-upload-status"));
    for (const f of files) if (!S.audio.some((a) => a.path === f.path)) S.audio.push(f);
    renderAudio();
    if (rejected.length) alertBox("Unsupported files", `These files were skipped:\n${rejected.join("\n")}`);
  } catch (err) {
    showError(err);
  }
}

async function removeAudio(file) {
  S.audio = S.audio.filter((f) => f !== file);
  renderAudio();
  try {
    await api("/api/discard", { path: file.path });
  } catch {
    /* the list is what matters */
  }
}

// ---------------------------------------------------------------- ebook & chapters

function renderEbook() {
  const label = $("ebook-label");
  label.textContent = !S.ebook.length
    ? "No file selected"
    : S.ebook.length === 1
      ? S.ebook[0].name
      : `${S.ebook.length} TXT files selected`;
  setSelected(label, S.ebook.length > 0);
  label.title = S.ebook.map((f) => f.name).join("\n");

  const list = $("chapter-list");
  if (S.chaptersLoading) {
    const item = document.createElement("div");
    item.className = "list-group-item text-body-secondary";
    item.textContent = "Loading chapters…";
    list.replaceChildren(item);
  } else {
    list.replaceChildren(
      ...S.chapters.map((ch) => {
        const lab = document.createElement("label");
        lab.className = "list-group-item d-flex align-items-center gap-2 py-1";
        const box = document.createElement("input");
        box.type = "checkbox";
        box.className = "form-check-input flex-shrink-0 m-0";
        box.checked = S.selected.has(ch.index);
        box.addEventListener("change", () => {
          box.checked ? S.selected.add(ch.index) : S.selected.delete(ch.index);
          renderChapterCount();
        });
        const num = document.createElement("span");
        num.className = "text-body-secondary font-monospace small flex-shrink-0";
        num.textContent = `Ch.${String(ch.index + 1).padStart(3, "0")}`;
        const title = document.createElement("span");
        title.className = "text-truncate";
        title.textContent = ch.title;
        title.title = ch.title;
        lab.append(box, num, title);
        return lab;
      }),
    );
  }
  list.hidden = !S.chaptersLoading && !S.chapters.length;
  renderChapterCount();
}

function renderChapterCount() {
  const total = S.chapters.length;
  $("chapter-count").textContent = total ? `${S.selected.size}/${total} chapters` : "";
}

async function loadChapters() {
  if (!S.ebook.length) {
    S.chapters = [];
    S.selected = new Set();
    renderEbook();
    return;
  }
  S.chaptersLoading = true;
  renderEbook();
  try {
    const data = await api("/api/chapters", { files: S.ebook.map((f) => f.path) });
    S.ebook = data.files;
    S.chapters = data.chapters;
    S.selected = new Set(data.chapters.map((c) => c.index));
    if (data.error) alertBox("Could not read the book", data.error);
  } catch (err) {
    S.chapters = [];
    S.selected = new Set();
    showError(err);
  } finally {
    S.chaptersLoading = false;
    renderEbook();
  }
}

// Picking a new book replaces the previous selection (one EPUB, or one or several TXT files).
async function selectEbook(fileList) {
  if (!fileList.length) return;
  try {
    const { files, rejected } = await upload("ebook", fileList, $("ebook-upload-status"));
    if (rejected.length) alertBox("Unsupported files", `These files were skipped:\n${rejected.join("\n")}`);
    if (!files.length) return;
    const previous = S.ebook.filter((old) => !files.some((f) => f.path === old.path));
    S.ebook = files;
    for (const old of previous) api("/api/discard", { path: old.path }).catch(() => {});
    await loadChapters();
  } catch (err) {
    showError(err);
  }
}

// ---------------------------------------------------------------- video

function hasVideoSource() {
  return S.video.mode === "Local file" ? S.video.file !== null : S.video.url !== "";
}

function renderVideo() {
  const v = S.video;
  const local = v.mode === "Local file";
  $("video-web").hidden = local;
  $("video-local").hidden = !local;
  $("video-url").placeholder = S.opts.url_hints[v.website] || "";

  const label = $("video-file-label");
  label.textContent = v.file ? v.file.name : "No file selected";
  setSelected(label, Boolean(v.file));

  const multi = v.tracks.length > 1;
  $("audio-track-field").hidden = !(local && multi);

  $("ocr-region-btn").disabled = !(v.ocr && hasVideoSource());
  $("ocr-fps-row").hidden = !v.ocr;
  $("ocr-fps-value").textContent = String(v.fps);
  $("ocr-hint").hidden = !(v.ocr && v.region === null);
  const summary = $("ocr-region-summary");
  summary.hidden = !(v.ocr && v.region !== null);
  if (v.region) {
    const pct = (x) => `${Math.round(x * 100)}%`;
    const [x, y, w, h] = v.region;
    summary.textContent = `Subtitle region: ${pct(w)} × ${pct(h)} of the frame, from ${pct(x)} left / ${pct(y)} top.`;
  }
  // Whisper never runs when OCR is on
  $("video-precision-row").hidden = v.ocr;
  renderSecondSubtitles();
}

// Second subtitles: a track translated to the language of the settings, from one the video came with or from the
// generated ones.
function renderSecondSubtitles() {
  const v = S.video;
  const target = S.opts.translation_target;
  const box = $("second-subs");
  box.disabled = !target || !S.lang.translatable;
  if (box.disabled) v.second = false;
  box.checked = v.second;
  const hint = $("second-subs-hint");
  hint.hidden = !v.second && !box.disabled;
  if (!target)
    hint.replaceChildren(
      "Choose the language sentences are translated to in ",
      Object.assign(document.createElement("a"), {
        href: "/settings/#translation",
        textContent: "Settings › Translation",
      }),
      " to generate second subtitles.",
    );
  else if (!S.lang.translatable) hint.textContent = `${S.lang.label} subtitles can't be translated to ${target.name}.`;
  else
    hint.replaceChildren(
      `Second subtitles will be generated in ${target.name} with ${target.model} (`,
      Object.assign(document.createElement("a"), { href: "/settings/#translation", textContent: "change" }),
      ")",
    );

  const tracks = v.mode === "Local file" ? v.subtitles : [];
  const values = [...tracks.map((t) => String(t.index)), "main"];
  if (!values.includes(v.secondFrom)) v.secondFrom = values[0];
  const sel = $("second-subs-from");
  sel.replaceChildren(
    ...tracks.map((t) => new Option(`Track ${t.index + 1} - ${t.label}`, String(t.index))),
    new Option("Use generated main subtitles", "main"),
  );
  sel.value = v.secondFrom;
  $("second-subs-from-field").hidden = !v.second;
}

function resetOcrRegion() {
  S.video.region = null;
  renderVideo();
}

async function selectVideo(fileList) {
  if (!fileList.length) return;
  try {
    const { files, rejected } = await upload("video", [fileList[0]], $("video-upload-status"));
    if (rejected.length) alertBox("Unsupported file", `This file was skipped:\n${rejected.join("\n")}`);
    if (!files.length) return;
    const old = S.video.file;
    S.video.file = files[0];
    S.video.tracks = [];
    S.video.track = null;
    S.video.subtitles = [];
    if (old && old.path !== files[0].path) api("/api/discard", { path: old.path }).catch(() => {});
    // A region drawn for a previous video's frame shouldn't silently apply to a different one.
    resetOcrRegion();
    const { tracks, subtitles } = await api("/api/video/tracks", { path: files[0].path });
    S.video.tracks = tracks;
    S.video.subtitles = subtitles || [];
    if (tracks.length > 1) {
      const sel = $("audio-track");
      sel.replaceChildren(...tracks.map((t) => new Option(t.label, String(t.index))));
      S.video.track = tracks[0].index;
      sel.value = String(tracks[0].index);
    }
    renderVideo();
  } catch (err) {
    showError(err);
  }
}

// ---------------------------------------------------------------- OCR region picker

// The same picker serves the subtitle region and the video game areas: `open` describes what to load and where to save.
const ocr = { frames: [], index: 0, region: null, drag: null, token: 0, onOk: null };

function drawOcrRect(region) {
  const [x, y, w, h] = region;
  Object.assign($("ocr-rect").style, {
    left: `${x * 100}%`,
    top: `${y * 100}%`,
    width: `${w * 100}%`,
    height: `${h * 100}%`,
  });
}

function showOcrFrame() {
  $("ocr-frame").src = ocr.frames[ocr.index];
  $("ocr-nav-label").textContent = `Frame ${ocr.index + 1}/${ocr.frames.length}`;
}

// `load()` resolves to {frames, region?}. `onOk(region)` is called with the drawn region.
async function openRegionDialog({ title, help, loading, region, load, onOk }) {
  const dlg = $("ocr-dialog");
  const token = ++ocr.token;
  ocr.region = region;
  ocr.onOk = onOk;
  ocr.frames = [];
  ocr.index = 0;
  $("ocr-title").textContent = title;
  $("ocr-help").textContent = help;
  $("ocr-loading").hidden = false;
  $("ocr-loading-text").textContent = loading;
  $("ocr-stage").hidden = true;
  $("ocr-nav").hidden = true;
  MiningCatUI.showModal(dlg);
  try {
    const data = await load();
    if (token !== ocr.token || !dlg.classList.contains("show")) return;
    ocr.frames = data.frames;
    if (data.region) ocr.region = data.region;
    $("ocr-loading").hidden = true;
    $("ocr-stage").hidden = false;
    $("ocr-nav").hidden = ocr.frames.length <= 1;
    showOcrFrame();
    drawOcrRect(ocr.region);
  } catch (err) {
    if (token !== ocr.token) return;
    MiningCatUI.hideModal(dlg);
    showError(err);
  }
}

function openOcrDialog() {
  const local = S.video.mode === "Local file";
  openRegionDialog({
    title: "Select subtitle region",
    help: "Drag a rectangle around the subtitles. Browse frames to find one with dialogue on screen.",
    loading: local ? "Loading preview frames…" : "Downloading the video for preview, please wait…",
    region: S.video.region || S.opts.ocr.default_region,
    load: () => api("/api/ocr/preview", local ? { path: S.video.file.path } : { url: S.video.url }),
    onOk: (region) => {
      S.video.region = region;
      renderVideo();
    },
  });
}

function ocrPoint(e) {
  const r = $("ocr-frame").getBoundingClientRect();
  return {
    x: Math.min(Math.max(e.clientX - r.left, 0), r.width),
    y: Math.min(Math.max(e.clientY - r.top, 0), r.height),
    w: r.width,
    h: r.height,
  };
}

function ocrDragRegion(e) {
  const end = ocrPoint(e);
  const s = ocr.drag;
  const left = Math.min(s.x, end.x),
    right = Math.max(s.x, end.x);
  const top = Math.min(s.y, end.y),
    bottom = Math.max(s.y, end.y);
  return {
    px: [right - left, bottom - top],
    region: [left / s.w, top / s.h, (right - left) / s.w, (bottom - top) / s.h],
  };
}

function setupOcrDialog() {
  const stage = $("ocr-stage");
  stage.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    ocr.drag = ocrPoint(e);
    stage.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  stage.addEventListener("pointermove", (e) => {
    if (!ocr.drag) return;
    drawOcrRect(ocrDragRegion(e).region);
  });
  const endDrag = (e) => {
    if (!ocr.drag) return;
    const { px, region } = ocrDragRegion(e);
    ocr.drag = null;
    // too small to be an intentional selection: keep the previous region
    if (px[0] >= 4 && px[1] >= 4) ocr.region = region;
    drawOcrRect(ocr.region);
  };
  stage.addEventListener("pointerup", endDrag);
  stage.addEventListener("pointercancel", () => {
    ocr.drag = null;
    drawOcrRect(ocr.region);
  });

  $("ocr-prev").addEventListener("click", () => {
    ocr.index = (ocr.index - 1 + ocr.frames.length) % ocr.frames.length;
    showOcrFrame();
  });
  $("ocr-next").addEventListener("click", () => {
    ocr.index = (ocr.index + 1) % ocr.frames.length;
    showOcrFrame();
  });
  $("ocr-bottom").addEventListener("click", () => {
    ocr.region = S.opts.ocr.default_region;
    drawOcrRect(ocr.region);
  });
  $("ocr-full").addEventListener("click", () => {
    ocr.region = [0, 0, 1, 1];
    drawOcrRect(ocr.region);
  });
  $("ocr-ok").addEventListener("click", () => {
    const { onOk, region, frames } = ocr;
    MiningCatUI.hideModal($("ocr-dialog"));
    if (frames.length && onOk) onOk(region);
  });
  // closed (OK, Cancel, Esc): frames still loading are dropped
  $("ocr-dialog").addEventListener("hide.bs.modal", () => {
    ocr.token++;
  });
}

// ---------------------------------------------------------------- video game / screen share

const GAME_AREAS = {
  screenshot: {
    title: "Select the window's full size (screenshot sent to the page)",
    help: "Drag a rectangle around the part of the window you want to see in the page.",
  },
  text: {
    title: "Select the text area (read by OCR)",
    help: "Drag a rectangle around the game's dialog box, where the text appears. Only this part is read by OCR.",
  },
};

// Server-side state of the capture panel: {supported, backend_label, sources, hotkeys, page_url, running, settings}.
// `source` is the capture source picked in the panel (a window backend, the webcams, or a phone mirroring to MiningCat):
// the saved selection only counts while it's the same source.
const G = { info: null, busy: false, windows: [], source: null };

// What the panel's picker selects, by source kind.
const SOURCE_KINDS = {
  window: {
    button: "Select window…",
    icon: "bi-window",
    none: "No window selected",
    title: "Select the game window",
    hint: "Pick the window to capture (it must be open, and not minimized):",
  },
  webcam: {
    button: "Select camera…",
    icon: "bi-camera-video",
    none: "No camera selected",
    title: "Select the camera",
    hint: "Pick the webcam or capture card to capture (it must be plugged in):",
  },
  airplay: {
    button: "Select device…",
    icon: "bi-phone",
    none: "No device selected",
    title: "Select the phone or tablet",
    hint: "On the phone or tablet, on the same Wi-Fi: Control Center › Screen Mirroring › MiningCat. Once it mirrors, Refresh and pick it:",
  },
  android: {
    button: "Select device…",
    icon: "bi-android2",
    none: "No device selected",
    title: "Select the Android phone or tablet",
    hint: "Plug it in with USB (USB debugging on, in the Developer options), or pair it over the Wi-Fi below. Then Refresh and pick it:",
  },
  // picked with the system's folder picker, not in the dialog
  folder: {
    button: "Select folder…",
    icon: "bi-folder2-open",
    none: "No folder selected",
  },
};

// The "Record the sound" checkbox, by source kind: a camera's sound comes from the audio input chosen with it.
function audioLabel(kind, settings, selected) {
  const why = " (the lines' voice on the cards)";
  if (kind === SOURCE_KINDS.airplay || kind === SOURCE_KINDS.android)
    return `Record the sound of the phone or tablet${why}`;
  if (kind !== SOURCE_KINDS.webcam) return `Record the sound of the window${why}`;
  if (selected && settings.audio_input) return `Record the sound of “${settings.audio_input}”${why}`;
  return "Record the sound: no sound input chosen with the camera (Select camera… to pick one)";
}

function sourceKind() {
  const source = G.info && G.info.sources.find((s) => s.id === G.source);
  const id = source && ["webcam", "airplay", "android", "folder"].find((kind) => source[kind]);
  return SOURCE_KINDS[id || "window"];
}

function setLabel(el, text, selected) {
  el.textContent = text;
  setSelected(el, selected);
  el.title = text;
}

function renderGame() {
  const info = G.info;
  if (!info) return;
  const s = info.settings;
  renderProfiles();
  const source = $("game-source");
  if (source.options.length !== info.sources.length) {
    source.replaceChildren(...info.sources.map((x) => new Option(x.label, x.id)));
  }
  if (!info.sources.some((x) => x.id === G.source)) {
    G.source = info.sources.some((x) => x.id === s.source) ? s.source : (info.sources[0] || {}).id || null;
  }
  source.value = G.source || "";
  const kind = sourceKind();
  $("game-window-text").textContent = kind.button;
  $("game-window-icon").className = `bi ${kind.icon}`;
  const selected = s.has_window && s.source === G.source;
  const none = kind.none;
  setLabel($("game-window-label"), selected ? s.window_label || none : none, selected);
  setLabel(
    $("game-screenshot-label"),
    selected && s.screenshot_region ? "Selected" : selected ? "Whole capture" : "Not selected",
    selected && !!s.screenshot_region,
  );
  setLabel($("game-text-label"), selected && s.text_region ? "Selected" : "Not selected", selected && !!s.text_region);
  const idle = info.supported && !G.busy;
  source.disabled = !idle;
  $("game-window-btn").disabled = !idle;
  $("game-screenshot-btn").disabled = !(idle && selected);
  $("game-text-btn").disabled = !(idle && selected);
  // A folder's screenshots are read as they arrive: no key, no continuous capture.
  const shots = kind === SOURCE_KINDS.folder;
  $("game-keys-row").hidden = $("game-continuous-row").hidden = shots;
  $("game-shots-hint").hidden = !shots;
  $("game-continuous").checked = s.continuous;
  $("game-audio-row").hidden = !(info.sources.find((x) => x.id === G.source) || {}).records_audio;
  $("game-audio").checked = s.record_audio;
  $("game-audio-label").textContent = audioLabel(kind, s, selected);
  const hotkey = $("game-hotkey");
  if (hotkey.options.length !== info.hotkeys.length) fillSelect(hotkey, info.hotkeys, s.hotkey);
  hotkey.value = s.hotkey;
  hotkey.disabled = s.continuous;
  const freeze = $("game-freeze-hotkey");
  if (!freeze.options.length) {
    freeze.add(new Option("None", ""));
    for (const key of info.hotkeys) freeze.add(new Option(key, key));
  }
  freeze.value = s.freeze_hotkey;
  for (const option of freeze.options) option.disabled = !s.continuous && option.value === s.hotkey;
  $("game-hotkey-hint").hidden = s.continuous;
  const sourceName = $("game-source-name");
  if (document.activeElement !== sourceName) sourceName.value = s.source_name || "";
  renderReplacements(s, G.busy || (S.running && S.jobKind === "game"));

  const running = S.running && S.jobKind === "game";
  const start = $("game-start");
  start.textContent = running ? "Stop" : "Start";
  start.disabled = running ? false : S.running || G.busy || !(info.supported && selected && s.is_ready);
  $("game-page").disabled = !running;
}

function renderProfiles() {
  const { profiles, settings: s } = G.info;
  const select = $("game-profile");
  select.replaceChildren(new Option("None", ""), ...profiles.map((p) => new Option(p.name, p.id)));
  const known = profiles.some((p) => p.id === s.profile);
  select.value = known ? s.profile : "";
  const locked = G.busy || (S.running && S.jobKind === "game");
  select.disabled = locked || !profiles.length;
  $("game-profile-new").disabled = locked;
  $("game-profile-rename").hidden = $("game-profile-delete").hidden = !known;
  $("game-profile-rename").disabled = G.busy;
  $("game-profile-delete").disabled = locked;
  $("game-profile-hint").textContent = known
    ? "Follows the changes made below."
    : "Keeps what's below (and the language), for each game.";
}

async function profileRequest(path, body) {
  const data = await gameRequest(path, body);
  G.info.profiles = data.profiles;
  renderGame();
  return data;
}

async function selectProfile(id) {
  try {
    await profileRequest("/api/game/profiles/select", { id });
  } catch (err) {
    renderGame();
    showError(err);
    return;
  }
  if (!id) return;
  const s = G.info.settings;
  G.source = null; // the profile's
  renderGame();
  if (s.language) showProfileLanguage(s);
  try {
    await phoneReady();
  } catch (err) {
    showError(err);
  }
}

function showProfileLanguage(s) {
  if (!S.opts.languages.some((l) => l.id === s.language)) {
    MiningCatUI.toast(
      "This profile's language isn't a variant of the one you study: change it on the home page.",
      "warning",
    );
    return;
  }
  if ($("language").value !== s.language) {
    $("language").value = s.language;
    onLanguageChange();
  }
  if (S.lang.convert.includes(s.convert)) $("convert").value = s.convert;
}

// Asks for a profile's name: `submit(name)` makes or renames it, its error is shown in the dialog.
function askProfileName(title, name, submit) {
  const box = $("profile-dialog"),
    input = $("profile-name");
  $("profile-title").textContent = title;
  $("profile-error").textContent = "";
  input.value = name;
  $("profile-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await submit(input.value);
      MiningCatUI.hideModal(box);
    } catch (err) {
      $("profile-error").textContent = err.message;
    }
  };
  box.addEventListener("shown.bs.modal", () => input.select(), { once: true });
  MiningCatUI.showModal(box);
}

const profileName = () => (G.info.profiles.find((p) => p.id === G.info.settings.profile) || {}).name || "";

function newProfile() {
  askProfileName("New profile", G.info.settings.profile ? "" : G.info.settings.source_name || "", async (name) => {
    await profileRequest("/api/game/profiles", { name, language: S.lang.id, convert: $("convert").value });
  });
}

function renameProfile() {
  const id = G.info.settings.profile;
  askProfileName("Rename the profile", profileName(), (name) =>
    profileRequest("/api/game/profiles/rename", { id, name }),
  );
}

async function deleteProfile() {
  const id = G.info.settings.profile;
  const value = await chooseDialog(
    "Delete the profile?",
    `“${profileName()}” is deleted. What it captures stays selected.`,
    [
      { label: "Cancel", value: "" },
      { label: "Delete", value: "delete", primary: true },
    ],
  );
  if (value !== "delete") return;
  try {
    await profileRequest("/api/game/profiles/delete", { id });
  } catch (err) {
    showError(err);
  }
}

// Another window is picked with a profile in use: it would replace its window, and reset its areas. Whether to go on.
async function windowForProfile() {
  G.leaveProfile = false;
  const name = profileName();
  if (!name || !G.info.settings.has_window) return true;
  const value = await chooseDialog(
    `Change “${name}”?`,
    "The window picked replaces the one of this profile, and its areas are selected again. For another game, leave the " +
      "profile first: you can make a new one afterwards.",
    [
      { label: "Cancel", value: "" },
      { label: "Another game", value: "leave" },
      { label: "Change the profile", value: "change", primary: true },
    ],
  );
  G.leaveProfile = value === "leave"; // once a window is picked
  return Boolean(value);
}

async function refreshGame() {
  try {
    G.info = await api("/api/game/state");
    renderGame();
  } catch (err) {
    showError(err);
  }
}

// Runs a request with the selection buttons disabled (portal dialogs and captures can take a while).
async function gameRequest(path, body) {
  G.busy = true;
  renderGame();
  try {
    const data = await api(path, body);
    if (data.settings) G.info.settings = data.settings;
    return data;
  } finally {
    G.busy = false;
    renderGame();
  }
}

async function loadWindowList() {
  const { system_picker, windows, audio_inputs, sound, error } = await api(
    `/api/game/windows?source=${encodeURIComponent(G.source || "")}`,
  );
  G.windows = windows;
  // Android devices: where their sound plays, and the pairing over the Wi-Fi (even when adb couldn't list them).
  $("window-sound-row").hidden = $("window-pair").hidden = !sound;
  if (sound) $("window-sound").value = sound;
  $("window-error").textContent = error || "";
  $("window-error").hidden = !error;
  $("window-list").replaceChildren(...windows.map((w) => new Option(w.label, String(w.id))));
  // Cameras: the audio input of their sound, the capture card's own picked when a camera is.
  $("window-audio-row").hidden = !audio_inputs;
  $("window-audio").replaceChildren(
    new Option("No sound", ""),
    ...(audio_inputs || []).map((i) => new Option(i.label, i.id)),
  );
  return system_picker;
}

function suggestWindowAudio() {
  const window_ = G.windows.find((w) => String(w.id) === $("window-list").value);
  if (window_ && "audio" in window_) $("window-audio").value = window_.audio || "";
}

// The components of the sources mirroring a phone, which the downloaded MiningCat doesn't have.
const SOURCE_COMPONENTS = {
  airplay: {
    title: "Install the AirPlay receiver?",
    text:
      "MiningCat receives the screen and sound of an iPhone or iPad with its AirPlay receiver, which isn't installed " +
      "yet (about 45 MB; you can also install it from Settings › Components).",
  },
  android: {
    title: "Install Android mirroring?",
    text:
      "MiningCat mirrors an Android phone or tablet with Google's adb and scrcpy, which aren't installed yet " +
      "(about 60 MB; you can also install them from Settings › Components).",
  },
};

// A source's component, offered before its device is picked. Whether it's installed.
async function componentReady(id = G.source) {
  const source = G.info.sources.find((s) => s.id === id);
  if (!source || source.installed !== false || !SOURCE_COMPONENTS[source.id]) return true;
  const { title, text } = SOURCE_COMPONENTS[source.id];
  const value = await chooseDialog(title, text, [
    { label: "Not now", value: "" },
    { label: "Install", value: "install", primary: true },
  ]);
  if (value === "install") {
    try {
      await api("/api/install-engines", { engines: source.id });
    } catch (err) {
      showError(err);
    }
  }
  return false;
}

// Whether the phone of the selection mirrors (true for any other source). If not, asks to connect it and waits.
// `start`: for the capture to start, with the dialog's button: its page's tab would be blocked without a click.
async function phoneReady({ start = false } = {}) {
  const s = G.info.settings;
  const source = G.info.sources.find((x) => x.id === s.source);
  if (!source || !source.airplay) return true;
  if (!(await componentReady(source.id))) return false;
  let state = await api("/api/game/phone", {});
  if (state.ready) return true;
  const box = $("phone-dialog"),
    button = $("phone-start");
  $("phone-name").textContent = s.window_label || "the phone or tablet";
  $("phone-receiver").textContent = state.receiver;
  $("phone-status").textContent = "Waiting for it…";
  button.hidden = !start;
  button.disabled = true;
  return new Promise((resolve) => {
    let timer = null,
      open = true,
      ready = false;
    const poll = async () => {
      try {
        state = await api("/api/game/phone", {});
        if (!open) return;
        ready = state.ready;
        button.disabled = !ready;
        $("phone-status").textContent = ready ? `${state.device} is connected.` : "Waiting for it…";
        if (ready && !start) {
          MiningCatUI.hideModal(box);
          return;
        }
      } catch (err) {
        if (!open) return;
        ready = false;
        button.disabled = true;
        $("phone-status").textContent = err.message;
      }
      timer = setTimeout(poll, 1000);
    };
    let started = false;
    button.onclick = () => {
      started = true;
      MiningCatUI.hideModal(box);
      resolve(true); // within the click
    };
    box.addEventListener(
      "hide.bs.modal",
      () => {
        open = false;
        clearTimeout(timer);
        if (!started) resolve(!start && ready);
      },
      { once: true },
    );
    MiningCatUI.showModal(box);
    timer = setTimeout(poll, 1000);
  });
}

async function selectGameWindow() {
  if (!(await componentReady())) return;
  try {
    if (!(await windowForProfile())) return;
    // A folder: the system's folder picker, which this request waits for.
    if (sourceKind() === SOURCE_KINDS.folder)
      return await gameRequest("/api/game/folder", { leave_profile: G.leaveProfile });
    // Wayland: the OS shows its own dialog, which this request waits for.
    if (await loadWindowList())
      return await gameRequest("/api/game/window", { source: G.source, leave_profile: G.leaveProfile });
  } catch (err) {
    return showError(err);
  }
  const kind = sourceKind();
  $("window-title").textContent = kind.title;
  $("window-hint").textContent = kind.hint;
  MiningCatUI.showModal($("window-dialog"));
}

// Pairs an Android device over the Wi-Fi, then lists it.
async function pairAndroid() {
  const status = $("pair-status");
  $("pair-ok").disabled = true;
  status.textContent = "Pairing…";
  try {
    await api("/api/game/android/pair", { address: $("pair-address").value, code: $("pair-code").value });
    status.textContent = "Paired.";
    $("pair-code").value = "";
    await loadWindowList();
  } catch (err) {
    status.textContent = err.message;
  } finally {
    $("pair-ok").disabled = false;
  }
}

async function confirmGameWindow() {
  const value = $("window-list").value;
  if (!value) return;
  MiningCatUI.hideModal($("window-dialog"));
  const body = { source: G.source, id: Number(value), leave_profile: G.leaveProfile };
  if (!$("window-audio-row").hidden) body.audio = $("window-audio").value || null;
  if (!$("window-sound-row").hidden) body.sound = $("window-sound").value;
  try {
    await gameRequest("/api/game/window", body);
  } catch (err) {
    showError(err);
  }
}

async function selectGameArea(area) {
  try {
    if (!(await phoneReady())) return;
  } catch (err) {
    return showError(err);
  }
  openRegionDialog({
    ...GAME_AREAS[area],
    loading: "Capturing…",
    region: [0, 0, 1, 1],
    load: async () => {
      const data = await api("/api/game/frame", { area });
      return { frames: data.frames, region: data.region };
    },
    onOk: async (region) => {
      try {
        await gameRequest("/api/game/area", { area, region });
      } catch (err) {
        showError(err);
      }
    },
  });
}

async function setGameTrigger(change) {
  try {
    await gameRequest("/api/game/trigger", change);
  } catch (err) {
    showError(err);
    renderGame();
  }
}

async function toggleGame() {
  if (S.running && S.jobKind === "game") {
    $("game-start").disabled = true;
    setStatus("Stopping…", 100);
    try {
      await api("/api/game/stop", {});
    } catch (err) {
      showError(err);
    }
    return;
  }
  if (G.starting) return; // a double click
  G.starting = true;
  try {
    await startGame();
  } finally {
    G.starting = false;
  }
}

async function startGame() {
  try {
    if (!(await phoneReady({ start: true }))) return;
  } catch (err) {
    return showError(err);
  }
  // Opened right away: a tab opened after waiting for the server would be blocked as a pop-up.
  const tab = window.open("/game/", "miningcat-game");
  try {
    setRunning(true, "game");
    await api("/api/game/start", { language: S.lang.id, convert: $("convert").value });
  } catch (err) {
    if (tab) tab.close();
    setRunning(false);
    showError(err);
  }
}

// ---- names replaced in the lines: a row per name, replaced by a pronoun of the language or by the user's own text

const CUSTOM_REPLACEMENT = "\u0000custom";

function pronouns() {
  return (G.info.pronouns || {})[S.lang && S.lang.id] || [];
}

function replacementRow({ name = "", replacement } = {}) {
  const options = pronouns();
  const row = document.createElement("div");
  row.className = "input-group replacement-row";
  const nameInput = Object.assign(document.createElement("input"), {
    type: "text",
    className: "form-control replacement-name",
    placeholder: "Name in the game",
    value: name,
    spellcheck: false,
  });
  nameInput.setAttribute("aria-label", "Name to replace");
  const choice = document.createElement("select");
  choice.className = "form-select replacement-choice";
  choice.setAttribute("aria-label", "Replaced by");
  choice.append(...options.map((p) => new Option(p, p)), new Option("Custom…", CUSTOM_REPLACEMENT));
  const custom = Object.assign(document.createElement("input"), {
    type: "text",
    className: "form-control replacement-custom",
    placeholder: "Replaced by",
    spellcheck: false,
  });
  custom.setAttribute("aria-label", "Replaced by (your own text)");
  const isPronoun = replacement === undefined ? options.length > 0 : options.includes(replacement);
  choice.value = isPronoun ? (replacement ?? options[0]) : CUSTOM_REPLACEMENT;
  custom.value = isPronoun ? "" : replacement || "";
  custom.hidden = isPronoun;
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "btn btn-outline-secondary";
  remove.innerHTML = '<i class="bi bi-x-lg" aria-hidden="true"></i>';
  remove.setAttribute("aria-label", "Remove this name");
  remove.title = "Remove";
  choice.addEventListener("change", () => {
    custom.hidden = choice.value !== CUSTOM_REPLACEMENT;
    if (!custom.hidden) custom.focus();
    saveReplacements();
  });
  nameInput.addEventListener("change", saveReplacements);
  custom.addEventListener("change", saveReplacements);
  remove.addEventListener("click", () => {
    row.remove();
    saveReplacements();
  });
  row.append(nameInput, choice, custom, remove);
  return row;
}

// Rebuilt only when the saved names (or the language, and so its pronouns) changed: not under the user's typing, nor when a new row is still empty.
function renderReplacements(s, locked) {
  const key = JSON.stringify([S.lang && S.lang.id, s.replacements]);
  const box = $("game-replacements");
  if (key !== G.replacementsKey) {
    G.replacementsKey = key;
    box.replaceChildren(...(s.replacements || []).map(replacementRow));
  }
  for (const el of box.querySelectorAll("input, select, button")) el.disabled = locked;
  $("game-replacement-add").disabled = locked;
}

function addReplacement() {
  const row = replacementRow();
  $("game-replacements").append(row);
  row.querySelector(".replacement-name").focus();
}

async function saveReplacements() {
  const replacements = [...$("game-replacements").querySelectorAll(".replacement-row")].map((row) => {
    const choice = row.querySelector(".replacement-choice").value;
    return {
      name: row.querySelector(".replacement-name").value,
      replacement: choice === CUSTOM_REPLACEMENT ? row.querySelector(".replacement-custom").value : choice,
    };
  });
  try {
    const data = await api("/api/game/replacements", { replacements });
    G.info.settings = data.settings;
    G.replacementsKey = JSON.stringify([S.lang && S.lang.id, data.settings.replacements]);
  } catch (err) {
    showError(err);
  }
}

async function setGameSourceName(e) {
  try {
    const data = await api("/api/game/source-name", { source_name: e.target.value });
    G.info.settings = data.settings;
  } catch (err) {
    showError(err);
  }
  renderGame();
}

function setupGame() {
  $("game-source").addEventListener("change", (e) => {
    G.source = e.target.value;
    renderGame();
  });
  $("game-profile").addEventListener("change", (e) => selectProfile(e.target.value));
  $("game-profile-new").addEventListener("click", newProfile);
  $("game-profile-rename").addEventListener("click", renameProfile);
  $("game-profile-delete").addEventListener("click", deleteProfile);
  $("game-window-btn").addEventListener("click", selectGameWindow);
  $("game-screenshot-btn").addEventListener("click", () => selectGameArea("screenshot"));
  $("game-text-btn").addEventListener("click", () => selectGameArea("text"));
  $("game-hotkey").addEventListener("change", (e) => setGameTrigger({ hotkey: e.target.value }));
  $("game-freeze-hotkey").addEventListener("change", (e) => setGameTrigger({ freeze_hotkey: e.target.value }));
  $("game-continuous").addEventListener("change", (e) => setGameTrigger({ continuous: e.target.checked }));
  $("game-audio").addEventListener("change", (e) => setGameTrigger({ record_audio: e.target.checked }));
  $("game-source-name").addEventListener("change", setGameSourceName);
  $("game-replacement-add").addEventListener("click", addReplacement);
  $("game-start").addEventListener("click", toggleGame);
  $("game-page").addEventListener("click", () => window.open("/game/", "miningcat-game"));
  $("window-refresh").addEventListener("click", () => loadWindowList().catch(showError));
  $("window-ok").addEventListener("click", confirmGameWindow);
  $("pair-ok").addEventListener("click", pairAndroid);
  $("window-list").addEventListener("dblclick", confirmGameWindow);
  $("window-list").addEventListener("change", suggestWindowAudio);
}

// ---------------------------------------------------------------- frequency lists

function updateFreqButtons() {
  const charOk = S.lang && S.lang.char_list;
  $("char-freq").disabled = !charOk;
  $("video-word-freq").disabled = !S.lastVideoSrt;
  $("video-char-freq").disabled = !(S.lastVideoSrt && charOk);
}

async function runFrequency(kind, source, button) {
  button.disabled = true;
  try {
    const body = { kind, source, language: S.lang.id };
    if (source === "book") {
      body.ebook = S.ebook.map((f) => f.path);
      body.chapters = [...S.selected];
    }
    const data = await api("/api/frequency", body);
    await offerOpenFolder("Done", data.message, "frequency");
  } catch (err) {
    showError(err);
  } finally {
    button.disabled = false;
    updateFreqButtons();
  }
}

// ---------------------------------------------------------------- run

function refreshBusy() {
  $("controls").disabled = S.running;
  const blocked = S.running || S.uploads > 0;
  $("start").disabled = blocked;
  $("video-start").disabled = blocked;
  renderGame();
  renderCsvActions(); // csv_cards.js
}

function setRunning(running, kind = null) {
  S.running = running;
  S.jobKind = running ? kind : null;
  refreshBusy();
}

function common() {
  return { language: S.lang.id, convert: $("convert").value, precision: S.precision };
}

// Whisper (the speech component) isn't in the downloaded MiningCat: offered before a run that needs it. Resolves to
// whether the run goes on.
async function speechReady(why, optional = false) {
  if (S.opts.speech_installed) return true;
  const value = await chooseDialog(
    "Install Whisper?",
    `${why} Whisper (transcription & alignment) isn't installed yet. It runs on this computer: a large install ` +
      "(PyTorch with it, a few minutes; you can also install it from Settings › Components).",
    [
      { label: "Not now", value: "" },
      ...(optional ? [{ label: "Run without it", value: "run" }] : []),
      { label: "Install", value: "install", primary: true },
    ],
  );
  if (value === "install") {
    try {
      await api("/api/install-engines", { engines: "speech" });
    } catch (err) {
      showError(err);
    }
    return false;
  }
  return value === "run";
}

async function startAudiobook() {
  const mode = $("mode").value;
  if (
    mode !== "Generate audio" &&
    !(await speechReady(
      mode === "Standard" ? "The book is aligned on its audio by Whisper." : "The audio is transcribed by Whisper.",
    ))
  )
    return;
  const body = {
    ...common(),
    mode: $("mode").value,
    voice: $("voice").value,
    audio: S.audio.map((f) => f.path),
    ebook: S.ebook.map((f) => f.path),
    chapters: [...S.selected],
  };
  try {
    setRunning(true, "audiobook");
    await api("/api/run/audiobook", body);
  } catch (err) {
    setRunning(false);
    showError(err);
  }
}

async function startVideo() {
  const v = S.video;
  // without subtitles (from the platform or by OCR), the video is transcribed
  if (!v.ocr && !(await speechReady("A video without subtitles is transcribed by Whisper.", true))) return;
  if (v.mode !== "Local file" && v.url) {
    try {
      const { error } = await api("/api/video/validate", { url: v.url, website: v.website });
      if (error) return alertBox("URL mismatch", error);
    } catch (err) {
      return showError(err);
    }
  }
  const body = {
    ...common(),
    input_mode: v.mode,
    website: v.website,
    url: v.url,
    path: v.file ? v.file.path : null,
    audio_track: v.tracks.length > 1 ? v.track : null,
    ocr: v.ocr,
    ocr_region: v.region,
    ocr_fps: v.fps,
    second_subtitles: v.second,
    second_from: v.secondFrom,
  };
  try {
    setRunning(true, "video");
    await api("/api/run/video", body);
  } catch (err) {
    setRunning(false);
    showError(err);
  }
}

async function clearOutput() {
  const ok = await askYesNo("Clear output", "This will delete all files in the output folder.\n\nAre you sure?");
  if (!ok) return;
  try {
    await api("/api/clear-output", {});
    S.lastVideoSrt = null;
    updateFreqButtons();
  } catch (err) {
    showError(err);
  }
}

// ---------------------------------------------------------------- progress & log (Server-Sent Events)

const LOG_MAX_CHARS = 400_000;

function appendLog(text) {
  const log = $("log");
  const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 24;
  log.textContent += text;
  if (log.textContent.length > LOG_MAX_CHARS) log.textContent = log.textContent.slice(-LOG_MAX_CHARS * 0.8);
  if (atBottom) log.scrollTop = log.scrollHeight;
}

function setStatus(text, pct) {
  $("status").textContent = text;
  $("progress-bar").style.width = `${Math.max(0, Math.min(100, pct))}%`;
}

// The languages' options after an install: the engines are there, the Qwen3-ASR models offered.
async function reloadOptions() {
  try {
    S.opts = await api("/api/options");
    S.installOffered = false;
    const id = $("language").value;
    S.lang = S.opts.languages.find((l) => l.id === id);
    onLanguageChange();
    await alertBox(
      "Done",
      "The speech engines are installed. Their models are downloaded the first time they're used.",
    );
  } catch (err) {
    showError(err);
  }
}

function handleEvent(id, ev) {
  const replay = id <= S.replayUntil;
  switch (ev.type) {
    case "start":
      // An install started from Settings › Voice has its log there: only its progress is shown here.
      S.logElsewhere = ev.page === "settings";
      $("log").textContent = S.logElsewhere ? "Installing from Settings › Voice: its log is shown there.\n" : "";
      setRunning(true, ev.kind);
      break;
    case "log":
      if (!S.logElsewhere) appendLog(ev.text);
      break;
    case "status":
      setStatus(ev.text, ev.pct);
      break;
    case "done":
      if (ev.kind === "install") {
        if (!replay) {
          reloadOptions();
          refreshGame();
        }
        break;
      }
      // On a replay, /api/state already gave the current subtitles (the output may have been cleared since).
      if (ev.kind === "video" && !replay) {
        S.lastVideoSrt = ev.has_srt ? true : null;
        updateFreqButtons();
      }
      if (!replay && ev.kind === "audiobook" && S.ebook.length && $("mode").value !== "Generate subtitles") {
        offerReader();
      } else if (!replay && ev.kind === "video") {
        offerPlayer();
      } else if (!replay && ev.kind !== "game") {
        offerOpenFolder("Done", "Processing complete!", "final");
      }
      break;
    case "finish":
      setRunning(false);
      // The capture subprocess may have saved a new Wayland restore token.
      if (ev.kind === "game") refreshGame();
      break;
  }
}

function connectEvents() {
  const conn = $("connection");
  const source = new EventSource("/api/events?last=0");
  source.onopen = () => {
    conn.textContent = "";
  };
  source.onerror = () => {
    conn.textContent = "Connection lost, retrying…";
  };
  source.onmessage = (e) => {
    let ev;
    try {
      ev = JSON.parse(e.data);
    } catch {
      return;
    }
    handleEvent(Number(e.lastEventId) || 0, ev);
  };
}

// ---------------------------------------------------------------- drag & drop

// A drop zone while files are dragged over it.
const DRAG_OVER = ["border-primary", "bg-primary-subtle"];

function setupDropzones() {
  const handlers = { audio: addAudio, ebook: selectEbook, video: selectVideo, csv: selectCsv };
  for (const zone of document.querySelectorAll("[data-dropzone]")) {
    const handler = handlers[zone.dataset.dropzone];
    zone.addEventListener("dragover", (e) => {
      if (S.running || !e.dataTransfer.types.includes("Files")) return;
      e.preventDefault();
      zone.classList.add(...DRAG_OVER);
    });
    zone.addEventListener("dragleave", () => zone.classList.remove(...DRAG_OVER));
    zone.addEventListener("drop", (e) => {
      e.preventDefault();
      zone.classList.remove(...DRAG_OVER);
      if (!S.running) handler([...e.dataTransfer.files]);
    });
  }
  // Dropping a file anywhere else must not navigate away from the app.
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => e.preventDefault());
}

// ---------------------------------------------------------------- wiring

function filePicker(buttonId, inputId, accept, handler) {
  const input = $(inputId);
  input.accept = accept;
  $(buttonId).addEventListener("click", () => input.click());
  input.addEventListener("change", () => {
    const files = [...input.files];
    input.value = "";
    handler(files);
  });
}

function wire() {
  const o = S.opts;
  $("repo-link").href = o.github_url;

  // header: the variants of the language studied (Mandarin: Taiwan or China), hidden when there's only one
  const langSel = $("language");
  langSel.replaceChildren(...o.languages.map((l) => new Option(l.label, l.id)));
  langSel.value = o.default_language;
  langSel.addEventListener("change", onLanguageChange);
  $("language-field").hidden = o.languages.length <= 1;

  const src = $("source");
  src.replaceChildren(
    ...o.sources.map((s) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn-outline-primary";
      b.role = "radio";
      b.dataset.value = s;
      b.textContent = s;
      b.addEventListener("click", () => {
        S.source = s;
        renderSource();
      });
      return b;
    }),
  );

  for (const sel of document.querySelectorAll(".precision-select")) {
    sel.addEventListener("change", () => {
      S.precision = sel.value;
      fillPrecision();
    });
  }
  S.precision = o.default_precision;

  // audiobook screen
  fillSelect($("mode"), o.modes, "Standard");
  $("mode").addEventListener("change", renderMode);
  $("audio-exts").textContent = `(${o.audio_extensions.map((e) => e.toUpperCase()).join(", ")})`;
  filePicker("audio-add", "audio-input", o.audio_extensions.map((e) => `.${e}`).join(","), addAudio);
  filePicker("ebook-select", "ebook-input", ".epub,.txt", selectEbook);
  $("chapters-all").addEventListener("click", () => {
    S.selected = new Set(S.chapters.map((c) => c.index));
    renderEbook();
  });
  $("chapters-none").addEventListener("click", () => {
    S.selected = new Set();
    renderEbook();
  });
  $("word-freq").addEventListener("click", (e) => runFrequency("word", "book", e.currentTarget));
  $("char-freq").addEventListener("click", (e) => runFrequency("char", "book", e.currentTarget));
  $("start").addEventListener("click", startAudiobook);

  // video screen
  fillSelect($("video-input-mode"), o.input_modes, S.video.mode);
  $("video-input-mode").addEventListener("change", (e) => {
    S.video.mode = e.target.value;
    renderVideo();
  });
  fillSelect($("video-website"), o.websites, S.video.website);
  $("video-website").addEventListener("change", (e) => {
    S.video.website = e.target.value;
    renderVideo();
  });
  $("video-url").addEventListener("input", (e) => {
    const url = e.target.value.trim();
    if (url === S.video.url) return;
    S.video.url = url;
    // A region drawn for a previous URL's frame shouldn't silently apply to a different one.
    resetOcrRegion();
  });
  filePicker("video-select", "video-input", o.video_extensions.map((e) => `.${e}`).join(","), selectVideo);
  $("audio-track").addEventListener("change", (e) => {
    S.video.track = Number(e.target.value);
  });
  $("use-ocr").addEventListener("change", (e) => {
    S.video.ocr = e.target.checked;
    renderVideo();
  });
  $("second-subs").addEventListener("change", (e) => {
    S.video.second = e.target.checked;
    renderVideo();
  });
  $("second-subs-from").addEventListener("change", (e) => {
    S.video.secondFrom = e.target.value;
  });
  const fps = $("ocr-fps");
  fps.min = o.ocr.fps_min;
  fps.max = o.ocr.fps_max;
  fps.value = S.video.fps = o.ocr.fps_default;
  fps.addEventListener("input", () => {
    S.video.fps = Number(fps.value);
    renderVideo();
  });
  $("ocr-region-btn").addEventListener("click", openOcrDialog);
  $("video-word-freq").addEventListener("click", (e) => runFrequency("word", "video", e.currentTarget));
  $("video-char-freq").addEventListener("click", (e) => runFrequency("char", "video", e.currentTarget));
  $("video-start").addEventListener("click", startVideo);

  for (const btn of document.querySelectorAll('[data-action="clear-output"]'))
    btn.addEventListener("click", clearOutput);

  setupOcrDialog();
  setupGame();
  setupDropzones();
}

async function init() {
  try {
    S.opts = await api("/api/options");
    if (!S.opts.languages.length) {
      // The language studied has no converter (e.g. Taigi): only the reader and the player work with it.
      $("no-converter").hidden = false;
      for (const id of ["controls", "game-actions"]) $(id).hidden = true;
      for (const id of ["progress-block", "log-panel"]) $(id).hidden = true;
      return;
    }
    wire();
    onLanguageChange();
    renderSource();
    renderMode();
    renderVideo();

    const { job, files } = await api("/api/state");
    S.replayUntil = job.last_event_id || 0;
    S.lastVideoSrt = job.last_video_srt;
    setRunning(job.running, job.kind);
    setStatus(job.status || "", job.pct || 0);
    updateFreqButtons();
    S.audio = files.audio;
    S.ebook = files.ebook;
    renderAudio();
    connectEvents();
    await refreshGame();
    await loadChapters();
  } catch (err) {
    showError(err);
  }
}

document.addEventListener("DOMContentLoaded", init);
