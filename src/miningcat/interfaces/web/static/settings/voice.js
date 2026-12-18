// Settings › Voice holds the voices reading the sentences, on this computer (OmniVoice, MMS for Taigi) or online (Edge, ElevenLabs).
"use strict";

(() => {
  const { $, study, api, el, options, showError, confirmBox } = MiningCatPage;
  const { EMPTY, done, row, showInstallLog } = MiningCatSettings;

  // OmniVoice is the local voice of every language (see infrastructure/speech/omnivoice_tts.py), and its options are saved right away.
  // They cover its quality, whether Edge's voices take over when they answer, and another voice for the studied language.
  const STEP_LABELS = { 8: "Fast (8 steps)", 16: "Better (16 steps, 2× slower)", 32: "Best (32 steps, 4× slower)" };

  async function renderLocalVoice() {
    try {
      const voice = await api(`/api/tts/local-voice?language=${encodeURIComponent(study.id)}`);
      $("tts-use-edge").checked = voice.use_edge;
      const taigi = Boolean(voice.mms); // Edge has no Taigi voice, so Taigi uses MMS or OmniVoice.
      $("edge-option").hidden = taigi;
      options(
        $("tts-steps"),
        voice.steps.map((step) => [String(step), STEP_LABELS[step] || `${step} steps`]),
        String(voice.chosen_steps),
      );
      $("local-voice-options").hidden = !voice.installed;
      $("tts-install").hidden = voice.installed;
      $("local-voice-badge").replaceChildren(...(voice.installed ? [done("Installed")] : []));
      $("mms-voice").hidden = !voice.mms || voice.mms.installed; // This is Taigi's own voice.
      $("local-voice-state").textContent = localVoiceText(voice, taigi);
      // An install may have started before the page loaded.
      if (!voice.installed || (voice.mms && !voice.mms.installed)) followInstall();
      await renderVoices();
    } catch (err) {
      showError(err);
    }
  }

  function localVoiceText(voice, taigi) {
    if (voice.installed)
      return voice.use_edge && !taigi
        ? "It also reads the sentences when Edge doesn't answer."
        : "The first sentence takes longer, as the voice loads.";
    const size = `About 4 GB with its model (or ${voice.install_command}).`;
    if (taigi) return `Optional, as MMS reads Taigi. ${size}`;
    return voice.use_edge
      ? `Without it, sentences can't be read when Edge doesn't answer. ${size}`
      : `Without it or Edge, sentences can't be read. ${size}`;
  }

  // A voice id says where the voice runs: Edge's end in "Neural" and ElevenLabs' in "ElevenLabs".
  const isElevenLabs = (voice) => voice.id.endsWith("-ElevenLabs");
  const voicePlace = (voice) =>
    isElevenLabs(voice)
      ? "Online, with your credits"
      : voice.id.endsWith("Neural")
        ? "Edge, online"
        : "On this computer";

  async function renderVoices() {
    const { voices, chosen } = await api(`/api/tts/voices?language=${encodeURIComponent(study.id)}`);
    const use = (voice) =>
      el("button", {
        type: "button",
        class: "btn btn-outline-secondary",
        text: "Use",
        "aria-label": `Use ${voice.label}`,
        onclick: () => chooseVoice(voice),
      });
    $("voice-list").replaceChildren(
      ...(voices.length
        ? voices.map((voice) =>
            row(voice.label, voicePlace(voice), [voice.id === chosen ? done("Main voice") : use(voice)]),
          )
        : [el("p", { class: `${EMPTY} py-3`, text: `No voice for ${study.name} yet. Install the one below.` })]),
    );
  }

  async function chooseVoice(voice) {
    // ElevenLabs only reads every sentence once it is the main voice, as it uses credits.
    if (isElevenLabs(voice) && !$("el-main").checked) {
      if (!(await confirmElevenLabsMain())) return;
      await saveElevenLabs({ main: true });
    }
    try {
      await api("/api/anki/config", { tts_voices: { [study.id]: voice.id } });
      await renderVoices();
    } catch (err) {
      showError(err);
    }
  }

  async function saveLocalVoice() {
    try {
      await api("/api/anki/config", {
        tts_use_edge: $("tts-use-edge").checked,
        tts_steps: Number($("tts-steps").value),
      });
      renderLocalVoice();
    } catch (err) {
      showError(err);
    }
  }

  // ElevenLabs is the online voice of the user's own account (see application/elevenlabs.py).
  // The key is never shown back, only its end, followed by the model, the voice of the studied language, and whether it is the main voice.
  async function renderElevenLabs() {
    try {
      const el11 = await api(`/api/tts/elevenlabs?language=${encodeURIComponent(study.id)}`);
      $("el-permissions").textContent = el11.permissions.join(", ");
      $("el-library").href = el11.voice_library;
      $("el-key").value = "";
      $("el-key").placeholder = el11.has_key
        ? `Saved (${el11.key_hint}). Paste another one to replace it`
        : el11.key_error
          ? "The saved key can't be read anymore: paste it again"
          : "Paste your key";
      $("el-key").title = el11.key_error;
      $("el-voice").value = el11.voice;
      $("el-main").checked = el11.main;
      for (const option of document.querySelectorAll(".mc-el-option")) option.hidden = !el11.has_key;
      $("el-state").textContent = "";
      if (el11.has_key) await renderElevenLabsAccount(el11);
    } catch (err) {
      showError(err);
    }
  }

  // The models and remaining credits are asked from ElevenLabs with the key.
  // An error there is most often a permission the key lacks, so it is shown under the options.
  async function renderElevenLabsAccount(el11) {
    const state = $("el-state");
    const voice = el11.voice ? `Voice: ${el11.voice_name || el11.voice}.` : "Add a voice ID to use ElevenLabs.";
    options($("el-model"), [["", "Latest"], ...(el11.model ? [[el11.model, el11.model]] : [])], el11.model);
    try {
      const { models, credits } = await api("/api/tts/elevenlabs/account");
      const label = (model) =>
        `${model.name}${model.languages.length && !model.languages.includes(study.id) ? " - doesn't list this language" : ""}`;
      const latest = models.find((model) => model.languages.includes(study.id)) || models[0];
      const listed = [
        ["", latest ? `Latest (now ${latest.name})` : "Latest"],
        ...models.map((model) => [model.id, label(model)]),
      ];
      if (el11.model && !models.some((model) => model.id === el11.model)) listed.splice(1, 0, [el11.model, el11.model]);
      options($("el-model"), listed, el11.model);
      const left =
        credits.limit != null
          ? `${(credits.limit - credits.used).toLocaleString(UI_LOCALE)} of ${credits.limit.toLocaleString(UI_LOCALE)} credits left`
          : "";
      const reset = credits.reset ? `, until ${new Date(credits.reset * 1000).toLocaleDateString(UI_LOCALE)}` : "";
      state.textContent = `${voice} ${left}${reset}.`;
      state.className = "mc-panel-text";
    } catch (err) {
      state.textContent = `${voice} ${err.message}`;
      state.className = "small text-warning-emphasis m-0";
    }
  }

  async function saveElevenLabs(values) {
    try {
      await api("/api/tts/elevenlabs", { language: study.id, ...values });
      await Promise.all([renderElevenLabs(), renderVoices()]);
    } catch (err) {
      showError(err);
    }
  }

  // The model and the voice are shown once there is a key.
  async function saveElevenLabsFields() {
    const key = $("el-key").value.trim();
    const hasOptions = !document.querySelector(".mc-el-option").hidden;
    if (!key && !hasOptions) return showError({ title: "ElevenLabs", message: "Paste your API key first." });
    await saveElevenLabs({
      ...(key ? { api_key: key } : {}),
      ...(hasOptions ? { model: $("el-model").value, voice: $("el-voice").value.trim() } : {}),
    });
  }

  // As the main voice, ElevenLabs reads every sentence without audio when a card is made, and it is the first voice of the audiobooks.
  // Each reading uses credits, so the user is asked first.
  const confirmElevenLabsMain = () =>
    confirmBox(
      "Use ElevenLabs as the main voice?",
      "ElevenLabs then reads every sentence without audio of the cards you make (and every word without a recording), " +
        "and it's the first voice of the audiobooks. Each character read uses your " +
        "ElevenLabs credits, and a book reads many characters. When your credits run out, the audio isn't generated " +
        "until you add some.",
      "Use ElevenLabs",
    );

  async function toggleElevenLabsMain() {
    const box = $("el-main");
    if (box.checked && !(await confirmElevenLabsMain())) {
      box.checked = false;
      return;
    }
    await saveElevenLabs({ main: box.checked });
  }

  // The install runs as a job, followed here until it ends with its log shown under the buttons.
  async function installOmniVoice() {
    const sure = await confirmBox(
      "Install OmniVoice?",
      "OmniVoice reads the sentences on your computer, in every language. The install is large (about 4 GB with its " +
        "model, a few minutes) and goes into its own folder, .venv-omnivoice.",
      "Install",
    );
    if (!sure) return;
    try {
      await api("/api/install-engines", { engines: "omnivoice", page: "settings" });
      followInstall();
    } catch (err) {
      showError(err);
    }
  }

  async function installTaigiVoice() {
    const sure = await confirmBox(
      "Install Taigi's voice?",
      "Meta's MMS reads Taigi on your computer. It comes with Taigi's speech engines (Qwen3-ASR, Meta's MMS): a large " +
        "install, a few minutes.",
      "Install",
    );
    if (!sure) return;
    try {
      await api("/api/install-engines", { engines: "taigi", page: "settings" });
      followInstall();
    } catch (err) {
      showError(err);
    }
  }

  let installPoll = null;
  async function followInstall() {
    if (installPoll) return;
    const buttons = [$("tts-install"), $("mms-install")];
    const state = $("tts-install-state");
    let seen = false; // Once the install was seen running, its end is reported.
    let closeLog = null;
    const check = async () => {
      let job;
      try {
        ({ job } = await api("/api/state"));
      } catch {
        return;
      }
      const installing = job.running && job.kind === "install";
      seen ||= installing;
      if (installing && !closeLog) closeLog = showInstallLog("install-log");
      for (const button of buttons) button.disabled = installing;
      state.textContent = installing ? job.status || "Installing…" : "";
      if (installing) return;
      clearInterval(installPoll);
      installPoll = null;
      // The last lines arrive with the job's end, so the log stays shown and open for a moment.
      if (closeLog) setTimeout(closeLog, 3000);
      if (!seen) return;
      const voice = await api(`/api/tts/local-voice?language=${encodeURIComponent(study.id)}`).catch(() => ({}));
      if (voice.installed || (voice.mms && voice.mms.installed)) {
        renderLocalVoice();
      } else if (job.status !== "Done") {
        state.textContent = "The install didn't finish: see its log below.";
      }
    };
    installPoll = setInterval(check, 2000);
    await check();
  }

  async function newLocalVoice() {
    const sure = await confirmBox(
      "Another voice",
      `OmniVoice will make up another ${study.name} voice: the current one is forgotten.`,
      "Change the voice",
    );
    if (!sure) return;
    try {
      await api("/api/tts/new-voice", { language: study.id });
      $("local-voice-state").textContent = "The next sentence will be read by a new voice.";
    } catch (err) {
      showError(err);
    }
  }

  function init() {
    $("tts-use-edge").addEventListener("change", saveLocalVoice);
    $("tts-steps").addEventListener("change", saveLocalVoice);
    $("tts-new-voice").addEventListener("click", newLocalVoice);
    $("tts-install").addEventListener("click", installOmniVoice);
    $("mms-install").addEventListener("click", installTaigiVoice);
    $("el-save").addEventListener("click", saveElevenLabsFields);
    $("el-main").addEventListener("change", toggleElevenLabsMain);
  }

  const show = () => Promise.all([renderLocalVoice(), renderElevenLabs()]);

  MiningCatSettings.tab("voice", { init, show });
})();
