// This is the Cards page, with the cards made with MiningCat, those waiting for Anki first.
"use strict";

(() => {
  const { translate, $, study, api, pageError, el, icon, showError, confirmBox, chosen } = MiningCatPage;

  const STATUSES = {
    pending: [translate("common.waiting"), "bg-warning-subtle text-warning-emphasis"],
    failed: [translate("common.refused"), "bg-danger-subtle text-danger-emphasis"],
    sent: [translate("common.in_anki"), "bg-success-subtle text-success-emphasis"],
    exported: [translate("common.exported"), "bg-info-subtle text-info-emphasis"],
  };
  const NONE = {
    failed: translate("cards.anki_refused_none"),
    sent: translate("cards.no_card_in_anki"),
    exported: translate("cards.no_card_exported"),
    "": translate("common.no_cards_yet"),
  };

  let loads = 0; // Each load gets a number, so an older one that answers later is ignored.

  async function send(card) {
    try {
      const { card: sent } = await api(`/api/cards/${card.id}/send`, {});
      if (sent.status !== "sent") showError(pageError(translate("common.not_sent"), sent.error));
      refresh();
    } catch (err) {
      showError(err);
    }
  }

  async function remove(card) {
    const sure = await confirmBox(
      translate("cards.delete_card_title"),
      translate("cards.delete_card_confirm", { expression: card.expression }),
      translate("common.delete"),
    );
    if (!sure) return;
    try {
      await api(`/api/cards/${card.id}/delete`, {});
      refresh();
    } catch (err) {
      showError(err);
    }
  }

  function row(card) {
    const [label, color] = STATUSES[card.status] || [card.status, "bg-secondary-subtle text-secondary-emphasis"];
    return el(
      "tr",
      {},
      el("td", { class: "fs-5 fw-semibold", lang: card.language, text: card.expression }),
      el("td", { lang: card.language, text: card.fields.sentence.replace(/<[^>]+>/g, "") }),
      el(
        "td",
        {},
        el("span", { class: `badge rounded-pill ${color}`, text: label }),
        card.error && card.status !== "sent"
          ? el("div", { class: "small text-danger-emphasis mt-1", text: MiningCatI18n.message(card.error) })
          : null,
      ),
      el(
        "td",
        { class: "text-end text-nowrap" },
        card.status === "sent"
          ? null
          : el("button", {
              class: "btn btn-sm btn-outline-secondary me-1",
              type: "button",
              text: translate("common.send"),
              onclick: () => send(card),
            }),
        el(
          "button",
          {
            class: "btn btn-sm btn-link link-secondary",
            type: "button",
            title: translate("common.delete"),
            "aria-label": translate("cards.delete_card_aria", { expression: card.expression }),
            onclick: () => remove(card),
          },
          icon("trash"),
        ),
      ),
    );
  }

  async function load() {
    const current = ++loads;
    const status = chosen("status");
    const params = new URLSearchParams({ language: study.id });
    if (status) params.set("status", status);
    const { cards } = await api(`/api/cards?${params}`);
    if (current !== loads) return;
    // The mascot sleeps when no card is waiting, and the other lists only say that they are empty.
    const noneWaiting = status === "pending" && !cards.length;
    $("none-waiting").hidden = !noneWaiting;
    $("waiting-hint").hidden = noneWaiting;
    $("cards-table").hidden = noneWaiting;
    const none = el(
      "tr",
      {},
      el("td", { colspan: "4", class: "text-body-secondary text-center py-5", text: NONE[status] || "" }),
    );
    $("cards").replaceChildren(...(cards.length ? cards.map(row) : [none]));
  }

  function refresh() {
    load().catch(showError);
    MiningCatSidebar.refreshCounts();
  }

  async function sendAll() {
    $("send").disabled = true;
    await MiningCatWaitingCards.send();
    $("send").disabled = false;
    refresh();
  }

  for (const input of document.querySelectorAll('input[name="status"]'))
    input.addEventListener("change", () => load().catch(showError));
  $("send").addEventListener("click", sendAll);
  $("export").addEventListener("click", () => MiningCatWaitingCards.exportFile().then(refresh));
  load().catch(showError);
})();
