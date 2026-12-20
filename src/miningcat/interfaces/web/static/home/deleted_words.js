// After a sync, the words whose Anki note was deleted lost their status, and the user says which ones they know.
"use strict";

window.MiningCatDeletedWords = (() => {
  const { $, translate, api, showError } = MiningCatHome;
  let onSaved = () => {};

  // The status words are the ones of the words page (common.*), kept here so a server status stays readable.
  const STATUS_KEYS = {
    new: "common.new",
    learning: "common.learning",
    known: "common.known",
    ignored: "common.ignored",
  };
  const statusWord = (status) => (STATUS_KEYS[status] ? translate(STATUS_KEYS[status]) : status);

  // This asks which of the words that lost their status the user knows.
  async function ask() {
    if (MiningCatUI.isModalOpen()) return; // During the guided setup, the question waits for next time.
    let words;
    try {
      ({ words } = await api(`/api/anki/deleted-words?language=${encodeURIComponent(MiningCatHome.study.id)}`));
    } catch {
      return;
    }
    if (!words.length) return;
    $("deleted-all").checked = false;
    $("deleted-list").replaceChildren(
      ...words.map((listedWord) => {
        const item = Object.assign(document.createElement("label"), {
          className: "list-group-item d-flex align-items-center gap-3",
        });
        const box = Object.assign(document.createElement("input"), {
          type: "checkbox",
          className: "form-check-input m-0 flex-shrink-0",
          value: listedWord.id,
        });
        const word = Object.assign(document.createElement("span"), {
          className: "fs-5",
          lang: MiningCatHome.study.tag,
          textContent: listedWord.expression,
        });
        const detail = Object.assign(document.createElement("span"), {
          className: "small text-body-secondary flex-grow-1",
          textContent: [
            listedWord.reading,
            translate("home_deleted_words.was_status", { status: statusWord(listedWord.status) }),
          ]
            .filter(Boolean)
            .join(" · "),
        });
        item.append(box, word, detail);
        return item;
      }),
    );
    MiningCatUI.showModal($("deleted-modal"));
  }

  async function save() {
    const boxes = [...$("deleted-list").querySelectorAll("input")];
    const shown = boxes.map((box) => box.value),
      known = boxes.filter((box) => box.checked).map((box) => box.value);
    try {
      await api("/api/anki/deleted-words", { language: MiningCatHome.study.id, shown, known });
      MiningCatUI.hideModal($("deleted-modal"));
      onSaved();
    } catch (err) {
      showError(err);
    }
  }

  // `saved` is called once the user's answer is kept, since the known words changed.
  function init(saved) {
    onSaved = saved;
    $("deleted-save").addEventListener("click", save);
    $("deleted-all").addEventListener("change", (event) => {
      for (const box of $("deleted-list").querySelectorAll("input")) box.checked = event.target.checked;
    });
  }

  return { init, ask };
})();
