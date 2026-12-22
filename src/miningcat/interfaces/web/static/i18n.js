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
  let messages = [];
  let language = "en";
  let ready = null;

  function apply(data) {
    language = data.language || "en";
    translations = data.translations || {};
    // The most precise message comes first: "Failed: no audio." before "Failed: {reason}".
    messages = (data.messages || [])
      .map(([english, translated]) => messagePattern(english, translated))
      .sort((first, second) => second.precision - first.precision);
    window.UI_LOCALE = language;
    document.documentElement.lang = language;
  }

  // This recognizes an English message of the server, whatever its {name} placeholders hold.
  function messagePattern(english, translated) {
    const parts = english.split(/\{(\w+)\}/);
    const literals = parts.filter((_, index) => index % 2 === 0);
    const names = parts.filter((_, index) => index % 2 === 1);
    const escaped = literals.map((literal) => literal.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    return {
      names,
      translated,
      precision: literals.join("").length,
      regex: new RegExp(`^${escaped.join("(.+?)")}$`, "s"),
    };
  }

  // The server's messages are in English, so they are translated when they are shown.
  // A text it doesn't know (already translated, or a rare error) is given back as it is.
  function message(text) {
    for (const { names, translated, regex } of messages) {
      const match = regex.exec(text);
      // A message can hold another one, such as the reason of a failure.
      if (match) {
        const values = Object.fromEntries(names.map((name, index) => [name, message(match[index + 1])]));
        return translated.replace(/\{(\w+)\}/g, (_, name) => values[name]);
      }
    }
    return text;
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

  // Numbers are written the way the interface language does: "1.5" in English, "1,5" in French.
  const decimal = (value, digits) =>
    value.toLocaleString(language, { minimumFractionDigits: digits, maximumFractionDigits: digits });

  const percent = (fraction) => fraction.toLocaleString(language, { style: "percent" });

  // This is the size of a file or of a download, given in megabytes.
  function megabytes(size) {
    if (size >= 1000) return translate("common.gigabytes", { size: decimal(size / 1000, 1) });
    if (size < 1) return translate("common.under_a_megabyte");
    return translate("common.megabytes", {
      size: size.toLocaleString(language, { maximumFractionDigits: size < 10 ? 1 : 0 }),
    });
  }

  load();

  return { load, translate, message, locale, decimal, percent, megabytes };
})();
