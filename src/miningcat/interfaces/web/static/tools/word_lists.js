// The Word lists page saves the words, or the characters, of a book or of the last video as a list.
"use strict";

(() => {
  const { translate, $, api, dialog, showError, chosen } = MiningCatPage;
  const { toolState, openFolder, setSelected } = MiningCatTool;

  let subtitles = null; // This is the path of the last video's subtitles.
  let working = false;
  const fromBook = () => chosen("list-source") === "book";

  function render() {
    $("book-field").hidden = $("book-side").hidden = !fromBook();
    $("video-field").hidden = fromBook();
    $("video-label").textContent = subtitles
      ? subtitles.split(/[\\/]/).pop()
      : translate("tools_word_lists.no_video_yet");
    setSelected($("video-label"), Boolean(subtitles));
    const ready = fromBook() ? MiningCatBook.chapters().length > 0 : Boolean(subtitles);
    $("word-list").disabled = !ready || working;
    $("character-list").hidden = !toolState.lang?.char_list;
    $("character-list").disabled = !ready || working;
  }

  async function make(kind) {
    working = true;
    render();
    try {
      const { message } = await api("/api/frequency", {
        kind,
        source: fromBook() ? "book" : "video",
        language: toolState.lang.id,
        ...(fromBook() ? { ebook: MiningCatBook.paths(), chapters: MiningCatBook.chapters() } : {}),
      });
      const open = await dialog(translate("ui.done"), message, [
        { label: translate("common.close"), value: false },
        { label: translate("common.open_folder"), value: true, primary: true },
      ]);
      if (open) openFolder("frequency");
    } catch (err) {
      showError(err);
    } finally {
      working = false;
      render();
    }
  }

  MiningCatTool.open({
    unlocked: true, // A list can be made while a job runs.
    wire: (options) => {
      for (const input of document.querySelectorAll('input[name="list-source"]'))
        input.addEventListener("change", render);
      MiningCatBook.wire(options, render);
      $("word-list").addEventListener("click", () => make("word"));
      $("character-list").addEventListener("click", () => make("char"));
      render();
    },
    language: render,
    loaded: ({ job, files }) => {
      subtitles = job.last_video_srt;
      render();
      return MiningCatBook.restore(files.ebook);
    },
  });
})();
