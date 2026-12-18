// Settings › Translation holds the language the sentences are translated to, and the models translating them on this computer.
// Each choice is saved right away.
"use strict";

(() => {
  const { $, study, api, el, icon, options, dialog, showError, confirmBox, chosen } = MiningCatPage;
  const { done, plain, row } = MiningCatSettings;

  const ABOUT = {
    "nllb-600m": "Fast.",
    "nllb-1.3b": "More accurate, slower.",
    "qwen3-4b": "The best for spoken language.",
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
        [["", "None: no translation"], ...targets.map((language) => [language.id, language.name])],
        target,
      );
      translationState.model = null;
      renderModels(await api("/api/translate/models"));
    } catch (err) {
      showError(err);
    }
  }

  const megabytes = (bytes) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`);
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
          model.label,
          megabytes(model.size),
          model.installed
            ? [done("Ready"), plain("trash", `Remove ${model.label}`, () => removeModel(model))]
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
                  " Download",
                ),
              ],
        ),
      ),
    );

    $("model-progress").hidden = !running && job.state !== "error";
    if (running) {
      const label = (models.find((model) => model.id === job.model) || { label: job.model }).label;
      $("model-progress-bar").style.width = `${job.total ? (100 * job.done) / job.total : 0}%`;
      $("model-progress-text").textContent = `${label}: ${
        job.step === "packages"
          ? "installing its packages (see the terminal)…"
          : job.total
            ? `${megabytes(job.done)} / ${megabytes(job.total)}`
            : "starting…"
      }`;
    } else if (job.state === "error") {
      $("model-progress-bar").style.width = "0%";
      $("model-progress-text").textContent = `Download failed: ${job.error}`;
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
    else if (wasRunning && job.state === "done") dialog("Downloaded", "The translation model is downloaded.");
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
              el("strong", { text: model.label }),
              el("small", { text: `${ABOUT[model.id] || ""} ${megabytes(model.size)}.`.trim() }),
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
      ? "It translates subtitles with the lines before them as context, better but slower. It needs an NVIDIA GPU or an " +
        "Apple Silicon Mac, with 16 GB of memory."
      : "Its license (CC-BY-NC 4.0) only allows non-commercial use.";
    const install = await confirmBox(
      `Download ${model.label}?`,
      `${model.label} is downloaded once (${megabytes(model.size)}) and translates every language, on your computer. ${about}` +
        `\n\nYou can also run \`make install-translation TRANSLATION=${model.id}\`.`,
      "Download",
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
        dialog(
          "Cards",
          `The cards' sentences are translated with ${nllb[0].label}, which isn't downloaded yet: download it under On this computer.`,
        );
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
