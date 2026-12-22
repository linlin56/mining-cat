// The Games page sets what is captured of a game and how, then starts it. The lines are read in the game's own window (static/game.js).
"use strict";

(() => {
  const { translate, $, api, showError } = MiningCatPage;
  const { toolState, chooseDialog, fillSelect, onLanguageChange, setRunning, setSelected } = MiningCatTool;

  const GAME_AREAS = {
    screenshot: {
      title: translate("tools_games.select_window_full_size"),
      help: translate("tools_games.drag_rectangle_window"),
    },
    text: {
      title: translate("tools_games.select_text_area"),
      help: translate("tools_games.drag_rectangle_dialog"),
    },
  };

  // This holds the server-side state of the capture panel: {supported, backend_label, sources, hotkeys, page_url, running, settings}.
  // The `source` field is the capture source picked in the panel (a window backend, the webcams or a mirrored phone).
  // The saved selection only counts while the source stays the same.
  const capture = { info: null, busy: false, windows: [], source: null };

  // This is what the panel's picker selects, by source kind.
  const SOURCE_KINDS = {
    window: {
      button: translate("tools_games.choose_window"),
      icon: "bi-window",
      none: translate("tools_games.no_window_selected"),
      title: translate("tools_games.select_game_window"),
      hint: translate("tools_games.pick_window_hint"),
    },
    webcam: {
      button: translate("tools_games.choose_camera"),
      icon: "bi-camera-video",
      none: translate("tools_games.no_camera_selected"),
      title: translate("tools_games.select_camera"),
      hint: translate("tools_games.pick_camera_hint"),
    },
    airplay: {
      button: translate("tools_games.choose_device"),
      icon: "bi-phone",
      none: translate("tools_games.no_device_selected"),
      title: translate("tools_games.select_phone_tablet"),
      hint: translate("tools_games.airplay_hint"),
    },
    android: {
      button: translate("tools_games.choose_device"),
      icon: "bi-android2",
      none: translate("tools_games.no_device_selected"),
      title: translate("tools_games.select_android"),
      hint: translate("tools_games.plug_usb_hint"),
    },
    // The folder is picked with the system's folder picker, not in the dialog.
    folder: {
      button: translate("tools_games.choose_folder"),
      icon: "bi-folder2-open",
      none: translate("tools_games.no_folder_selected"),
    },
  };

  // This is what the "Record the sound" switch records, by source kind. A camera's sound comes from the audio input chosen with it.
  function audioLabel(kind, settings, selected) {
    const why = translate("tools_games.audio_why");
    if (kind === SOURCE_KINDS.airplay || kind === SOURCE_KINDS.android)
      return translate("tools_games.sound_phone", { why });
    if (kind !== SOURCE_KINDS.webcam) return translate("tools_games.sound_window", { why });
    if (selected && settings.audio_input)
      return translate("tools_games.sound_input", { input: settings.audio_input, why });
    return translate("tools_games.no_sound_input");
  }

  function sourceKind() {
    const source = capture.info && capture.info.sources.find((candidate) => candidate.id === capture.source);
    const id = source && ["webcam", "airplay", "android", "folder"].find((kind) => source[kind]);
    return SOURCE_KINDS[id || "window"];
  }

  function setLabel(el, text, selected) {
    el.textContent = text;
    setSelected(el, selected);
    el.title = text;
  }

  function renderGame() {
    const info = capture.info;
    if (!info) return;
    const settings = info.settings;
    renderProfiles();
    const source = $("game-source");
    if (source.options.length !== info.sources.length) {
      source.replaceChildren(
        ...info.sources.map((sourceInfo) => new Option(MiningCatI18n.message(sourceInfo.label), sourceInfo.id)),
      );
    }
    if (!info.sources.some((candidate) => candidate.id === capture.source)) {
      capture.source = info.sources.some((candidate) => candidate.id === settings.source)
        ? settings.source
        : (info.sources[0] || {}).id || null;
    }
    source.value = capture.source || "";
    const kind = sourceKind();
    $("game-window-text").textContent = kind.button;
    $("game-window-icon").className = `bi ${kind.icon} me-2 text-body-secondary`;
    const selected = settings.has_window && settings.source === capture.source;
    const none = kind.none;
    setLabel($("game-window-label"), selected ? settings.window_label || none : none, selected);
    setLabel(
      $("game-screenshot-label"),
      selected && settings.screenshot_region
        ? translate("common.selected")
        : selected
          ? translate("tools_games.whole_capture")
          : translate("common.not_selected"),
      selected && !!settings.screenshot_region,
    );
    setLabel(
      $("game-text-label"),
      selected && settings.text_region ? translate("common.selected") : translate("common.not_selected"),
      selected && !!settings.text_region,
    );
    const idle = info.supported && !capture.busy;
    source.disabled = !idle;
    $("game-window-btn").disabled = !idle;
    $("game-screenshot-btn").disabled = !(idle && selected);
    $("game-text-btn").disabled = !(idle && selected);
    // A folder's screenshots are read as they arrive, so there is no key and no continuous capture.
    const shots = kind === SOURCE_KINDS.folder;
    $("game-keys-row").hidden = $("game-continuous-row").hidden = shots;
    $("game-shots-hint").hidden = !shots;
    $("game-continuous").checked = settings.continuous;
    $("game-audio-row").hidden = !(info.sources.find((source) => source.id === capture.source) || {}).records_audio;
    $("game-audio").checked = settings.record_audio;
    $("game-audio-hint").textContent = audioLabel(kind, settings, selected);
    const hotkey = $("game-hotkey");
    if (hotkey.options.length !== info.hotkeys.length) fillSelect(hotkey, info.hotkeys, settings.hotkey);
    hotkey.value = settings.hotkey;
    hotkey.disabled = settings.continuous;
    const freeze = $("game-freeze-hotkey");
    if (!freeze.options.length) {
      freeze.add(new Option(translate("common.none"), ""));
      for (const key of info.hotkeys) freeze.add(new Option(key, key));
    }
    freeze.value = settings.freeze_hotkey;
    for (const option of freeze.options) option.disabled = !settings.continuous && option.value === settings.hotkey;
    $("game-hotkey-hint").hidden = settings.continuous;
    const sourceName = $("game-source-name");
    if (document.activeElement !== sourceName) sourceName.value = settings.source_name || "";
    renderReplacements(settings, capture.busy || MiningCatJob.isRunning());

    const running = MiningCatJob.isRunning();
    const start = $("game-start");
    start.querySelector("i").className = `bi bi-${running ? "stop-fill" : "play-fill"}`;
    start.querySelector("span").textContent = running ? translate("common.stop") : translate("common.start");
    start.disabled = running
      ? false
      : toolState.running || capture.busy || !(info.supported && selected && settings.is_ready);
    $("game-page").disabled = !running;
  }

  function renderProfiles() {
    const { profiles, settings } = capture.info;
    const select = $("game-profile");
    select.replaceChildren(
      new Option(translate("common.none"), ""),
      ...profiles.map((profile) => new Option(profile.name, profile.id)),
    );
    const known = profiles.some((profile) => profile.id === settings.profile);
    select.value = known ? settings.profile : "";
    const locked = capture.busy || MiningCatJob.isRunning();
    select.disabled = locked || !profiles.length;
    $("game-profile-new").disabled = locked;
    $("game-profile-rename").hidden = $("game-profile-delete").hidden = !known;
    $("game-profile-rename").disabled = capture.busy;
    $("game-profile-delete").disabled = locked;
    $("game-profile-hint").textContent = known
      ? translate("tools_games.changes_kept")
      : translate("tools_games.profile_keeps");
  }

  async function profileRequest(path, body) {
    const data = await gameRequest(path, body);
    capture.info.profiles = data.profiles;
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
    const settings = capture.info.settings;
    capture.source = null; // The profile's own source is used.
    renderGame();
    if (settings.language) showProfileLanguage(settings);
    try {
      await phoneReady();
    } catch (err) {
      showError(err);
    }
  }

  function showProfileLanguage(settings) {
    if (!toolState.opts.languages.some((language) => language.id === settings.language)) {
      MiningCatUI.toast(translate("tools_games.profile_language_mismatch"), "warning");
      return;
    }
    if ($("language").value !== settings.language) {
      $("language").value = settings.language;
      onLanguageChange();
    }
    if (toolState.lang.convert.includes(settings.convert)) $("convert").value = settings.convert;
  }

  // This asks for a profile's name. `submit(name)` makes or renames it, and its error is shown in the dialog.
  function askProfileName(title, name, submit) {
    const box = $("profile-dialog"),
      input = $("profile-name");
    $("profile-title").textContent = title;
    $("profile-error").textContent = "";
    input.value = name;
    $("profile-form").onsubmit = async (event) => {
      event.preventDefault();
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

  const profileName = () =>
    (capture.info.profiles.find((profile) => profile.id === capture.info.settings.profile) || {}).name || "";

  function newProfile() {
    askProfileName(
      translate("tools_games.new_profile"),
      capture.info.settings.profile ? "" : capture.info.settings.source_name || "",
      async (name) => {
        await profileRequest("/api/game/profiles", { name, language: toolState.lang.id, convert: $("convert").value });
      },
    );
  }

  function renameProfile() {
    const id = capture.info.settings.profile;
    askProfileName(translate("tools_games.rename_profile"), profileName(), (name) =>
      profileRequest("/api/game/profiles/rename", { id, name }),
    );
  }

  async function deleteProfile() {
    const id = capture.info.settings.profile;
    const value = await chooseDialog(
      translate("tools_games.delete_profile"),
      translate("tools_games.delete_profile_confirm", { name: profileName() }),
      [
        { label: translate("common.cancel"), value: "" },
        { label: translate("common.delete"), value: "delete", primary: true },
      ],
    );
    if (value !== "delete") return;
    try {
      await profileRequest("/api/game/profiles/delete", { id });
    } catch (err) {
      showError(err);
    }
  }

  // Picking another window with a profile in use replaces its window and resets its areas, so this asks whether to go on.
  async function windowForProfile() {
    capture.leaveProfile = false;
    const name = profileName();
    if (!name || !capture.info.settings.has_window) return true;
    const value = await chooseDialog(
      translate("tools_games.change_profile", { name }),
      translate("tools_games.window_replaces_profile"),
      [
        { label: translate("common.cancel"), value: "" },
        { label: translate("tools_games.another_game"), value: "leave" },
        { label: translate("tools_games.change_the_profile"), value: "change", primary: true },
      ],
    );
    capture.leaveProfile = value === "leave"; // The profile is left once a window is picked.
    return Boolean(value);
  }

  async function refreshGame() {
    try {
      capture.info = await api("/api/game/state");
      renderGame();
    } catch (err) {
      showError(err);
    }
  }

  // This runs a request with the selection buttons disabled, since portal dialogs and captures can take a while.
  async function gameRequest(path, body) {
    capture.busy = true;
    renderGame();
    try {
      const data = await api(path, body);
      if (data.settings) capture.info.settings = data.settings;
      return data;
    } finally {
      capture.busy = false;
      renderGame();
    }
  }

  async function loadWindowList() {
    const { system_picker, windows, audio_inputs, sound, error } = await api(
      `/api/game/windows?source=${encodeURIComponent(capture.source || "")}`,
    );
    capture.windows = windows;
    // Android devices have a choice of where their sound plays, and the pairing over the Wi-Fi (even when adb couldn't list them).
    $("window-sound-row").hidden = $("window-pair").hidden = !sound;
    if (sound) $("window-sound").value = sound;
    $("window-error").textContent = error || "";
    $("window-error").hidden = !error;
    $("window-list").replaceChildren(...windows.map((window) => new Option(window.label, String(window.id))));
    // Cameras have the audio input of their sound, and the capture card's own is picked when a camera is.
    $("window-audio-row").hidden = !audio_inputs;
    $("window-audio").replaceChildren(
      new Option(translate("tools_games.no_sound"), ""),
      ...(audio_inputs || []).map((input) => new Option(input.label, input.id)),
    );
    return system_picker;
  }

  function suggestWindowAudio() {
    const window_ = capture.windows.find((listed) => String(listed.id) === $("window-list").value);
    if (window_ && "audio" in window_) $("window-audio").value = window_.audio || "";
  }

  // These are the components of the sources mirroring a phone, which the downloaded MiningCat doesn't have.
  const SOURCE_COMPONENTS = {
    airplay: {
      title: translate("tools_games.install_airplay"),
      text: translate("tools_games.airplay_text"),
    },
    android: {
      title: translate("tools_games.install_android"),
      text: translate("tools_games.android_text"),
    },
  };

  // This offers a source's component before its device is picked, and resolves to whether it is installed.
  async function componentReady(id = capture.source) {
    const source = capture.info.sources.find((candidate) => candidate.id === id);
    if (!source || source.installed !== false || !SOURCE_COMPONENTS[source.id]) return true;
    const { title, text } = SOURCE_COMPONENTS[source.id];
    const value = await chooseDialog(title, text, [
      { label: translate("common.not_now"), value: "" },
      { label: translate("common.install"), value: "install", primary: true },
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

  // This resolves to whether the phone of the selection mirrors (true for any other source). If not, it asks to connect it and waits.
  // With `start`, the dialog's button starts the capture, since its page's tab would be blocked without a click.
  async function phoneReady({ start = false } = {}) {
    const settings = capture.info.settings;
    const source = capture.info.sources.find((candidate) => candidate.id === settings.source);
    if (!source || !source.airplay) return true;
    if (!(await componentReady(source.id))) return false;
    let state = await api("/api/game/phone", {});
    if (state.ready) return true;
    const box = $("phone-dialog"),
      button = $("phone-start");
    $("phone-name").textContent = settings.window_label || translate("tools_games.the_phone_or_tablet");
    $("phone-receiver").textContent = state.receiver;
    $("phone-status").textContent = translate("tools_games.waiting_for_it");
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
          $("phone-status").textContent = ready
            ? translate("tools_games.device_connected", { device: state.device })
            : translate("tools_games.waiting_for_it");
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
        resolve(true); // Resolving within the click keeps the user gesture.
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
      // This request waits for the system's folder picker.
      if (sourceKind() === SOURCE_KINDS.folder)
        return await gameRequest("/api/game/folder", { leave_profile: capture.leaveProfile });
      // On Wayland, the OS shows its own dialog, which this request waits for.
      if (await loadWindowList())
        return await gameRequest("/api/game/window", { source: capture.source, leave_profile: capture.leaveProfile });
    } catch (err) {
      return showError(err);
    }
    const kind = sourceKind();
    $("window-title").textContent = kind.title;
    $("window-hint").textContent = kind.hint;
    MiningCatUI.showModal($("window-dialog"));
  }

  // This pairs an Android device over the Wi-Fi, then lists it.
  async function pairAndroid() {
    const status = $("pair-status");
    $("pair-ok").disabled = true;
    status.textContent = translate("tools_games.pairing");
    try {
      await api("/api/game/android/pair", { address: $("pair-address").value, code: $("pair-code").value });
      status.textContent = translate("tools_games.paired");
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
    const body = { source: capture.source, id: Number(value), leave_profile: capture.leaveProfile };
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
    MiningCatRegion.open({
      ...GAME_AREAS[area],
      loading: translate("tools_games.capturing"),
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
    const before = capture.info.settings;
    capture.info.settings = { ...before, ...change }; // The switch keeps its new position while the server answers.
    try {
      await gameRequest("/api/game/trigger", change);
    } catch (err) {
      capture.info.settings = before;
      showError(err);
      renderGame();
    }
  }

  async function toggleGame() {
    if (MiningCatJob.isRunning()) {
      $("game-start").disabled = true;
      MiningCatJob.setStatus(translate("tools_games.stopping"), 100);
      try {
        await api("/api/game/stop", {});
      } catch (err) {
        showError(err);
      }
      return;
    }
    if (capture.starting) return; // This ignores a double click.
    capture.starting = true;
    try {
      await startGame();
    } finally {
      capture.starting = false;
    }
  }

  async function startGame() {
    try {
      if (!(await phoneReady({ start: true }))) return;
    } catch (err) {
      return showError(err);
    }
    // The tab is opened right away, since one opened after waiting for the server would be blocked as a pop-up.
    const tab = window.open("/game/", "miningcat-game");
    try {
      setRunning(true, "game");
      await api("/api/game/start", { language: toolState.lang.id, convert: $("convert").value });
    } catch (err) {
      if (tab) tab.close();
      setRunning(false);
      showError(err);
    }
  }

  // Each name replaced in the lines has a row, and is replaced by a pronoun of the language or by the user's own text.

  const CUSTOM_REPLACEMENT = "\u0000custom";

  function pronouns() {
    return (capture.info.pronouns || {})[toolState.lang?.id] || [];
  }

  function replacementRow({ name = "", replacement } = {}) {
    const options = pronouns();
    const row = document.createElement("div");
    row.className = "input-group replacement-row";
    const nameInput = Object.assign(document.createElement("input"), {
      type: "text",
      className: "form-control replacement-name",
      placeholder: translate("tools_games.name_in_game"),
      value: name,
      spellcheck: false,
    });
    nameInput.setAttribute("aria-label", translate("tools_games.name_to_replace"));
    const choice = document.createElement("select");
    choice.className = "form-select replacement-choice";
    choice.setAttribute("aria-label", translate("tools_games.replaced_by"));
    choice.append(
      ...options.map((option) => new Option(option, option)),
      new Option(translate("tools_games.custom"), CUSTOM_REPLACEMENT),
    );
    const custom = Object.assign(document.createElement("input"), {
      type: "text",
      className: "form-control replacement-custom",
      placeholder: translate("tools_games.replaced_by"),
      spellcheck: false,
    });
    custom.setAttribute("aria-label", translate("tools_games.replaced_by_own"));
    const isPronoun = replacement === undefined ? options.length > 0 : options.includes(replacement);
    choice.value = isPronoun ? (replacement ?? options[0]) : CUSTOM_REPLACEMENT;
    custom.value = isPronoun ? "" : replacement || "";
    custom.hidden = isPronoun;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "btn btn-outline-secondary";
    remove.innerHTML = '<i class="bi bi-x-lg" aria-hidden="true"></i>';
    remove.setAttribute("aria-label", translate("tools_games.remove_this_name"));
    remove.title = translate("common.remove");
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

  // The rows are rebuilt only when the saved names or the language changed, so as not to disturb the user's typing or a new empty row.
  function renderReplacements(settings, locked) {
    const key = JSON.stringify([toolState.lang?.id, settings.replacements]);
    const box = $("game-replacements");
    if (key !== capture.replacementsKey) {
      capture.replacementsKey = key;
      box.replaceChildren(...(settings.replacements || []).map(replacementRow));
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
      capture.info.settings = data.settings;
      capture.replacementsKey = JSON.stringify([toolState.lang?.id, data.settings.replacements]);
    } catch (err) {
      showError(err);
    }
  }

  async function setGameSourceName(event) {
    try {
      const data = await api("/api/game/source-name", { source_name: event.target.value });
      capture.info.settings = data.settings;
    } catch (err) {
      showError(err);
    }
    renderGame();
  }

  function wire() {
    MiningCatRegion.wire();
    $("game-source").addEventListener("change", (event) => {
      capture.source = event.target.value;
      renderGame();
    });
    $("game-profile").addEventListener("change", (event) => selectProfile(event.target.value));
    $("game-profile-new").addEventListener("click", newProfile);
    $("game-profile-rename").addEventListener("click", renameProfile);
    $("game-profile-delete").addEventListener("click", deleteProfile);
    $("game-window-btn").addEventListener("click", selectGameWindow);
    $("game-screenshot-btn").addEventListener("click", () => selectGameArea("screenshot"));
    $("game-text-btn").addEventListener("click", () => selectGameArea("text"));
    $("game-hotkey").addEventListener("change", (event) => setGameTrigger({ hotkey: event.target.value }));
    $("game-freeze-hotkey").addEventListener("change", (event) =>
      setGameTrigger({ freeze_hotkey: event.target.value }),
    );
    $("game-continuous").addEventListener("change", (event) => setGameTrigger({ continuous: event.target.checked }));
    $("game-audio").addEventListener("change", (event) => setGameTrigger({ record_audio: event.target.checked }));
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

  MiningCatTool.open({
    kind: "game",
    wire,
    language: renderGame,
    busy: renderGame,
    loaded: refreshGame,
    installed: refreshGame,
    // The capture may have saved what the system allowed it (a Wayland restore token).
    finished: (event) => {
      if (event.kind === "game") refreshGame();
    },
  });
})();
