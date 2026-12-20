// This is the choice of the language studied, on the home page.
"use strict";

window.MiningCatLanguagePicker = (() => {
  const { $, translate, api, showError } = MiningCatHome;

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

  function show(languages, current) {
    $("languages").replaceChildren(
      ...languages.map((language) => {
        // Each line covers one thing: the language's dictionaries, its frequency lists, or the user's words.
        const lines = [
          language.dictionaries
            ? translate("home_language_picker.dictionaries_count", {
                count: language.dictionaries,
                y: language.dictionaries > 1 ? "ies" : "y",
                s: language.dictionaries > 1 ? "s" : "",
              })
            : "",
          language.frequency_lists
            ? translate("home_language_picker.frequency_lists_count", {
                count: language.frequency_lists,
                s: language.frequency_lists > 1 ? "s" : "",
              })
            : "",
          language.words
            ? translate("home_language_picker.words_count", {
                count: language.words.toLocaleString(UI_LOCALE),
                s: language.words > 1 ? "s" : "",
              })
            : "",
        ];
        const button = document.createElement("button");
        button.type = "button";
        button.className = `btn btn-outline-primary mc-choice${current && current.id === language.id ? " active" : ""}`;
        const native = Object.assign(document.createElement("span"), {
          className: "fs-4 lh-sm",
          lang: language.tag,
          textContent: language.native,
        });
        const name = Object.assign(document.createElement("strong"), { textContent: language.name });
        // A blank line keeps every card as tall as the others.
        const stats = lines.map((text) =>
          Object.assign(document.createElement("small"), { className: "opacity-75", textContent: text || " " }),
        );
        button.append(native, name, ...stats);
        button.addEventListener("click", () => choose(language.id));
        const col = Object.assign(document.createElement("div"), { className: "col" });
        col.append(button);
        return col;
      }),
    );
  }

  return { show };
})();
