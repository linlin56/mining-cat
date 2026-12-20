// The interface translations, embedded by the server in the page (base.html) or fetched from /api/i18n.
// Pages call translate("nav.home") for a translated string.
"use strict";

// These two globals are defined once here: classic scripts share the global scope, so no page script may redeclare them.
// A second `const translate` would be a SyntaxError that kills the whole script.
// This file is included first in base.html, before theme.js and the deferred page scripts.
window.translate = (key, params) => window.MiningCatI18n.translate(key, params);
window.UI_LOCALE = "en";

window.MiningCatI18n = (() => {
  let translations = {};
  let language = "en";
  let ready = null;

  function apply(data) {
    language = data.language || "en";
    translations = data.translations || {};
    window.UI_LOCALE = language;
    document.documentElement.lang = language;
  }

  // The server embeds the translations in the page, so they are ready before any other script runs.
  // Without them (a page not rendered by the server), they are fetched once.
  function load() {
    if (!ready) {
      if (window.MiningCatI18nData) {
        apply(window.MiningCatI18nData);
        ready = Promise.resolve();
      } else {
        ready = fetch("/api/i18n")
          .then((res) => res.json())
          .then(apply)
          .catch(() => {
            // Without the server, the keys themselves are shown.
          });
      }
    }
    return ready;
  }

  // The translation of `key`, with {name} placeholders replaced from `params`. Falls back to the key itself.
  function translate(key, params = {}) {
    let text = translations[key] || key;
    for (const [name, value] of Object.entries(params)) {
      text = text.replaceAll(`{${name}}`, String(value));
    }
    return text;
  }

  const locale = () => language;

  load();

  return { load, translate, locale };
})();
