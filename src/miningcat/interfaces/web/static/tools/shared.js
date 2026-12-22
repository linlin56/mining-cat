// The tools' pages (Subtitles, Audiobooks, Word lists, CSV to cards, Games) share their options, the variant of the language and the files sent.
// Each page calls open() with what is its own.
"use strict";

window.MiningCatTool = (() => {
  const { $, translate, study, api, pageError, dialog, showError } = MiningCatPage;

  const toolState = {
    opts: null, // These are the options from /api/options.
    lang: null, // This is the variant chosen, among the options.
    precision: "",
    uploads: 0,
    running: false,
    jobKind: null, // This is the kind of the running job ("audiobook", "video", "game", "install" or "csv").
  };

  // The page shown is {kind, wire, language, busy, loaded, done, finished, installed, aligning, speech, unlocked}, all optional.
  let page = {};

  // This resolves to the value of the button clicked ("" if the dialog was dismissed).
  const chooseDialog = (title, message, buttons) => MiningCatUI.dialog(title, message, buttons);
  const askYesNo = (title, message) =>
    dialog(title, message, [
      { label: translate("common.no"), value: false },
      { label: translate("common.yes"), value: true, primary: true },
    ]);

  const openFolder = (which) => api("/api/open-folder", { which }).catch(showError);

  // This uploads with a progress readout, since audiobooks can weigh hundreds of MB.
  function upload(kind, fileList, statusEl) {
    const form = new FormData();
    for (const file of fileList) form.append("files", file, file.name);
    toolState.uploads += 1;
    refreshBusy();
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `/api/upload/${kind}`);
      xhr.setRequestHeader("X-MiningCat", "1");
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && statusEl)
          statusEl.textContent = translate("ui.copying", { percent: Math.round((event.loaded / event.total) * 100) });
      };
      xhr.onload = () => {
        let data = {};
        try {
          data = JSON.parse(xhr.responseText);
        } catch {
          // The data stays {} when the answer is not JSON.
        }
        if (xhr.status >= 200 && xhr.status < 300) resolve(data);
        else
          reject(
            pageError(
              data.title || translate("ui.upload_failed"),
              MiningCatI18n.message(data.error) || translate("ui.upload_failed"),
            ),
          );
      };
      xhr.onerror = () => reject(pageError(translate("ui.upload_failed"), translate("ui.upload_failed_hint")));
      xhr.send(form);
    }).finally(() => {
      toolState.uploads -= 1;
      if (statusEl) statusEl.textContent = "";
      refreshBusy();
    });
  }

  // The files added stay chosen when the user opens another tool, as long as the tab is open.
  const filesKey = (kind) => `miningcat-files-${kind}`;

  function rememberFiles(kind, files) {
    try {
      sessionStorage.setItem(filesKey(kind), JSON.stringify(files.map((file) => file.path)));
    } catch {
      // Without storage, the files are added again after another page.
    }
  }

  // The server deletes the uploads when it starts, so only the files still there come back, else the `fallback` ones.
  async function chosenFiles(kind, fallback) {
    let paths = null;
    try {
      paths = JSON.parse(sessionStorage.getItem(filesKey(kind)));
    } catch {
      // Without storage, no file was remembered.
    }
    if (!paths) return fallback;
    if (!paths.length) return [];
    const { files } = await api("/api/files/existing", { files: paths });
    return files.length ? files : fallback;
  }

  const skippedFiles = (rejected) => {
    if (rejected.length)
      dialog(translate("ui.unsupported_files"), `${translate("ui.unsupported_files_hint")}\n${rejected.join("\n")}`);
  };

  const accepted = (extensions) => extensions.map((extension) => `.${extension}`).join(",");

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

  function dropzone(id, handler) {
    const zone = $(id);
    const locked = () => toolState.running && !page.unlocked;
    zone.addEventListener("dragover", (event) => {
      if (locked() || !event.dataTransfer.types.includes("Files")) return;
      event.preventDefault();
      zone.classList.add("mc-file-over");
    });
    zone.addEventListener("dragleave", () => zone.classList.remove("mc-file-over"));
    zone.addEventListener("drop", (event) => {
      event.preventDefault();
      zone.classList.remove("mc-file-over");
      if (!locked()) handler([...event.dataTransfer.files]);
    });
  }

  // A file or window label is dimmed until something is chosen.
  function setSelected(label, selected) {
    label.classList.toggle("text-body-secondary", !selected);
    label.classList.toggle("fw-semibold", selected);
  }

  // The conversion labels come from the server and are also the values sent back.
  // Only their display text is translated; the option's value stays the server's label.
  // Labels absent from this mapping read the same in every language (Taigi's writing systems).
  const CONVERT_LABEL_KEYS = {
    "No conversion": "ui.no_conversion",
    "Traditional - Taiwan": "tools.convert_traditional_taiwan",
    "Traditional - Chinese": "tools.convert_traditional_chinese",
    "Simplified - China": "tools.convert_simplified_china",
  };

  function fillSelect(select, values, value) {
    select.replaceChildren(
      ...values.map(
        (item) =>
          new Option(
            CONVERT_LABEL_KEYS[item] ? translate(CONVERT_LABEL_KEYS[item]) : MiningCatI18n.message(item),
            item,
          ),
      ),
    );
    select.value = values.includes(value) ? value : values[0];
  }

  // The variant of the language (Mandarin in Taiwan or China) is the same on every tool.

  const VARIANT_KEY = `miningcat-variant-${study.id}`;

  // A choice made before the characters learned changed in Settings › Characters no longer counts.
  function savedVariant() {
    try {
      const saved = JSON.parse(localStorage.getItem(VARIANT_KEY));
      return saved?.script === toolState.opts.script ? saved.variant : null;
    } catch {
      return null;
    }
  }

  function chooseVariant() {
    try {
      const choice = { variant: $("language").value, script: toolState.opts.script };
      localStorage.setItem(VARIANT_KEY, JSON.stringify(choice));
    } catch {
      // A private window blocks storage.
    }
    onLanguageChange();
  }

  function onLanguageChange() {
    if (!$("language")) return; // The CSV to cards page has no variant to choose.
    toolState.lang = toolState.opts.languages.find((language) => language.id === $("language").value);
    const convert = $("convert");
    if (convert) {
      fillSelect(convert, toolState.lang.convert, translate("ui.no_conversion"));
      $("convert-field").hidden = toolState.lang.convert.length <= 1;
    }
    if (!toolState.lang.precision.includes(toolState.precision)) toolState.precision = toolState.lang.precision[0];
    fillPrecision();
    page.language?.();
    if (page.speech && toolState.lang.needs_install) offerInstall();
  }

  // Qwen3-ASR models only transcribe, so they are not offered to align a book on its audio.
  function fillPrecision() {
    const select = $("precision");
    if (!select) return;
    const values = page.aligning?.() ? toolState.lang.align_precision : toolState.lang.precision;
    // Like the server, a model that is not offered falls back to the default one.
    fillSelect(
      select,
      values,
      values.includes(toolState.precision) ? toolState.precision : toolState.opts.default_precision,
    );
  }

  const common = () => ({
    language: toolState.lang.id,
    convert: $("convert").value,
    precision: toolState.precision,
  });

  // The speech engines are offered when they are missing.

  // This is what each install brings (see engine_install.py).
  const INSTALL_ENGINES = {
    qwen: translate("tools_shared.qwen_engine_desc"),
    taigi: translate("tools_shared.taigi_engine_desc"),
  };
  let installOffered = false;

  const install = (engines) => api("/api/install-engines", { engines }).catch(showError);

  // The language's engines (Taigi's) are offered once per page load, and the installation then runs as a job.
  async function offerInstall() {
    if (installOffered || toolState.running) return;
    installOffered = true;
    const engines = toolState.lang.needs_install;
    const wanted = await dialog(
      translate("ui.install_speech_engines"),
      translate("tools_shared.engine_is", {
        label: MiningCatI18n.message(toolState.lang.label),
        description: INSTALL_ENGINES[engines],
      }) +
        " " +
        translate("tools_shared.install_large") +
        translate("tools_shared.install_now", { engines }),
      [
        { label: translate("ui.not_now"), value: false },
        { label: translate("ui.install"), value: true, primary: true },
      ],
    );
    if (wanted) install(engines);
  }

  // The downloaded MiningCat ships without Whisper, so it is offered before a run that needs it.
  // This resolves to whether the run goes on.
  async function speechReady(why, optional = false) {
    if (toolState.opts.speech_installed) return true;
    const value = await chooseDialog(
      translate("ui.install_whisper"),
      translate("tools_shared.whisper_missing", { why }),
      [
        { label: translate("ui.not_now"), value: "" },
        ...(optional ? [{ label: translate("ui.run_without"), value: "run" }] : []),
        { label: translate("ui.install"), value: "install", primary: true },
      ],
    );
    if (value === "install") await install("speech");
    return value === "run";
  }

  // After an install, the engines are there and the Qwen3-ASR models offered.
  async function reloadOptions() {
    try {
      toolState.opts = await api("/api/options");
      installOffered = false;
      onLanguageChange();
      page.installed?.();
      await dialog(translate("ui.done"), translate("ui.engines_installed"));
    } catch (err) {
      showError(err);
    }
  }

  function refreshBusy() {
    $("controls").disabled = toolState.running && !page.unlocked;
    page.busy?.(toolState.running || toolState.uploads > 0);
  }

  function setRunning(running, kind = null) {
    toolState.running = running;
    toolState.jobKind = running ? kind : null;
    refreshBusy();
  }

  async function clearOutput() {
    const ok = await askYesNo(translate("ui.clear_output"), translate("ui.clear_output_confirm"));
    if (!ok) return;
    try {
      await api("/api/clear-output", {});
      MiningCatUI.toast(translate("ui.output_cleared"), "success");
    } catch (err) {
      showError(err);
    }
  }

  async function open(description) {
    page = description;
    try {
      toolState.opts = await api("/api/options");
      // There is nothing to show when the language studied can't use this tool (its page says so).
      if (!$("controls")) return;
      toolState.precision = toolState.opts.default_precision;
      $("precision")?.addEventListener("change", (event) => {
        toolState.precision = event.target.value;
      });
      page.wire?.(toolState.opts);
      const variants = toolState.opts.languages;
      if ($("language") && variants.length) {
        $("language").replaceChildren(
          ...variants.map((language) => new Option(MiningCatI18n.message(language.label), language.id)),
        );
        $("language").value = variants.some((language) => language.id === savedVariant())
          ? savedVariant()
          : toolState.opts.default_language;
        $("language").addEventListener("change", chooseVariant);
        $("language-field").hidden = variants.length <= 1;
        onLanguageChange();
      }
      // Dropping a file beside a drop zone must not navigate away from the page.
      window.addEventListener("dragover", (event) => event.preventDefault());
      window.addEventListener("drop", (event) => event.preventDefault());
      // Leaving the page would stop what only runs in it.
      window.addEventListener("beforeunload", (event) => {
        if (toolState.uploads > 0 || toolState.jobKind === "csv") event.preventDefault();
      });
      const state = await api("/api/state");
      if ($("job")) MiningCatJob.follow(page, state.job);
      else refreshBusy();
      await page.loaded?.(state);
    } catch (err) {
      showError(err);
    }
  }

  return {
    toolState,
    accepted,
    chooseDialog,
    chosenFiles,
    clearOutput,
    common,
    dropzone,
    filePicker,
    fillPrecision,
    fillSelect,
    onLanguageChange,
    open,
    openFolder,
    refreshBusy,
    reloadOptions,
    rememberFiles,
    setRunning,
    setSelected,
    skippedFiles,
    speechReady,
    upload,
  };
})();
