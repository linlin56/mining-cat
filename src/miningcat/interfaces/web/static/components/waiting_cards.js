// The cards waiting for Anki are sent or exported here, for the Cards page and Settings › Anki.
"use strict";

window.MiningCatWaitingCards = (() => {
  const { translate, study, api, pageError, el, dialog, showError } = MiningCatPage;

  async function send() {
    try {
      const result = await api("/api/cards/send-pending", { language: study.id });
      dialog(
        translate("nav.cards"),
        translate("cards.send_result", {
          sent: result.sent,
          failed: result.failed,
          pending: result.pending,
          es: result.sent === 1 ? "" : "s",
          fs: result.failed === 1 ? "" : "s",
        }),
      );
    } catch (err) {
      showError(err);
    }
  }

  // The answer is a file, which a link downloads.
  async function exportFile() {
    try {
      const res = await fetch("/api/cards/export", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
        body: JSON.stringify({ language: study.id }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw pageError(data.title || translate("common.export"), data.error || translate("cards.export_failed"));
      }
      const name = (res.headers.get("Content-Disposition") || "").match(/filename="?([^";]+)"?/);
      const href = URL.createObjectURL(await res.blob());
      const link = el("a", { href, download: name ? name[1] : "miningcat.apkg" });
      document.body.append(link);
      link.click();
      link.remove();
      const leftOut = Number(res.headers.get("X-MiningCat-Left-Out"));
      if (leftOut) dialog(translate("nav.cards"), translate("cards.export_left_out", { count: leftOut }));
    } catch (err) {
      showError(err);
    }
  }

  return { send, exportFile };
})();
