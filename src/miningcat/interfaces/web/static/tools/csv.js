// The CSV to cards page makes a card for each row of a CSV file holding at least a word and its sentence.
// It fills each card as the card creator does (mining.js), with definitions, the word's recording, and the sentences voiced and translated.
// It runs in the browser, with the progress panel of the tools (job.js).
"use strict";

(() => {
  const { translate, $, study, api, pageError, showError } = MiningCatPage;
  const { toolState, dropzone, filePicker, setRunning, setSelected } = MiningCatTool;

  const CSV = {
    file: "", // This is the name of the CSV file.
    header: [],
    rows: [], // Each row is a list of cells.
    running: false,
    stop: false,
  };

  // The columns are guessed from the header, and the first match wins.
  const CSV_GUESSES = {
    word: /^(word|words|hanzi|kanji|expression|vocab\w*|term|mot|front|target)$/i,
    sentence: /(sentence|phrase|example|exemple|context)/i,
    reading: /(pinyin|zhuyin|bopomofo|reading|kana|furigana|jyutping|pronunciation|prononciation|lecture)/i,
    translation: /(translation|traduction|meaning)/i,
    notes: /^(notes?|comments?|remarks?)$/i,
    tag: /^(level|niveau|tags?|lesson|le[cç]on|chapter|chapitre|hsk|tocfl|band)$/i,
  };
  const CSV_CONCURRENCY = 3;

  // This follows RFC 4180, where quoted cells may hold the delimiter, line breaks and doubled quotes.
  // The delimiter is whichever of , ; and tab appears most often in the first line.
  function parseCsv(text) {
    text = text.replace(/^﻿/, "");
    const firstLine = text.slice(0, text.search(/\r?\n|$/)).replace(/"[^"]*"/g, "");
    const delimiter = [",", ";", "\t"].reduce(
      (best, delimiter) => (firstLine.split(delimiter).length > firstLine.split(best).length ? delimiter : best),
      ",",
    );
    const rows = [];
    let row = [],
      cell = "",
      quoted = false;
    for (let index = 0; index < text.length; index++) {
      const ch = text[index];
      if (quoted) {
        if (ch === '"' && text[index + 1] === '"') {
          cell += '"';
          index++;
        } else if (ch === '"') quoted = false;
        else cell += ch;
      } else if (ch === '"' && cell === "") {
        quoted = true;
      } else if (ch === delimiter) {
        row.push(cell);
        cell = "";
      } else if (ch === "\n" || ch === "\r") {
        if (ch === "\r" && text[index + 1] === "\n") index++;
        row.push(cell);
        cell = "";
        rows.push(row);
        row = [];
      } else {
        cell += ch;
      }
    }
    if (cell !== "" || row.length) {
      row.push(cell);
      rows.push(row);
    }
    return rows.filter((row) => row.some((cell) => cell.trim()));
  }

  function csvColumnSelect(id, optional) {
    const select = $(id);
    const options = CSV.header.map(
      (name, index) => new Option(name || translate("tools_csv.column_n", { n: index + 1 }), String(index)),
    );
    select.replaceChildren(...(optional ? [new Option(translate("tools_csv.no_column"), "")] : []), ...options);
    return select;
  }

  function csvColumn(id) {
    const value = $(id).value;
    return value === "" ? -1 : Number(value);
  }

  function guessColumn(kind, taken) {
    return CSV.header.findIndex((name, index) => !taken.has(index) && CSV_GUESSES[kind].test(name));
  }

  function renderCsvPreview() {
    const table = $("csv-preview");
    const columns = [
      [translate("tools_csv.col_word"), "csv-col-word"],
      [translate("tools_csv.col_reading"), "csv-col-reading"],
      [translate("tools_csv.col_sentence"), "csv-col-sentence"],
      [translate("tools_csv.col_translation"), "csv-col-translation"],
      [translate("tools_csv.notes"), "csv-col-notes"],
      [translate("tools_csv.col_tag"), "csv-col-tag"],
    ]
      .map(([label, id]) => [label, csvColumn(id)])
      .filter(([, index]) => index >= 0);
    const head = document.createElement("tr");
    for (const [label] of columns) head.append(Object.assign(document.createElement("th"), { textContent: label }));
    const body = CSV.rows.slice(0, 3).map((row) => {
      const tr = document.createElement("tr");
      for (const [, index] of columns)
        tr.append(Object.assign(document.createElement("td"), { textContent: row[index] || "" }));
      return tr;
    });
    table.replaceChildren(head, ...body);
    table.lang = study.tag;
  }

  async function selectCsv(fileList) {
    const file = fileList[0];
    if (!file) return;
    let rows;
    try {
      rows = parseCsv(await file.text());
    } catch (err) {
      showError(
        pageError(translate("tools_csv.title"), translate("tools_csv.file_cant_be_read", { error: err.message })),
      );
      return;
    }
    if (rows.length < 2) {
      showError(pageError(translate("tools_csv.title"), translate("tools_csv.first_row_names")));
      return;
    }
    CSV.file = file.name;
    CSV.header = rows[0].map((cell) => cell.trim());
    CSV.rows = rows.slice(1);
    $("csv-label").textContent = translate("tools_csv.file_rows", {
      name: file.name,
      count: CSV.rows.length.toLocaleString(UI_LOCALE),
      s: CSV.rows.length > 1 ? "s" : "",
    });
    setSelected($("csv-label"), true);
    $("csv-source").value = file.name.replace(/\.(csv|tsv|txt)$/i, "");

    const taken = new Set();
    for (const [kind, id, optional] of [
      ["word", "csv-col-word", false],
      ["sentence", "csv-col-sentence", false],
      ["reading", "csv-col-reading", true],
      ["translation", "csv-col-translation", true],
      ["notes", "csv-col-notes", true],
      ["tag", "csv-col-tag", true],
    ]) {
      const select = csvColumnSelect(id, optional);
      const guess = guessColumn(kind, taken);
      if (guess >= 0) {
        select.value = String(guess);
        taken.add(guess);
      } else if (!optional) select.value = String(CSV.header.findIndex((_, index) => !taken.has(index)));
    }
    $("csv-options").hidden = $("csv-preview-panel").hidden = $("csv-actions").hidden = false;
    $("csv-select").textContent = translate("common.change");
    renderCsvPreview();
    renderCsvActions();
  }

  function renderCsvActions() {
    const ready = CSV.rows.length > 0 && !toolState.running;
    $("csv-start").disabled = $("csv-later").disabled = !ready;
    $("csv-stop").hidden = !CSV.running;
    $("csv-stop").disabled = CSV.stop;
  }

  async function wire() {
    const language = study.id;
    dropzone("csv-drop", selectCsv);
    filePicker("csv-select", "csv-input", ".csv,.tsv,.txt,text/csv", selectCsv);
    for (const id of [
      "csv-col-word",
      "csv-col-sentence",
      "csv-col-reading",
      "csv-col-translation",
      "csv-col-notes",
      "csv-col-tag",
    ]) {
      $(id).addEventListener("change", renderCsvPreview);
    }
    $("csv-start").addEventListener("click", () => runCsv(true));
    $("csv-later").addEventListener("click", () => runCsv(false));
    $("csv-stop").addEventListener("click", () => {
      CSV.stop = true;
      renderCsvActions();
      MiningCatJob.setStatus(translate("tools_csv.stopping_after_cards"), 0);
    });

    const kinds = MiningCatMining.cardParts.definitionKinds(language);
    $("csv-definitions").replaceChildren(
      ...kinds.map(([key, label], index) => {
        const item = Object.assign(document.createElement("label"), { className: "form-check form-check-inline" });
        item.append(
          Object.assign(document.createElement("input"), {
            className: "form-check-input",
            type: "checkbox",
            value: key,
            checked: index === 0,
          }),
          Object.assign(document.createElement("span"), { className: "form-check-label", textContent: label }),
        );
        return item;
      }),
    );
    $("csv-readings-help").hidden = language !== "zh";

    try {
      const {
        voices,
        default: fallback,
        chosen,
      } = await api(`/api/tts/voices?language=${encodeURIComponent(language)}`);
      $("csv-voice").replaceChildren(
        ...voices.map((voice) => new Option(MiningCatI18n.message(voice.label), voice.id)),
      );
      $("csv-voice").value = chosen || fallback;
      if (!voices.length) {
        $("csv-voice-field").hidden = true;
        $("csv-word-audio").value = "online";
        $("csv-word-audio").querySelector('option[value="voice"]').remove();
        $("csv-sentence-audio").value = "";
        $("csv-sentence-audio").disabled = true;
      }
    } catch {
      // Without voices, the selects keep their defaults and generation errors are logged.
    }

    try {
      const { config } = await api("/api/anki/config");
      const setup = config.notes[language];
      $("csv-target").textContent =
        setup && setup.deck && setup.model
          ? translate("tools_csv.anki_target", { deck: setup.deck, model: setup.model })
          : translate("tools_csv.no_anki_setup");
    } catch {
      // The note is shown once Anki is set up.
    }
  }

  // This section handles making the cards.

  function escapeCsvHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }

  // This is the sentence with the word in bold at its first occurrence, like the card creator's.
  function sentenceHtml(sentence, word) {
    const at = word ? sentence.indexOf(word) : -1;
    if (at < 0) return escapeCsvHtml(sentence);
    return `${escapeCsvHtml(sentence.slice(0, at))}<b>${escapeCsvHtml(word)}</b>${escapeCsvHtml(sentence.slice(at + word.length))}`;
  }

  // This finds the dictionary entry written like the word, with the CSV's pronunciation when there is one.
  async function csvEntry(language, word, reading) {
    const data = await api("/api/dict/lookup", { language, text: word, reading });
    const same = data.entries.filter((entry) => entry.expression === word || entry.form === word);
    same.sort((left, right) => (right.reading_match || 0) - (left.reading_match || 0));
    return same[0] || null;
  }

  // The notes say when another voice read the text, for example when OmniVoice took over from a failing edge-tts.
  async function voiceAudio(language, text, voice, name, notes) {
    const audio = await api("/api/tts", { language, text, voice });
    if (audio.notice && !notes.includes(audio.notice)) notes.push(audio.notice);
    return { data: audio.data, name };
  }

  async function makeCsvCard(row, settings) {
    const { language, columns } = settings;
    const cell = (key) => (columns[key] >= 0 ? (row[columns[key]] || "").trim() : "");
    const word = cell("word"),
      sentence = cell("sentence"),
      csvReading = cell("reading");
    const parts = MiningCatMining.cardParts;
    const entry = await csvEntry(language, word, csvReading).catch(() => null);
    const notes = [];

    const definition =
      entry && settings.definitions.length ? parts.definitionHtml(entry, language, settings.definitions) : "";
    if (!entry) notes.push(translate("tools_csv.not_in_dictionaries"));
    const reading =
      csvReading || (entry && entry.reading !== entry.expression ? entry.display_reading || entry.reading : "");

    let translation = cell("translation");
    if (!translation && settings.translate && sentence) {
      translation =
        (await parts.translateSentence(language, sentence).catch((err) => {
          notes.push(translate("tools_csv.no_translation", { error: err.message }));
          return "";
        })) || "";
    }

    const media = {};
    if (settings.wordAudio === "online") {
      const sources = await parts
        .wordAudio({ expression: word, reading: entry ? entry.reading : csvReading }, language)
        .catch(() => []);
      if (sources.length) media.audio = { url: sources[0].url };
    }
    if (!media.audio && settings.wordAudio && settings.voice) {
      media.audio = await voiceAudio(language, word, settings.voice, "word.mp3", notes).catch((err) => {
        notes.push(translate("tools_csv.no_word_audio", { error: err.message }));
        return undefined;
      });
    }
    if (settings.sentenceAudio && settings.voice && sentence) {
      media.sentence_audio = await voiceAudio(language, sentence, settings.voice, "sentence.mp3", notes).catch(
        (err) => {
          notes.push(translate("tools_csv.no_sentence_audio", { error: err.message }));
          return undefined;
        },
      );
    }
    for (const key of Object.keys(media)) if (!media[key]) delete media[key];

    const tagValue = cell("tag").replace(/\s+/g, "_");
    const { card } = await api("/api/cards", {
      language,
      send: settings.send,
      tags: [settings.tags, tagValue].filter(Boolean).join(" "),
      key_reading: entry && entry.reading !== entry.expression ? entry.reading : "",
      fields: {
        word,
        reading,
        definition,
        sentence: sentenceHtml(sentence, word),
        sentence_translation: translation,
        notes: cell("notes"),
        source: settings.source,
        frequency: entry && entry.frequency_rank ? String(entry.frequency_rank) : "",
        pitch: entry && entry.pitch ? entry.pitch : "",
      },
      media,
    });
    return { card, notes };
  }

  // These are the rows to make cards of, and why the others are left out.
  async function csvPlan(settings) {
    const limit = parseInt($("csv-limit").value, 10);
    const rows = Number.isFinite(limit) && limit > 0 ? CSV.rows.slice(0, limit) : CSV.rows;
    const word = (row) => (row[settings.columns.word] || "").trim();
    const statuses = {};
    if (settings.skip) {
      const words = [...new Set(rows.map(word).filter(Boolean))];
      for (let index = 0; index < words.length; index += 20000) {
        Object.assign(
          statuses,
          (
            await api("/api/words/statuses", {
              language: settings.language,
              expressions: words.slice(index, index + 20000),
            })
          ).statuses,
        );
      }
    }
    const seen = new Set();
    return rows.map((row, index) => {
      const rowWord = word(row);
      const line = index + 2; // The header is line 1.
      if (!rowWord) return { line, row, skip: translate("tools_csv.skip_no_word") };
      if (!settings.skip) return { line, row };
      const key = `${rowWord}|${(row[settings.columns.reading] || "").trim()}`;
      if (seen.has(key)) return { line, row, skip: translate("tools_csv.skip_repeated") };
      seen.add(key);
      if (statuses[rowWord])
        return { line, row, skip: translate("tools_csv.skip_already", { status: statuses[rowWord] }) };
      return { line, row };
    });
  }

  async function runCsv(send) {
    const language = study.id;
    const columns = {
      word: csvColumn("csv-col-word"),
      sentence: csvColumn("csv-col-sentence"),
      reading: csvColumn("csv-col-reading"),
      translation: csvColumn("csv-col-translation"),
      notes: csvColumn("csv-col-notes"),
      tag: csvColumn("csv-col-tag"),
    };
    if (columns.word === columns.sentence) {
      showError(pageError(translate("tools_csv.title"), translate("tools_csv.choose_two_columns")));
      return;
    }
    const settings = {
      language,
      columns,
      send,
      definitions: [...$("csv-definitions").querySelectorAll("input:checked")].map((box) => box.value),
      wordAudio: $("csv-word-audio").value,
      sentenceAudio: $("csv-sentence-audio").value,
      voice: $("csv-voice").value,
      translate: $("csv-translate").checked,
      source: $("csv-source").value.trim(),
      tags: $("csv-tags").value.trim(),
      skip: $("csv-skip").checked,
    };

    CSV.running = true;
    CSV.stop = false;
    setRunning(true, "csv");
    MiningCatJob.clearLog();
    const counts = { sent: 0, pending: 0, exported: 0, failed: 0, errors: 0, skipped: 0 };
    try {
      MiningCatJob.setStatus(translate("tools_csv.reading_csv"), 0);
      const plan = await csvPlan(settings);
      const todo = plan.filter((entry) => !entry.skip);
      for (const skipped of plan.filter((entry) => entry.skip)) {
        counts.skipped++;
        MiningCatJob.appendLog(
          translate("tools_csv.log_skipped", {
            line: skipped.line,
            word: (skipped.row[columns.word] || "").trim(),
            reason: skipped.skip,
          }) + "\n",
        );
      }
      MiningCatJob.appendLog(
        translate("tools_csv.cards_to_make", {
          count: todo.length,
          s: todo.length === 1 ? "" : "s",
          file: CSV.file,
        }) + "\n",
      );

      let next = 0,
        done = 0,
        ankiWarned = false;
      const worker = async () => {
        while (next < todo.length && !CSV.stop) {
          const entry = todo[next++];
          const word = (entry.row[columns.word] || "").trim();
          try {
            const { card, notes } = await makeCsvCard(entry.row, settings);
            counts[card.status] = (counts[card.status] || 0) + 1;
            // That Anki is closed is said once, while another reason to wait (a recording not downloaded yet) is said on its card.
            const unreachable = card.status === "pending" && card.error && /reachable|Settings/.test(card.error);
            const state =
              {
                sent: translate("tools_csv.state_sent"),
                failed: translate("tools_csv.state_refused", { error: MiningCatI18n.message(card.error) }),
                pending:
                  send && card.error && !unreachable
                    ? translate("tools_csv.state_waiting", { error: MiningCatI18n.message(card.error) })
                    : translate("tools_csv.state_saved"),
              }[card.status] || card.status;
            MiningCatJob.appendLog(
              translate("tools_csv.log_card", {
                mark: card.status === "failed" ? "✗" : "✓",
                line: entry.line,
                word,
                state,
                notes: notes.length ? ` (${notes.join("; ")})` : "",
              }) + "\n",
            );
            if (send && unreachable && !ankiWarned) {
              ankiWarned = true;
              MiningCatJob.appendLog(
                `  ${MiningCatI18n.message(card.error)} ${translate("tools_csv.send_next_sync")}\n`,
              );
            }
          } catch (err) {
            counts.errors++;
            MiningCatJob.appendLog(
              translate("tools_csv.log_error", { line: entry.line, word, error: err.message }) + "\n",
            );
          }
          done++;
          MiningCatJob.setStatus(
            translate("tools_csv.progress_cards", { done, total: todo.length }),
            (done / Math.max(1, todo.length)) * 100,
          );
        }
      };
      await Promise.all(Array.from({ length: CSV_CONCURRENCY }, worker));

      const summary =
        [
          counts.sent && translate("tools_csv.summary_sent", { count: counts.sent, s: counts.sent === 1 ? "" : "s" }),
          counts.pending && translate("tools_csv.summary_pending", { count: counts.pending }),
          counts.failed &&
            translate("tools_csv.summary_failed", { count: counts.failed, s: counts.failed === 1 ? "" : "s" }),
          counts.errors &&
            translate("tools_csv.summary_errors", { count: counts.errors, s: counts.errors === 1 ? "" : "s" }),
          counts.skipped &&
            translate("tools_csv.summary_skipped", { count: counts.skipped, s: counts.skipped === 1 ? "" : "s" }),
        ]
          .filter(Boolean)
          .join(", ") || translate("tools_csv.no_card_made");
      const finalText = translate("tools_csv.final_status", {
        state: CSV.stop ? translate("tools_csv.stopped") : translate("ui.done"),
        summary,
      });
      MiningCatJob.setStatus(finalText, CSV.stop ? (done / Math.max(1, todo.length)) * 100 : 100);
      MiningCatJob.appendLog(`\n${finalText}\n`);
    } catch (err) {
      MiningCatJob.setStatus("", 0);
      showError(err);
    } finally {
      CSV.running = false;
      CSV.stop = false;
      setRunning(false);
      MiningCatSidebar.refreshCounts();
    }
  }

  MiningCatTool.open({ kind: "csv", wire, busy: renderCsvActions });
})();
