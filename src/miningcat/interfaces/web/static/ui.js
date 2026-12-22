// What the pages share on top of Bootstrap: a message dialog (a modal), toasts and icons.
"use strict";

// The translate() and UI_LOCALE globals are defined by i18n.js, included first in base.html.
window.MiningCatUI = (() => {
  let modal = null;
  let queue = Promise.resolve();

  function messageModal() {
    if (modal) return modal;
    modal = document.createElement("div");
    modal.className = "modal";
    modal.tabIndex = -1;
    modal.setAttribute("aria-labelledby", "mc-dialog-title");
    modal.innerHTML = `
      <div class="modal-dialog modal-dialog-centered">
        <div class="modal-content">
          <div class="modal-header">
            <h2 class="modal-title fs-5" id="mc-dialog-title"></h2>
            <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="${translate("common.close")}"></button>
          </div>
          <div class="modal-body"><p class="mc-pre-line mb-0"></p></div>
          <div class="modal-footer"></div>
        </div>
      </div>`;
    document.body.append(modal);
    return modal;
  }

  // This resolves to the clicked button's value as a string, or "" when the dialog is dismissed, with buttons as [{label, value, primary}].
  // Only one dialog shows at a time, and the next ones wait for it to close.
  function dialog(title, message, buttons = [{ label: translate("common.ok"), value: true, primary: true }]) {
    const answer = queue.then(
      () =>
        new Promise((resolve) => {
          const box = messageModal();
          const instance = bootstrap.Modal.getOrCreateInstance(box);
          let value = "";
          box.querySelector(".modal-title").textContent = MiningCatI18n.message(title);
          box.querySelector(".modal-body p").textContent = MiningCatI18n.message(message);
          box.querySelector(".modal-footer").replaceChildren(
            ...buttons.map((spec) => {
              const button = document.createElement("button");
              button.type = "button";
              button.className = spec.primary ? "btn btn-primary" : "btn btn-outline-secondary";
              button.textContent = spec.label;
              button.addEventListener("click", () => {
                value = String(spec.value);
                instance.hide();
              });
              return button;
            }),
          );
          box.addEventListener("hidden.bs.modal", () => resolve(value), { once: true });
          instance.show();
          box.querySelector(".modal-footer .btn-primary")?.focus();
        }),
    );
    queue = answer.catch(() => {});
    return answer;
  }

  // A modal of the page (without .fade: shown and hidden at once).
  const showModal = (element) => bootstrap.Modal.getOrCreateInstance(element).show();
  const hideModal = (element) => bootstrap.Modal.getOrCreateInstance(element).hide();
  const isModalOpen = () => Boolean(document.querySelector(".modal.show"));

  // The kind is "info", "success", "warning" or "error".
  const TOAST_COLOURS = {
    info: "text-bg-dark",
    success: "text-bg-success",
    warning: "text-bg-warning",
    error: "text-bg-danger",
  };
  let toastBox = null;

  function toast(message, kind = "info") {
    if (!toastBox) {
      const container = document.createElement("div");
      container.className = "toast-container position-fixed bottom-0 start-50 translate-middle-x p-3";
      toastBox = document.createElement("div");
      toastBox.setAttribute("role", "status");
      toastBox.setAttribute("aria-live", "polite");
      toastBox.innerHTML =
        '<div class="d-flex"><div class="toast-body"></div>' +
        `<button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="${translate("common.close")}"></button></div>`;
      container.append(toastBox);
      document.body.append(container);
    }
    toastBox.className = `toast align-items-center border-0 ${TOAST_COLOURS[kind] || TOAST_COLOURS.info}`;
    toastBox.querySelector(".toast-body").textContent = MiningCatI18n.message(message);
    toastBox.querySelector(".btn-close").classList.toggle("btn-close-white", kind !== "warning"); // Warnings use dark text on yellow.
    // A toast already up is shown again from the start, for the whole delay.
    bootstrap.Toast.getOrCreateInstance(toastBox, { delay: 3500 }).show();
  }

  // This follows a dictionary import (/api/dict/import/<job>) until it is done and returns the imported dictionary.
  // It calls `report(message, fraction)` at each step.
  async function followImport(job, report) {
    for (;;) {
      await new Promise((resolve) => setTimeout(resolve, 600));
      const res = await fetch(`/api/dict/import/${job}`);
      const status = await res.json().catch(() => ({}));
      if (!res.ok)
        throw Object.assign(
          new Error(MiningCatI18n.message(status.error) || translate("ui.request_failed", { status: res.status })),
          {
            title: translate("common.error"),
          },
        );
      if (status.error)
        throw Object.assign(new Error(MiningCatI18n.message(status.error)), { title: translate("ui.import_failed") });
      report(MiningCatI18n.message(status.message), status.progress);
      if (status.done) return status.dictionary;
    }
  }

  // "12,345 terms" (or characters, stroke orders, or frequencies) of a dictionary imported.
  function importedCount(data) {
    const [count, unitKey] = data.term_count
      ? [data.term_count, "ui.terms"]
      : data.kanji_count
        ? [data.kanji_count, "ui.characters"]
        : data.stroke_count
          ? [data.stroke_count, "ui.stroke_orders"]
          : [data.meta_count, "ui.frequencies"];
    return `${count.toLocaleString(UI_LOCALE)} ${translate(unitKey)}`;
  }

  // Icons are decorative: the text next to them says the same thing to screen readers.
  function icon(name, classes = "") {
    const element = document.createElement("i");
    element.className = `bi bi-${name}${classes ? ` ${classes}` : ""}`;
    element.setAttribute("aria-hidden", "true");
    return element;
  }

  // This section handles the popups of the achievements unlocked (application/achievements.py), stacked in a corner.
  // A page asks for new ones when it opens, comes back in view, and every half minute while it is seen.
  const ACHIEVEMENT_CHECK_MS = 30_000;
  const ACHIEVEMENT_POPUP_MS = 9000;
  let achievementStack = null;
  // The popups not closed yet: the server gives each tier once, so they follow the user to the next page of the tab.
  const ACHIEVEMENT_QUEUE = "mc-achievement-queue";
  let checking = false;

  function achievementPopup(item) {
    if (!achievementStack) {
      achievementStack = document.createElement("div");
      achievementStack.className = "toast-container position-fixed top-0 end-0 p-3 mc-achievements";
      achievementStack.setAttribute("aria-live", "polite");
      document.body.append(achievementStack);
    }
    const box = document.createElement("div");
    box.dataset.mcItem = JSON.stringify(item);
    box.className = "toast show shadow mc-achievement"; // Shown at once, as the edge of the pile.
    box.dataset.mcTier = item.tier_name || "single";
    box.setAttribute("role", "status");
    const link = document.createElement("a");
    link.className = "toast-body d-flex flex-grow-1 align-items-center gap-3 text-reset text-decoration-none";
    link.href = "/achievements/";
    // The medal, its points written small under it.
    const badge = document.createElement("div");
    badge.className = "mc-achievement-badge flex-shrink-0";
    const medal = document.createElement("span");
    medal.className = "mc-medal";
    medal.append(icon(item.icon || "trophy"));
    const points = document.createElement("small");
    points.className = "text-body-secondary";
    points.textContent = translate("ui.points_earned", { count: item.points, s: item.points === 1 ? "" : "s" });
    badge.append(medal, points);
    const text = document.createElement("div");
    text.className = "mc-achievement-text flex-grow-1";
    const kicker = document.createElement("div");
    kicker.className = "small text-body-secondary";
    kicker.textContent = translate("achievements.unlocked_popup");
    if (item.tier_name) {
      const tier = document.createElement("span");
      tier.className = "text-nowrap"; // "· Diamond" goes to the next line in one piece.
      tier.textContent = translate("ui.tier_name", { name: item.tier_name });
      kicker.append(" ", tier);
    }
    const title = document.createElement("div");
    title.className = "fw-semibold";
    title.textContent = item.title;
    const detail = document.createElement("div");
    detail.className = "small";
    detail.textContent = item.text;
    text.append(kicker, title, detail);
    const close = document.createElement("button");
    close.type = "button";
    close.className = "btn-close ms-2 flex-shrink-0";
    close.setAttribute("data-bs-dismiss", "toast");
    close.setAttribute("aria-label", translate("common.close"));
    link.append(badge, text);
    const row = document.createElement("div");
    row.className = "d-flex align-items-center pe-2";
    row.append(link, close);
    box.append(row);
    achievementStack.append(box);
    // The next one comes forward as this one starts to fade: it shows under it, not after it.
    box.addEventListener("hide.bs.toast", () => {
      box.classList.add("mc-leaving");
      box.style.zIndex = achievementStack.children.length + 1;
      layoutAchievements();
    });
    box.addEventListener("hidden.bs.toast", () => box.remove());
    layoutAchievements();
  }

  // The popups pile up one in front of the other, in the order unlocked, and only the front one counts down.
  // Once it is closed or its time is up, the next one comes forward and starts its own.
  function layoutAchievements() {
    if (!achievementStack) return;
    const boxes = [...achievementStack.children].filter((box) => !box.classList.contains("mc-leaving"));
    const promoted = boxes.length > 0 && boxes[0].classList.contains("mc-behind");
    sessionStorage.setItem(ACHIEVEMENT_QUEUE, JSON.stringify(boxes.map((box) => JSON.parse(box.dataset.mcItem))));
    const frontHeight = boxes.length > 0 ? boxes[0].offsetHeight : 0;
    boxes.forEach((box, depth) => {
      box.style.setProperty("--mc-depth", depth);
      box.style.zIndex = boxes.length - depth;
      box.classList.toggle("mc-behind", depth > 0);
      box.classList.toggle("mc-buried", depth > 2); // Two edges at most show under the front.
      box.style.height = depth > 0 ? `${frontHeight}px` : ""; // Only its edge shows under the front.
      box.inert = depth > 0;
    });
    if (boxes.length && !bootstrap.Toast.getInstance(boxes[0])) {
      // One coming forward is already in view: it starts its countdown without fading in again.
      boxes[0].classList.toggle("mc-promoted", promoted);
      boxes[0].addEventListener("shown.bs.toast", () => boxes[0].classList.remove("mc-promoted"), { once: true });
      bootstrap.Toast.getOrCreateInstance(boxes[0], { delay: ACHIEVEMENT_POPUP_MS }).show();
    }
  }

  async function checkAchievements() {
    if (document.documentElement.dataset.mcAchievements !== "on" || checking || document.hidden) return;
    checking = true;
    try {
      const res = await fetch("/api/achievements/new", { method: "POST", headers: { "X-MiningCat": "1" } });
      const data = await res.json().catch(() => ({}));
      for (const item of data.new || []) achievementPopup(item);
    } catch {
      // The server is away (restarting, updating): the next check asks again.
    } finally {
      checking = false;
    }
  }

  // The side menu shows the achievements' page only while the user has them on.
  function achievementsChosen(choice) {
    document.documentElement.dataset.mcAchievements = choice;
    const entry = document.getElementById("menu-achievements");
    if (entry) entry.hidden = choice !== "on";
    checkAchievements();
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (document.documentElement.dataset.mcAchievements === "on") {
      for (const item of JSON.parse(sessionStorage.getItem(ACHIEVEMENT_QUEUE) || "[]")) achievementPopup(item);
    }
    checkAchievements();
    setInterval(checkAchievements, ACHIEVEMENT_CHECK_MS);
    window.addEventListener("resize", layoutAchievements); // The front may wrap to another height.
  });
  document.addEventListener("visibilitychange", checkAchievements);

  return { dialog, showModal, hideModal, isModalOpen, toast, followImport, importedCount, icon, achievementsChosen };
})();
