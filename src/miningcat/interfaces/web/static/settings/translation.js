// Settings › Translation holds the language the sentences are translated to, and the models translating them on this computer.
"use strict";

(() => {
  const { $, study, api, el, icon, options, dialog, showError, confirmBox } = MiningCatPage;

  const translationState = { models: [], model: null, job: "", cardsWithContext: undefined };

  // These are the translation model of the settings (NLLB-200 or Qwen3) and the language sentences are translated to.
  async function renderTranslation() {
    try {
      const { languages, chosen } = await api("/api/translate/languages");
      // Translating to the language studied is pointless: it's only listed if it was chosen before.
      const targets = languages.filter((language) => language.id !== study.id || language.id === chosen);
      options(
        $("translation-language"),
        [["", "None: no translation"], ...targets.map((target) => [target.id, target.name])],
        chosen,
      );
      translationState.model = null;
      renderModels(await api("/api/translate/models"));
    } catch (err) {
      showError(err);
    }
  }

  const megabytes = (bytes) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`);
  const chosenModel = () =>
    translationState.models.find((translationModel) => translationModel.id === $("translation-model").value) ||
    translationState.models[0];

  let modelPoll = null;
  function renderModels({ model, models, job, cards_with_context }) {
    const wasRunning = translationState.job === "running";
    const running = job.state === "running";
    translationState.job = job.state;
    translationState.models = models;
    // The model chosen in the list stays, saved or not.
    translationState.model ??= model;
    if ($("translation-model").value) translationState.model = $("translation-model").value;
    options(
      $("translation-model"),
      models.map((model) => [
        model.id,
        `${model.label} (${megabytes(model.size)}${model.installed ? "" : ", not downloaded"})`,
      ]),
      translationState.model,
    );
    if (translationState.cardsWithContext === undefined)
      $("cards-context").checked = translationState.cardsWithContext = cards_with_context;
    renderCardsContext();

    $("model-list").replaceChildren(
      el(
        "table",
        { class: "table table-sm align-middle mb-0" },
        el(
          "tbody",
          {},
          ...models.map((model) =>
            el(
              "tr",
              {},
              el("td", { text: model.label }),
              el("td", {
                class: "text-body-secondary",
                text: model.installed ? megabytes(model.size) : "not downloaded",
              }),
              el(
                "td",
                { class: "text-end" },
                model.installed
                  ? el(
                      "button",
                      {
                        type: "button",
                        class: "btn btn-sm btn-outline-danger",
                        title: "Remove",
                        "aria-label": `Remove ${model.label}`,
                        onclick: async () => {
                          try {
                            renderModels(await api(`/api/translate/models/${model.id}/delete`, {}));
                          } catch (err) {
                            showError(err);
                          }
                        },
                      },
                      icon("trash"),
                    )
                  : el(
                      "button",
                      {
                        type: "button",
                        class: "btn btn-sm btn-outline-secondary",
                        disabled: running,
                        onclick: () => installModel(model),
                      },
                      icon("download"),
                      ` Download (${megabytes(model.size)})`,
                    ),
              ),
            ),
          ),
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

  // Qwen3 translates the subtitles, and the cards' sentences only when asked since NLLB-200 is faster.
  function renderCardsContext() {
    $("cards-context-field").hidden = !chosenModel().context;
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

  async function saveTranslation() {
    const chosen = chosenModel();
    const target = $("translation-language").value;
    // A model not downloaded yet is offered first, and the choice is saved either way.
    if (target && !chosen.installed && translationState.job !== "running") await installModel(chosen);
    try {
      await api("/api/anki/config", {
        translation_model: chosen.id,
        translation_language: target,
        translation_cards_with_context: $("cards-context").checked,
      });
      translationState.cardsWithContext = $("cards-context").checked;
      // The cards' sentences need an NLLB model.
      const nllb = translationState.models.filter((model) => !model.context);
      if (target && chosen.context && !$("cards-context").checked && !nllb.some((model) => model.installed)) {
        dialog(
          "Cards",
          `The cards' sentences are translated with ${nllb[0].label}, which isn't downloaded yet: download it under Models.`,
        );
      }
      $("translation-saved").textContent = "Saved.";
      setTimeout(() => {
        $("translation-saved").textContent = "";
      }, 3000);
    } catch (err) {
      showError(err);
    }
  }

  function init() {
    $("translation-save").addEventListener("click", saveTranslation);
    $("translation-model").addEventListener("change", renderCardsContext);
  }

  MiningCatSettings.tab("translation", { init, show: renderTranslation });
})();
