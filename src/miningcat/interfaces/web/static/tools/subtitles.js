// The Subtitles page makes the subtitles of a video, from a link or a file.
"use strict";

(() => {
  const { translate, $, api, el, dialog, showError, chosen } = MiningCatPage;
  const { toolState, accepted, common, chooseDialog, chosenFiles, dropzone, filePicker } = MiningCatTool;
  const { openFolder, rememberFiles, setRunning, setSelected, skippedFiles, speechReady, upload } = MiningCatTool;

  const LOCAL = "Local file";
  const video = {
    mode: "From web",
    url: "",
    file: null,
    tracks: [],
    track: null,
    ocr: false,
    region: null,
    fps: 4,
    subtitles: [], // These are the subtitle tracks of the local file, as {index, label}.
    second: false,
    secondFrom: "main",
  };

  const isLocal = () => video.mode === LOCAL;
  const hasSource = () => (isLocal() ? video.file !== null : video.url !== "");

  function render() {
    $("video-web").hidden = isLocal();
    $("video-local").hidden = !isLocal();
    $("video-file-label").textContent = video.file ? video.file.name : translate("tools_subtitles.no_video_yet");
    $("video-select").textContent = video.file ? translate("common.change") : translate("tools_shared.choose");
    setSelected($("video-file-label"), Boolean(video.file));
    $("audio-track-field").hidden = !(isLocal() && video.tracks.length > 1);

    $("ocr-options").hidden = !video.ocr;
    $("ocr-region-btn").disabled = !hasSource();
    $("ocr-fps-value").textContent = String(video.fps);
    $("ocr-region-summary").textContent = regionText();
    $("precision-field").hidden = video.ocr; // Nothing is transcribed when OCR is on.
    renderSecond();
  }

  function regionText() {
    if (!video.region) return translate("tools_subtitles.bottom_third");
    const pct = (fraction) => `${Math.round(fraction * 100)}%`;
    const [left, top, width, height] = video.region;
    return translate("tools_subtitles.region_summary", {
      width: pct(width),
      height: pct(height),
      left: pct(left),
      top: pct(top),
    });
  }

  // Second subtitles are a track translated to the language of the settings, from a track of the video or from the generated ones.
  function renderSecond() {
    if (!toolState.lang) return;
    const target = toolState.opts.translation_target;
    const box = $("second-subs");
    box.disabled = !target || !toolState.lang.translatable;
    if (box.disabled) video.second = false;
    box.checked = video.second;
    const settings = (text) => el("a", { href: "/settings/#translation", text });
    const hint = $("second-subs-hint");
    if (!target)
      hint.replaceChildren(
        translate("tools_subtitles.first_choose_language"),
        settings(translate("player.settings_translation")),
        translate("player.first"),
      );
    else if (!toolState.lang.translatable)
      hint.textContent = translate("tools_subtitles.cant_translate", {
        language: toolState.lang.label,
        target: target.name,
      });
    else
      hint.replaceChildren(
        translate("tools_subtitles.second_in", { name: target.name, model: target.model }),
        settings(translate("common.change")),
        ").",
      );

    const tracks = isLocal() ? video.subtitles : [];
    const values = [...tracks.map((track) => String(track.index)), "main"];
    if (!values.includes(video.secondFrom)) video.secondFrom = values[0];
    const select = $("second-subs-from");
    select.replaceChildren(
      ...tracks.map(
        (track) =>
          new Option(
            translate("tools_subtitles.track_n", { index: track.index + 1, label: track.label }),
            String(track.index),
          ),
      ),
      new Option(translate("tools_subtitles.subtitles_made_here"), "main"),
    );
    select.value = video.secondFrom;
    $("second-subs-from-field").hidden = !video.second;
  }

  // A region drawn on another video's frame must not silently apply to this one.
  function resetRegion() {
    video.region = null;
    render();
  }

  async function selectVideo(fileList) {
    if (!fileList.length) return;
    try {
      const { files, rejected } = await upload("video", [fileList[0]], $("video-upload-status"));
      skippedFiles(rejected);
      if (!files.length) return;
      const old = video.file;
      rememberFiles("video", files);
      if (old && old.path !== files[0].path) api("/api/discard", { path: old.path }).catch(() => {});
      await loadVideo(files[0]);
    } catch (err) {
      showError(err);
    }
  }

  async function loadVideo(file) {
    Object.assign(video, { file, tracks: [], track: null, subtitles: [] });
    resetRegion();
    const { tracks, subtitles } = await api("/api/video/tracks", { path: file.path });
    video.tracks = tracks;
    video.subtitles = subtitles || [];
    if (tracks.length > 1) {
      $("audio-track").replaceChildren(...tracks.map((track) => new Option(track.label, String(track.index))));
      video.track = tracks[0].index;
      $("audio-track").value = String(video.track);
    }
    render();
  }

  // The video chosen before another tool was opened comes back, with its side of the form.
  async function restoreVideo() {
    const [file] = await chosenFiles("video", []);
    if (!file) return;
    video.mode = LOCAL;
    document.querySelector(`input[name="video-mode"][value="${LOCAL}"]`).checked = true;
    await loadVideo(file);
  }

  function chooseRegion() {
    MiningCatRegion.open({
      title: translate("tools_subtitles.where_are_subtitles"),
      help: translate("tools_subtitles.drag_rectangle_subtitles"),
      loading: isLocal()
        ? translate("tools_subtitles.loading_preview")
        : translate("tools_subtitles.downloading_preview"),
      region: video.region || toolState.opts.ocr.default_region,
      load: () => api("/api/ocr/preview", isLocal() ? { path: video.file.path } : { url: video.url }),
      onOk: (region) => {
        video.region = region;
        render();
      },
    });
  }

  async function start() {
    // A video without subtitles from the platform or from OCR is transcribed.
    if (!video.ocr && !(await speechReady(translate("tools_subtitles.whisper_transcribes"), true))) return;
    if (!isLocal() && video.url) {
      try {
        const { error } = await api("/api/video/validate", { url: video.url });
        if (error) return dialog(translate("tools_subtitles.link_cant_use"), error);
      } catch (err) {
        return showError(err);
      }
    }
    try {
      setRunning(true, "video");
      await api("/api/run/video", {
        ...common(),
        input_mode: video.mode,
        url: video.url,
        path: video.file ? video.file.path : null,
        audio_track: video.tracks.length > 1 ? video.track : null,
        ocr: video.ocr,
        ocr_region: video.region,
        ocr_fps: video.fps,
        second_subtitles: video.second,
        second_from: video.secondFrom,
      });
    } catch (err) {
      setRunning(false);
      showError(err);
    }
  }

  async function watch() {
    try {
      const { id } = await api("/api/player/from-output", { language: toolState.lang.id });
      location.href = `/player/${id}`;
    } catch (err) {
      showError(err);
    }
  }

  // A video done can be watched in the player, with its subtitles to mine from.
  async function done(_, replay) {
    if (replay) return;
    const choice = await chooseDialog(translate("ui.done"), translate("tools_subtitles.subtitles_ready"), [
      { label: translate("common.close"), value: "" },
      { label: translate("common.open_folder"), value: "folder" },
      { label: translate("common.watch_in_player"), value: "player", primary: true },
    ]);
    if (choice === "folder") openFolder("final");
    if (choice === "player") watch();
  }

  function wire(options) {
    for (const input of document.querySelectorAll('input[name="video-mode"]'))
      input.addEventListener("change", () => {
        video.mode = chosen("video-mode");
        resetRegion();
      });
    $("video-url").addEventListener("input", (event) => {
      const url = event.target.value.trim();
      if (url === video.url) return;
      video.url = url;
      resetRegion();
    });
    $("video-sites").textContent = `${options.websites.join(", ")}.`;
    filePicker("video-select", "video-input", accepted(options.video_extensions), selectVideo);
    dropzone("video-drop", selectVideo);
    $("audio-track").addEventListener("change", (event) => {
      video.track = Number(event.target.value);
    });
    $("use-ocr").addEventListener("change", (event) => {
      video.ocr = event.target.checked;
      render();
    });
    $("second-subs").addEventListener("change", (event) => {
      video.second = event.target.checked;
      render();
    });
    $("second-subs-from").addEventListener("change", (event) => {
      video.secondFrom = event.target.value;
    });
    const fps = $("ocr-fps");
    fps.min = options.ocr.fps_min;
    fps.max = options.ocr.fps_max;
    fps.value = video.fps = options.ocr.fps_default;
    fps.addEventListener("input", () => {
      video.fps = Number(fps.value);
      render();
    });
    $("ocr-region-btn").addEventListener("click", chooseRegion);
    $("start").addEventListener("click", start);
    $("watch").addEventListener("click", watch);
    MiningCatRegion.wire();
    render();
  }

  MiningCatTool.open({
    kind: "video",
    speech: true,
    wire,
    language: renderSecond,
    loaded: restoreVideo,
    busy: (busy) => {
      $("start").disabled = busy;
    },
    done,
  });
})();
