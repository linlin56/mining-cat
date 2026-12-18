// This is the choice of the language studied, on the home page.
"use strict";

window.MiningCatLanguagePicker = (() => {
  const { $, api, showError } = MiningCatHome;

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
          language.dictionaries ? `${language.dictionaries} dictionar${language.dictionaries > 1 ? "ies" : "y"}` : "",
          language.frequency_lists
            ? `${language.frequency_lists} frequency list${language.frequency_lists > 1 ? "s" : ""}`
            : "",
          language.words ? `${language.words.toLocaleString(UI_LOCALE)} words` : "",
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
