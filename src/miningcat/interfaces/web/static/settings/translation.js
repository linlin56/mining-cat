// Settings › Translation holds the language the sentences are translated to, and the models translating them on this computer.
// Each choice is saved right away.
"use strict";

(() => {
  const { translate, $, study, api, el, icon, options, dialog, showError, confirmBox, chosen } = MiningCatPage;
  const { done, plain, row } = MiningCatSettings;

  const ABOUT = {
    "nllb-600m": translate("settings_translation.fast"),
    "nllb-1.3b": translate("settings_translation.more_accurate"),
    "qwen3-4b": translate("settings_translation.qwen3_best"),
  };

  const translationState = { models: [], model: null, job: "", cardsWithContext: undefined };

  // These are the translation model of the settings (NLLB-200 or Qwen3) and the language sentences are translated to.
  async function renderTranslation() {
    try {
      const { languages, chosen: target } = await api("/api/translate/languages");
      // Translating to the language studied is pointless: it's only listed if it was chosen before.
      const targets = languages.filter((language) => language.id !== study.id || language.id === target);
      options(
        $("translation-language"),
        [
          ["", translate("settings_translation.no_translation")],
          ...targets.map((language) => [language.id, language.name]),
        ],
        target,
      );
      translationState.model = null;
      renderModels(await api("/api/translate/models"));
    } catch (err) {
      showError(err);
    }
  }

  const chosenModel = () =>
    translationState.models.find((translationModel) => translationModel.id === translationState.model) ||
    translationState.models[0];

  let modelPoll = null;
  function renderModels({ model, models, job, cards_with_context }) {
    const wasRunning = translationState.job === "running";
    const running = job.state === "running";
    translationState.job = job.state;
    translationState.models = models;
    // The model chosen stays, even before it is saved.
    translationState.model ??= model;
    renderChoices();
    if (translationState.cardsWithContext === undefined)
      $("cards-context").checked = translationState.cardsWithContext = cards_with_context;
    renderCardsContext();

    $("model-list").replaceChildren(
      ...models.map((model) =>
        row(
          MiningCatI18n.message(model.label),
          MiningCatI18n.megabytes(model.size / 1e6),
          model.installed
            ? [
                done(translate("settings_translation.ready")),
                plain(
                  "trash",
                  translate("settings_translation.remove_model", { label: MiningCatI18n.message(model.label) }),
                  () => removeModel(model),
                ),
              ]
            : [
                el(
                  "button",
                  {
                    type: "button",
                    class: "btn btn-outline-secondary",
                    disabled: running,
                    onclick: () => installModel(model),
                  },
                  icon("download"),
                  " " + translate("settings_translation.download"),
                ),
              ],
        ),
      ),
    );

    $("model-progress").hidden = !running && job.state !== "error";
    if (running) {
      const downloading = models.find((model) => model.id === job.model);
      const label = downloading ? MiningCatI18n.message(downloading.label) : job.model;
      $("model-progress-bar").style.width = `${job.total ? (100 * job.done) / job.total : 0}%`;
      $("model-progress-text").textContent =
        job.step === "packages"
          ? translate("settings_translation.progress_packages", { label })
          : job.total
            ? translate("settings_translation.progress_downloading", {
                label,
                done: MiningCatI18n.megabytes(job.done / 1e6),
                total: MiningCatI18n.megabytes(job.total / 1e6),
              })
            : translate("settings_translation.progress_starting", { label });
    } else if (job.state === "error") {
      $("model-progress-bar").style.width = "0%";
      $("model-progress-text").textContent = translate("settings_translation.download_failed", {
        error: MiningCatI18n.message(job.error),
      });
    }
    clearTimeout(modelPoll);
    if (running)
      modelPoll = setTimeout(async () => {
        try {
          renderModels(await api("/api/translate/models"));
        } catch (err) {
          showError(err);
        }
      }, 700);
    else if (wasRunning && job.state === "done")
      dialog(translate("settings_translation.downloaded"), translate("settings_translation.downloaded_message"));
  }

  // Each model is a card to choose (components/forms.html has the same markup).
  // They are drawn once, as the list is read again during a download and would take the focus away.
  function renderChoices() {
    const box = $("translation-models");
    if (!box.children.length)
      box.replaceChildren(
        ...translationState.models.map((model) => {
          const id = `translation-model-${model.id}`;
          return el(
            "div",
            {},
            el("input", {
              type: "radio",
              class: "btn-check",
              name: "translation-model",
              id,
              value: model.id,
              autocomplete: "off",
              onchange: chooseModel,
            }),
            el(
              "label",
              { class: "mc-option", for: id },
              el("strong", { text: MiningCatI18n.message(model.label) }),
              el("small", { text: `${ABOUT[model.id] || ""} ${MiningCatI18n.megabytes(model.size / 1e6)}.`.trim() }),
            ),
          );
        }),
      );
    for (const input of box.querySelectorAll("input")) input.checked = input.value === translationState.model;
  }

  // Qwen3 translates the subtitles, and the cards' sentences only when asked since NLLB-200 is faster.
  function renderCardsContext() {
    $("cards-context-field").hidden = !chosenModel().context;
  }

  async function removeModel(model) {
    try {
      renderModels(await api(`/api/translate/models/${model.id}/delete`, {}));
    } catch (err) {
      showError(err);
    }
  }

  // A model is downloaded once, in the background (with the packages of its engine, when they're missing).
  async function installModel(model) {
    const about = model.context
      ? translate("settings_translation.about_context")
      : translate("settings_translation.about_license");
    const install = await confirmBox(
      translate("settings_translation.download_model", { label: MiningCatI18n.message(model.label) }),
      translate("settings_translation.download_message", {
        label: MiningCatI18n.message(model.label),
        size: MiningCatI18n.megabytes(model.size / 1e6),
        about,
      }) +
        "\n\n" +
        translate("settings_translation.download_make_hint", { id: model.id }),
      translate("settings_translation.download"),
    );
    if (!install) return false;
    try {
      renderModels(await api(`/api/translate/models/${model.id}/install`, {}));
    } catch (err) {
      showError(err);
      return false;
    }
    return true;
  }

  // A model not downloaded yet is offered, and the choice is saved either way.
  async function chooseModel() {
    translationState.model = chosen("translation-model");
    renderCardsContext();
    const model = chosenModel();
    if ($("translation-language").value && !model.installed && translationState.job !== "running")
      await installModel(model);
    await saveTranslation();
  }

  async function saveTranslation() {
    const model = chosenModel();
    const target = $("translation-language").value;
    try {
      await api("/api/anki/config", {
        translation_model: model.id,
        translation_language: target,
        translation_cards_with_context: $("cards-context").checked,
      });
      translationState.cardsWithContext = $("cards-context").checked;
      // The cards' sentences need an NLLB model.
      const nllb = translationState.models.filter((model) => !model.context);
      if (target && model.context && !$("cards-context").checked && !nllb.some((model) => model.installed)) {
        dialog(translate("nav.cards"), translate("settings_translation.cards_need_nllb", { label: nllb[0].label }));
      }
    } catch (err) {
      showError(err);
    }
  }

  function init() {
    $("translation-language").addEventListener("change", saveTranslation);
    $("cards-context").addEventListener("change", saveTranslation);
  }

  MiningCatSettings.tab("translation", { init, show: renderTranslation });
})();
