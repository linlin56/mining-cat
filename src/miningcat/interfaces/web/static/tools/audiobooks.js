// The Audiobooks page matches a book with its audio, transcribes audio, or has a book read by a voice.
"use strict";

(() => {
  const { translate, $, api, el, icon, showError, chosen } = MiningCatPage;
  const { toolState, accepted, chooseDialog, chosenFiles, common, dropzone, filePicker } = MiningCatTool;
  const { fillPrecision, fillSelect, openFolder, rememberFiles, setRunning, skippedFiles, speechReady, upload } =
    MiningCatTool;

  // These are the modes of the server (ConversionMode), with what each one makes and its button.
  const MODES = {
    Standard: { help: translate("tools_audiobooks.standard_help"), start: translate("tools_audiobooks.match_audio") },
    "Generate subtitles": {
      help: translate("tools_audiobooks.audio_written_down"),
      start: translate("tools_audiobooks.write_audio_down"),
    },
    "Generate audio": {
      help: translate("tools_audiobooks.generate_audio_help"),
      start: translate("tools_audiobooks.read_aloud"),
    },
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
              title: translate("common.remove"),
              "aria-label": translate("ui.remove_file", { name: file.name }),
              onclick: () => removeAudio(file),
            },
            icon("x-lg"),
          ),
        ),
      ),
    );
    $("audio-label").textContent = audio.length
      ? translate("tools_audiobooks.audio_files_count", { count: audio.length, s: audio.length === 1 ? "" : "s" })
      : translate("tools_audiobooks.no_audio_yet");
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
      Standard: translate("tools_audiobooks.standard_alignment"),
      "Generate subtitles": translate("tools_audiobooks.generate_subtitles_desc"),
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
      translate("ui.done"),
      readable ? translate("tools_audiobooks.audiobook_ready") : translate("tools_audiobooks.subtitles_ready"),
      [
        { label: translate("common.close"), value: "" },
        { label: translate("common.open_folder"), value: "folder", primary: !readable },
        ...(readable ? [{ label: translate("common.read_with_audio"), value: "reader", primary: true }] : []),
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
