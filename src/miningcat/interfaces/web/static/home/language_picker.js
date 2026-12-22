// This is the choice of the language studied, on the home page.
"use strict";

window.MiningCatLanguagePicker = (() => {
  const { $, translate, api, showError } = MiningCatHome;
  const { element } = MiningCatCharts;

  // The interface language is offered first: the page is drawn again in the chosen one.
  $("picker-ui-language")?.addEventListener("change", async () => {
    try {
      await api("/api/preferences", { ui_language: $("picker-ui-language").value });
      location.reload();
    } catch (err) {
      showError(err);
    }
  });

  // This is the page that sent the user here to choose a language first (see application/study_language.py).
  function nextPage() {
    const next = new URLSearchParams(location.search).get("next") || "";
    return /^\/[a-z-]+\/[^\s]*$/.test(next) ? next : null;
  }

  // The page is loaded again, since the side menu is drawn for the language by the server.
  async function choose(id) {
    try {
      await api("/api/profile", { language: id });
      location.href = nextPage() || "/";
    } catch (err) {
      showError(err);
    }
  }

  // Each line covers one thing: the user's words, the language's dictionaries, or its frequency lists.
  function countLines(language) {
    const { words, dictionaries, frequency_lists: lists } = language;
    return [
      words &&
        element(
          "small",
          "mc-language-words",
          translate("home_language_picker.words_count", {
            count: words.toLocaleString(UI_LOCALE),
            s: words > 1 ? "s" : "",
          }),
        ),
      dictionaries &&
        element(
          "small",
          "",
          translate("home_language_picker.dictionaries_count", {
            count: dictionaries,
            y: dictionaries > 1 ? "ies" : "y",
            s: dictionaries > 1 ? "s" : "",
          }),
        ),
      lists &&
        element(
          "small",
          "",
          translate("home_language_picker.frequency_lists_count", { count: lists, s: lists > 1 ? "s" : "" }),
        ),
    ].filter(Boolean);
  }

  function languageButton(language, chosen) {
    const tile = element("span", "mc-tile", MiningCatUI.icon(`letter-${language.id}`));
    tile.dataset.mcLanguage = language.id;
    const native = element("strong", "", language.native);
    native.lang = language.tag;
    const button = element(
      "button",
      `btn btn-outline-primary mc-choice mc-language${chosen ? " active" : ""}`,
      tile,
      element("span", "mc-language-text", native, element("span", "", language.name), ...countLines(language)),
    );
    button.type = "button";
    button.addEventListener("click", () => choose(language.id));
    return button;
  }

  function show(languages, current) {
    $("languages").replaceChildren(
      ...languages.map((language) => element("div", "col", languageButton(language, current?.id === language.id))),
    );
  }

  return { show };
})();
