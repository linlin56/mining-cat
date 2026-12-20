// This handles the book of a tool and its chapters (templates/tools/book.html and chapters.html), from an EPUB or from TXT files.
"use strict";

window.MiningCatBook = (() => {
  const { translate, $, api, el, dialog, showError } = MiningCatPage;
  const { accepted, chosenFiles, dropzone, filePicker, rememberFiles, setSelected, skippedFiles, upload } =
    MiningCatTool;

  let files = []; // Each entry is {path, name}.
  let chapters = []; // Each entry is {index, title}.
  let selected = new Set();
  let loading = false;
  let changed = () => {};

  function renderCount() {
    $("chapter-count").textContent = loading
      ? translate("tools_book.reading_book")
      : translate("tools_book.chapters_selected", {
          selected: selected.size,
          total: chapters.length,
          st: chapters.length === 1 ? "" : "s",
          ss: selected.size === 1 ? "" : "s",
        });
    changed();
  }

  function chapterRow(chapter) {
    const box = el("input", {
      type: "checkbox",
      class: "form-check-input flex-shrink-0 m-0",
      checked: selected.has(chapter.index),
      onchange: (event) => {
        if (event.target.checked) selected.add(chapter.index);
        else selected.delete(chapter.index);
        renderCount();
      },
    });
    const number = el("span", {
      class: "text-body-secondary small flex-shrink-0",
      text: String(chapter.index + 1),
    });
    return el(
      "label",
      { class: "mc-chapter" },
      box,
      number,
      el("span", { class: "text-truncate", title: chapter.title, text: chapter.title }),
    );
  }

  function render() {
    const label = $("ebook-label");
    label.textContent = !files.length
      ? translate("tools_book.no_book_yet")
      : files.length === 1
        ? files[0].name
        : translate("tools_book.txt_files_selected", { count: files.length, s: files.length === 1 ? "" : "s" });
    label.title = files.map((file) => file.name).join("\n");
    setSelected(label, files.length > 0);
    $("ebook-select").textContent = files.length ? translate("common.change") : translate("tools_shared.choose");
    $("chapter-list").replaceChildren(...(loading ? [] : chapters.map(chapterRow)));
    $("chapters-panel").hidden = !loading && !chapters.length;
    renderCount();
  }

  async function load(list) {
    files = list;
    chapters = [];
    selected = new Set();
    loading = files.length > 0;
    render();
    if (!files.length) return;
    try {
      const data = await api("/api/chapters", { files: files.map((file) => file.path) });
      files = data.files;
      chapters = data.chapters;
      selected = new Set(chapters.map((chapter) => chapter.index));
      if (data.error) dialog(translate("tools_book.could_not_read"), data.error);
    } catch (err) {
      showError(err);
    } finally {
      loading = false;
      render();
    }
  }

  // Picking a new book replaces the previous selection.
  async function select(fileList) {
    if (!fileList.length) return;
    try {
      const { files: added, rejected } = await upload("ebook", fileList, $("ebook-upload-status"));
      skippedFiles(rejected);
      if (!added.length) return;
      for (const old of files.filter((file) => !added.some((other) => other.path === file.path)))
        api("/api/discard", { path: old.path }).catch(() => {});
      rememberFiles("ebook", added);
      await load(added);
    } catch (err) {
      showError(err);
    }
  }

  // The book chosen on a tool comes back on the others, else the one already in sources/.
  const restore = async (fallback) => load(await chosenFiles("ebook", fallback));

  function selectAll(all) {
    selected = new Set(all ? chapters.map((chapter) => chapter.index) : []);
    render();
  }

  function wire(options, onChange = () => {}) {
    changed = onChange;
    filePicker("ebook-select", "ebook-input", accepted(options.ebook_extensions), select);
    dropzone("ebook-drop", select);
    $("chapters-all").addEventListener("click", () => selectAll(true));
    $("chapters-none").addEventListener("click", () => selectAll(false));
  }

  return {
    restore,
    wire,
    paths: () => files.map((file) => file.path),
    chapters: () => [...selected],
  };
})();
