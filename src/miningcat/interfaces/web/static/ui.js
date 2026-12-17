// What the pages share on top of Bootstrap: a message dialog (a modal), toasts and icons.
"use strict";

// The language of the interface: its dates and numbers are written in it, whatever the browser's language.
const UI_LOCALE = "en";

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
            <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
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
  function dialog(title, message, buttons = [{ label: "OK", value: true, primary: true }]) {
    const answer = queue.then(
      () =>
        new Promise((resolve) => {
          const box = messageModal();
          const instance = bootstrap.Modal.getOrCreateInstance(box);
          let value = "";
          box.querySelector(".modal-title").textContent = title;
          box.querySelector(".modal-body p").textContent = message;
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
        '<button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button></div>';
      container.append(toastBox);
      document.body.append(container);
    }
    toastBox.className = `toast align-items-center border-0 ${TOAST_COLOURS[kind] || TOAST_COLOURS.info}`;
    toastBox.querySelector(".toast-body").textContent = message;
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
      if (!res.ok) throw Object.assign(new Error(status.error || `Request failed (${res.status})`), { title: "Error" });
      if (status.error) throw Object.assign(new Error(status.error), { title: "Import failed" });
      report(status.message, status.progress);
      if (status.done) return status.dictionary;
    }
  }

  // "12,345 terms" (or characters, stroke orders, or frequencies) of a dictionary imported.
  function importedCount(data) {
    const [count, unit] = data.term_count
      ? [data.term_count, "terms"]
      : data.kanji_count
        ? [data.kanji_count, "characters"]
        : data.stroke_count
          ? [data.stroke_count, "stroke orders"]
          : [data.meta_count, "frequencies"];
    return `${count.toLocaleString(UI_LOCALE)} ${unit}`;
  }

  // Icons are decorative: the text next to them says the same thing to screen readers.
  function icon(name, classes = "") {
    const element = document.createElement("i");
    element.className = `bi bi-${name}${classes ? ` ${classes}` : ""}`;
    element.setAttribute("aria-hidden", "true");
    return element;
  }

  return { dialog, showModal, hideModal, isModalOpen, toast, followImport, importedCount, icon };
})();
