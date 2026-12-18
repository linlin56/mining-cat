// The Audiobooks page matches a book with its audio, transcribes audio, or has a book read by a voice.
"use strict";

(() => {
  const { $, api, el, icon, showError, chosen } = MiningCatPage;
  const { toolState, accepted, chooseDialog, chosenFiles, common, dropzone, filePicker } = MiningCatTool;
  const { fillPrecision, fillSelect, openFolder, rememberFiles, setRunning, skippedFiles, speechReady, upload } =
    MiningCatTool;

  // These are the modes of the server (ConversionMode), with what each one makes and its button.
  const MODES = {
    Standard: { help: "The text of the book, with the timing of the narrator.", start: "Match the audio" },
    "Generate subtitles": {
      help: "The audio is written down by Whisper or Qwen3-ASR (less exact than with the book).",
      start: "Write the audio down",
    },
    "Generate audio": { help: "A voice reads the book, with matching subtitles.", start: "Read the book aloud" },
  };

  let audio = []; // Each entry is {path, name}.
  let doneBook = []; // These are the paths of the last job's book, which the form may no longer show.
  const mode = () => chosen("mode");
  const withBook = () => mode() !== "Generate subtitles";

  function renderMode() {
    $("mode-help").textContent = MODES[mode()].help;
    $("start").querySelector("span").textContent = MODES[mode()].start;
    $("precision-field").hidden = $("audio-field").hidden = mode() === "Generate audio";
    $("voice-field").hidden = mode() !== "Generate audio";
    $("book-field").hidden = $("book-side").hidden = !withBook();
    if (toolState.lang) fillPrecision();
  }

  function renderAudio() {
    $("audio-list").replaceChildren(
      ...audio.map((file) =>
        el(
          "li",
          {},
          el("span", { class: "text-truncate flex-grow-1", title: file.name, text: file.name }),
          el(
            "button",
            {
              type: "button",
              class: "btn btn-sm btn-link link-secondary p-0",
              title: "Remove",
              "aria-label": `Remove ${file.name}`,
              onclick: () => removeAudio(file),
            },
            icon("x-lg"),
          ),
        ),
      ),
    );
    $("audio-label").textContent = audio.length
      ? `${audio.length} audio file${audio.length === 1 ? "" : "s"}`
      : "No audio yet";
    MiningCatTool.setSelected($("audio-label"), audio.length > 0);
  }

  async function addAudio(fileList) {
    if (!fileList.length) return;
    try {
      const { files, rejected } = await upload("audio", fileList, $("audio-upload-status"));
      audio.push(...files.filter((file) => !audio.some((other) => other.path === file.path)));
      rememberFiles("audio", audio);
      renderAudio();
      skippedFiles(rejected);
    } catch (err) {
      showError(err);
    }
  }

  function removeAudio(file) {
    audio = audio.filter((other) => other !== file);
    rememberFiles("audio", audio);
    renderAudio();
    // The file leaves the list even when the server can't delete its copy.
    api("/api/discard", { path: file.path }).catch(() => {});
  }

  async function start() {
    const why = {
      Standard: "The book is aligned on its audio by Whisper.",
      "Generate subtitles": "The audio is transcribed by Whisper.",
    }[mode()];
    if (why && !(await speechReady(why))) return;
    try {
      setRunning(true, "audiobook");
      await api("/api/run/audiobook", {
        ...common(),
        mode: mode(),
        voice: $("voice").value,
        audio: audio.map((file) => file.path),
        ebook: MiningCatBook.paths(),
        chapters: MiningCatBook.chapters(),
      });
    } catch (err) {
      setRunning(false);
      showError(err);
    }
  }

  async function read() {
    try {
      const { id } = await api("/api/reader/from-output", { ebook: doneBook });
      location.href = `/reader/${id}`;
    } catch (err) {
      showError(err);
    }
  }

  // A book done can be read in the reader, with each sentence's audio at hand.
  async function done(event, replay) {
    doneBook = event.ebook;
    const readable = doneBook.length > 0;
    $("read-book").hidden = !readable;
    if (replay) return;
    const choice = await chooseDialog(
      "Done",
      readable
        ? "The audiobook is ready!\n\nRead the book in MiningCat's reader, with its audio? Click a word to hear its sentence, and get the sentence's audio on your cards."
        : "The subtitles of the audio are ready!",
      [
        { label: "Close", value: "" },
        { label: "Open the folder", value: "folder", primary: !readable },
        ...(readable ? [{ label: "Read with audio", value: "reader", primary: true }] : []),
      ],
    );
    if (choice === "folder") openFolder("final");
    if (choice === "reader") read();
  }

  MiningCatTool.open({
    kind: "audiobook",
    speech: true,
    aligning: () => mode() === "Standard",
    wire: (options) => {
      for (const input of document.querySelectorAll('input[name="mode"]')) input.addEventListener("change", renderMode);
      filePicker("audio-add", "audio-input", accepted(options.audio_extensions), addAudio);
      dropzone("audio-drop", addAudio);
      MiningCatBook.wire(options);
      $("start").addEventListener("click", start);
      $("read-book").addEventListener("click", read);
      renderMode();
    },
    language: () => fillSelect($("voice"), toolState.lang.voices, toolState.lang.default_voice),
    loaded: async ({ files }) => {
      audio = await chosenFiles("audio", files.audio);
      renderAudio();
      await MiningCatBook.restore(files.ebook);
    },
    busy: (busy) => {
      $("start").disabled = busy;
    },
    done,
  });
})();
