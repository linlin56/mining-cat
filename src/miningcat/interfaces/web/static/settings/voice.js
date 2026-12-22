// Settings › Voice holds the voices reading the sentences, on this computer (OmniVoice, MMS for Taigi) or online (Edge, ElevenLabs).
"use strict";

(() => {
  const { translate, $, study, api, el, options, showError, confirmBox } = MiningCatPage;
  const { EMPTY, done, row, showInstallLog } = MiningCatSettings;

  // OmniVoice is the local voice of every language (see infrastructure/speech/omnivoice_tts.py), and its options are saved right away.
  // They cover its quality, whether Edge's voices take over when they answer, and another voice for the studied language.
  const STEP_LABELS = {
    8: translate("settings_voice.step_fast"),
    16: translate("settings_voice.step_better"),
    32: translate("settings_voice.step_best"),
  };

  async function renderLocalVoice() {
    try {
      const voice = await api(`/api/tts/local-voice?language=${encodeURIComponent(study.id)}`);
      $("tts-use-edge").checked = voice.use_edge;
      const taigi = Boolean(voice.mms); // Edge has no Taigi voice, so Taigi uses MMS or OmniVoice.
      $("edge-option").hidden = taigi;
      options(
        $("tts-steps"),
        voice.steps.map((step) => [
          String(step),
          STEP_LABELS[step] || translate("settings_voice.steps_count", { count: step }),
        ]),
        String(voice.chosen_steps),
      );
      $("local-voice-options").hidden = !voice.installed;
      $("tts-install").hidden = voice.installed;
      $("local-voice-badge").replaceChildren(...(voice.installed ? [done(translate("settings_voice.installed"))] : []));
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
        ? translate("settings_voice.also_reads_when_edge_fails")
        : translate("settings_voice.first_sentence_longer");
    const size = translate("settings_voice.install_size", { command: voice.install_command });
    if (taigi) return translate("settings_voice.optional_mms", { size });
    return voice.use_edge
      ? translate("settings_voice.without_edge", { size })
      : translate("settings_voice.without_edge_or", { size });
  }

  // A voice id says where the voice runs: Edge's end in "Neural" and ElevenLabs' in "ElevenLabs".
  const isElevenLabs = (voice) => voice.id.endsWith("-ElevenLabs");
  const voicePlace = (voice) =>
    isElevenLabs(voice)
      ? translate("settings_voice.online_credits")
      : voice.id.endsWith("Neural")
        ? translate("settings_voice.edge_online")
        : translate("settings_voice.on_this_computer");

  async function renderVoices() {
    const { voices, chosen } = await api(`/api/tts/voices?language=${encodeURIComponent(study.id)}`);
    const use = (voice) =>
      el("button", {
        type: "button",
        class: "btn btn-outline-secondary",
        text: translate("settings_voice.use"),
        "aria-label": translate("ui.use_voice", { voice: MiningCatI18n.message(voice.label) }),
        onclick: () => chooseVoice(voice),
      });
    $("voice-list").replaceChildren(
      ...(voices.length
        ? voices.map((voice) =>
            row(MiningCatI18n.message(voice.label), voicePlace(voice), [
              voice.id === chosen ? done(translate("settings_voice.main_voice")) : use(voice),
            ]),
          )
        : [el("p", { class: `${EMPTY} py-3`, text: translate("settings_voice.no_voice", { name: study.name }) })]),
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
        ? translate("settings_voice.saved_key_hint", { hint: el11.key_hint })
        : el11.key_error
          ? translate("settings_voice.saved_key_cant_read")
          : translate("settings_voice.paste_your_key");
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
    const voice = el11.voice
      ? translate("settings_voice.voice_line", { name: el11.voice_name || el11.voice })
      : translate("settings_voice.add_voice_id");
    options(
      $("el-model"),
      [["", translate("settings_voice.latest")], ...(el11.model ? [[el11.model, el11.model]] : [])],
      el11.model,
    );
    try {
      const { models, credits } = await api("/api/tts/elevenlabs/account");
      const label = (model) =>
        `${model.name}${model.languages.length && !model.languages.includes(study.id) ? translate("settings_voice.doesnt_list_language") : ""}`;
      const latest = models.find((model) => model.languages.includes(study.id)) || models[0];
      const listed = [
        [
          "",
          latest ? translate("settings_voice.latest_now", { name: latest.name }) : translate("settings_voice.latest"),
        ],
        ...models.map((model) => [model.id, label(model)]),
      ];
      if (el11.model && !models.some((model) => model.id === el11.model)) listed.splice(1, 0, [el11.model, el11.model]);
      options($("el-model"), listed, el11.model);
      const left =
        credits.limit != null
          ? translate("settings_voice.credits_left", {
              used: (credits.limit - credits.used).toLocaleString(UI_LOCALE),
              limit: credits.limit.toLocaleString(UI_LOCALE),
            })
          : "";
      const reset = credits.reset
        ? translate("settings_voice.until_date", { date: new Date(credits.reset * 1000).toLocaleDateString(UI_LOCALE) })
        : "";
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
    if (!key && !hasOptions)
      return showError({ title: "ElevenLabs", message: translate("settings_voice.paste_key_first") });
    await saveElevenLabs({
      ...(key ? { api_key: key } : {}),
      ...(hasOptions ? { model: $("el-model").value, voice: $("el-voice").value.trim() } : {}),
    });
  }

  // As the main voice, ElevenLabs reads every sentence without audio when a card is made, and it is the first voice of the audiobooks.
  // Each reading uses credits, so the user is asked first.
  const confirmElevenLabsMain = () =>
    confirmBox(
      translate("settings_voice.use_elevenlabs_main"),
      translate("settings_voice.elevenlabs_main_message"),
      translate("settings_voice.use_elevenlabs"),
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
      translate("settings_voice.install_omnivoice"),
      translate("settings_voice.install_omnivoice_message"),
      translate("common.install"),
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
      translate("settings_voice.install_taigi"),
      translate("settings_voice.install_taigi_message"),
      translate("common.install"),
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
      state.textContent = installing ? MiningCatI18n.message(job.status) || translate("settings_voice.installing") : "";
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
        state.textContent = translate("settings_voice.install_not_finished");
      }
    };
    installPoll = setInterval(check, 2000);
    await check();
  }

  async function newLocalVoice() {
    const sure = await confirmBox(
      translate("settings_voice.another_voice"),
      translate("settings_voice.another_voice_message", { name: study.name }),
      translate("settings_voice.change_voice"),
    );
    if (!sure) return;
    try {
      await api("/api/tts/new-voice", { language: study.id });
      $("local-voice-state").textContent = translate("settings_voice.next_sentence_new_voice");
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
