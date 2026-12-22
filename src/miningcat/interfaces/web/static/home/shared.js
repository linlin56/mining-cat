// The blocks of the home page share the language studied, the server's API and its errors.
"use strict";

window.MiningCatHome = (() => {
  const $ = (id) => document.getElementById(id);
  const translate = (key, params) => window.MiningCatI18n?.translate(key, params) ?? key;

  async function api(path, body) {
    const init =
      body === undefined
        ? {}
        : {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
            body: JSON.stringify(body),
          };
    const res = await fetch(path, init);
    const data = await res.json().catch(() => ({}));
    if (!res.ok)
      throw Object.assign(
        new Error(MiningCatI18n.message(data.error) || translate("ui.request_failed", { status: res.status })),
        {
          title: data.title || translate("common.error"),
        },
      );
    return data;
  }

  const showError = (err) => MiningCatUI.dialog(err.title || translate("common.error"), err.message || String(err));

  // Only the decks and the words of the language studied ({id, name...}) count, set once by home.js.
  return { $, translate, api, showError, study: null };
})();
