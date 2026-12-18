// The cards waiting for Anki are sent or exported here, for the Cards page and Settings › Anki.
"use strict";

window.MiningCatWaitingCards = (() => {
  const { study, api, pageError, el, dialog, showError } = MiningCatPage;

  async function send() {
    try {
      const result = await api("/api/cards/send-pending", { language: study.id });
      dialog("Cards", `${result.sent} sent to Anki, ${result.failed} refused, ${result.pending} still waiting.`);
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
        throw pageError(data.title || "Export", data.error || "Export failed");
      }
      const name = (res.headers.get("Content-Disposition") || "").match(/filename="?([^";]+)"?/);
      const href = URL.createObjectURL(await res.blob());
      const link = el("a", { href, download: name ? name[1] : "miningcat.apkg" });
      document.body.append(link);
      link.click();
      link.remove();
    } catch (err) {
      showError(err);
    }
  }

  return { send, exportFile };
})();
