// The MiningCat note type shows the readings written in brackets after their words above them.
// In 字[zi4], 日本[にほん], word[wɜːd] and 台語[Tâi-gí], the word is the run of Chinese characters before the bracket, else everything since the last space or punctuation mark.
// A space before a word in characters only separates it, as in Anki's furigana (今日は 日本[にほん]).
// Mandarin readings with tone numbers are shown in pinyin or zhuyin and coloured by tone, like Cantonese ones.
// Taiwanese Hokkien readings (Tâi-lô or POJ) are coloured by the tone their marks tell.
// When a word in characters has as many readings as characters, each character gets its own.
// A Japanese word's pitch accent follows a ";" in its first brackets (食[た;k2]べる, ここ[ここ;0]), and the word is coloured by its pattern.
(() => {
  "use strict";
  const OPTIONS = __OPTIONS__;

  const HAN = /[\p{Script=Han}々〆ヶ]/u;
  const NO_SPACE = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}々〆ヶー]/u;
  const WORD_END = /[\s\p{P}\p{S}]/u;
  const INSIDE_WORD = /['’\-‐·]/u; // These are the inner marks of words like l'école and peut-être.
  const BRACKETS = /\[([^[\]\n]*)\]/g;

  // This section handles pinyin (ported from MiningCat's zhuyin.py).

  const ZHUYIN = (() => {
    // biome-ignore format: a table, kept dense
    const initials = {
      b: "ㄅ", p: "ㄆ", m: "ㄇ", f: "ㄈ", d: "ㄉ", t: "ㄊ", n: "ㄋ", l: "ㄌ", g: "ㄍ", k: "ㄎ", h: "ㄏ", j: "ㄐ", q: "ㄑ",
      x: "ㄒ", zh: "ㄓ", ch: "ㄔ", sh: "ㄕ", r: "ㄖ", z: "ㄗ", c: "ㄘ", s: "ㄙ",
    };
    // biome-ignore format: a table, kept dense
    const finals = {
      a: "ㄚ", o: "ㄛ", e: "ㄜ", ai: "ㄞ", ei: "ㄟ", ao: "ㄠ", ou: "ㄡ", an: "ㄢ", en: "ㄣ", ang: "ㄤ", eng: "ㄥ",
      ong: "ㄨㄥ", i: "ㄧ", ia: "ㄧㄚ", ie: "ㄧㄝ", iao: "ㄧㄠ", iu: "ㄧㄡ", ian: "ㄧㄢ", in: "ㄧㄣ", iang: "ㄧㄤ",
      ing: "ㄧㄥ", iong: "ㄩㄥ", u: "ㄨ", ua: "ㄨㄚ", uo: "ㄨㄛ", uai: "ㄨㄞ", ui: "ㄨㄟ", uan: "ㄨㄢ", un: "ㄨㄣ",
      uang: "ㄨㄤ", "ü": "ㄩ", "üe": "ㄩㄝ",
    };
    const jqxFinals = { u: "ㄩ", ue: "ㄩㄝ", uan: "ㄩㄢ", un: "ㄩㄣ" }; // Pinyin writes ü as u after j, q and x.
    const combinations = {
      b: "a o ai ei ao an en ang eng i ie iao ian in ing u",
      p: "a o ai ei ao ou an en ang eng i ie iao ian in ing u",
      m: "a o e ai ei ao ou an en ang eng i ie iao iu ian in ing u",
      f: "a o ei ou an en ang eng u",
      d: "a e ai ei ao ou an en ang eng ong i ia ie iao iu ian ing u uo ui uan un",
      t: "a e ai ei ao ou an ang eng ong i ie iao ian ing u uo ui uan un",
      n: "a e ai ei ao ou an en ang eng ong i ie iao iu ian in iang ing u uo uan un ü üe",
      l: "a o e ai ei ao ou an ang eng ong i ia ie iao iu ian in iang ing u uo uan un ü üe",
      g: "a e ai ei ao ou an en ang eng ong u ua uo uai ui uan un uang",
      k: "a e ai ei ao ou an en ang eng ong u ua uo uai ui uan un uang",
      h: "a e ai ei ao ou an en ang eng ong u ua uo uai ui uan un uang",
      j: "i ia ie iao iu ian in iang ing iong u ue uan un",
      q: "i ia ie iao iu ian in iang ing iong u ue uan un",
      x: "i ia ie iao iu ian in iang ing iong u ue uan un",
      zh: "a e ai ei ao ou an en ang eng ong i u ua uo uai ui uan un uang",
      ch: "a e ai ao ou an en ang eng ong i u ua uo uai ui uan un uang",
      sh: "a e ai ei ao ou an en ang eng i u ua uo uai ui uan un uang",
      r: "e ao ou an en ang eng ong i u ua uo ui uan un",
      z: "a e ai ei ao ou an en ang eng ong i u uo ui uan un",
      c: "a e ai ao ou an en ang eng ong i u uo ui uan un",
      s: "a e ai ao ou an en ang eng ong i u uo ui uan un",
    };
    // biome-ignore format: a table, kept dense
    const table = new Map(Object.entries({
      a: "ㄚ", o: "ㄛ", e: "ㄜ", "ê": "ㄝ", ai: "ㄞ", ei: "ㄟ", ao: "ㄠ", ou: "ㄡ", an: "ㄢ", en: "ㄣ", ang: "ㄤ",
      eng: "ㄥ", er: "ㄦ", yi: "ㄧ", ya: "ㄧㄚ", yo: "ㄧㄛ", ye: "ㄧㄝ", yai: "ㄧㄞ", yao: "ㄧㄠ", you: "ㄧㄡ", yan: "ㄧㄢ",
      yin: "ㄧㄣ", yang: "ㄧㄤ", ying: "ㄧㄥ", yong: "ㄩㄥ", wu: "ㄨ", wa: "ㄨㄚ", wo: "ㄨㄛ", wai: "ㄨㄞ", wei: "ㄨㄟ",
      wan: "ㄨㄢ", wen: "ㄨㄣ", wang: "ㄨㄤ", weng: "ㄨㄥ", yu: "ㄩ", yue: "ㄩㄝ", yuan: "ㄩㄢ", yun: "ㄩㄣ",
      m: "ㄇ", n: "ㄋ", ng: "ㄫ", hm: "ㄏㄇ", hng: "ㄏㄫ",
    }));
    const syllabic = ["zh", "ch", "sh", "r", "z", "c", "s"]; // These initials form a syllable alone, as in zhi, chi, shi, ri, zi, ci and si.
    for (const [initial, list] of Object.entries(combinations)) {
      for (const final of list.split(" ")) {
        let zhuyin = initials[initial] + finals[final];
        if (final === "i" && syllabic.includes(initial)) zhuyin = initials[initial];
        else if ("jqx".includes(initial) && jqxFinals[final]) zhuyin = initials[initial] + jqxFinals[final];
        table.set(initial + final, zhuyin);
      }
    }
    return table;
  })();
  const ZHUYIN_TONES = ["", "", "ˊ", "ˇ", "ˋ"];
  const TONE_MARKS = ["", "̄", "́", "̌", "̀"]; // These are the combining macron, acute, caron and grave.

  function withUmlaut(letters) {
    return letters.replace(/u:|v/g, "ü").replace(/U:|V/g, "Ü");
  }

  // "zhong", 1 -> "ㄓㄨㄥ"; the neutral tone's dot before the syllable, an erhua's ㄦ after it. null if not pinyin.
  function zhuyin(letters, tone) {
    let syllable = withUmlaut(letters).toLowerCase();
    if (syllable === "r") return "ㄦ"; // The dictionaries write an erhua's 兒 apart, as in 這兒[zhe4 r5].
    let erhua = "";
    if (!ZHUYIN.has(syllable) && syllable.length > 1 && syllable.endsWith("r") && ZHUYIN.has(syllable.slice(0, -1))) {
      syllable = syllable.slice(0, -1);
      erhua = "ㄦ";
    }
    const spelled = ZHUYIN.get(syllable);
    if (!spelled) return null;
    return (tone === 5 ? `˙${spelled}` : spelled + (ZHUYIN_TONES[tone] || "")) + erhua;
  }

  // "zhong", 1 -> "zhōng": the mark on a or e, on the o of ou, else on the last vowel (liú, guǐ).
  function markedPinyin(letters, tone) {
    const syllable = withUmlaut(letters);
    if (!(tone >= 1 && tone <= 4)) return syllable;
    const lower = syllable.toLowerCase();
    let at = lower.search(/[ae]/);
    if (at < 0) at = lower.indexOf("ou");
    if (at < 0) {
      for (let index = lower.length - 1; index >= 0 && at < 0; index--) if ("iouü".includes(lower[index])) at = index;
    }
    if (at < 0) at = lower.search(/[mn]/); // Syllables like m, ng and hm carry the tone on a nasal.
    if (at < 0) return syllable;
    return (syllable.slice(0, at + 1) + TONE_MARKS[tone] + syllable.slice(at + 1)).normalize("NFC");
  }

  // This section handles readings.

  // The syllables of a reading are those with a tone number (ni3hao3, ni3 hao3, tai5-gi2), else its parts split on spaces or hyphens (Tâi-gí).
  function syllablesOf(reading) {
    const numbered = reading.match(/[^\s\d\-'’]+[1-6]/g);
    if (numbered && numbered.join("") === reading.replace(/[\s\-'’]+/g, "")) return { numbered: true, list: numbered };
    return { numbered: false, list: reading.split(/[\s\-‐]+/).filter(Boolean) };
  }

  // A syllable as shown: {text, tone}, tone the class coloring it ("" when it isn't colored).
  function shown(syllable, language) {
    const match = /^(.*?)([1-6])$/.exec(syllable);
    if (!match || !language) return { text: syllable, tone: "" };
    const tone = Number(match[2]);
    if (language === "zh") {
      const text = OPTIONS.readings.zh === "zhuyin" ? zhuyin(match[1], tone) : markedPinyin(match[1], tone);
      return { text: text || syllable, tone: `mc-tone${tone}` };
    }
    return { text: syllable, tone: `mc-tone${tone}` }; // Cantonese jyutping keeps its numbers.
  }

  // This section handles Taiwanese Hokkien.

  // The tones of Tâi-lô's and POJ's marks: 6 is rare (merged with 7 in Taiwan), 9 left uncolored.
  const TAIGI_MARKS = { "́": 2, "̀": 3, "̂": 5, "̌": 7, "̄": 7, "̍": 8 };

  // This splits a Tâi-lô or POJ reading (ta̍k-ke hó, tsioh-mn̄g--tsi̍t-ē) into the syllables as shown.
  // Syllables after a "--" in a word take the neutral tone, the others the tone of their mark.
  // Without a mark, a syllable ending in p, t, k or h is checked and takes tone 4, else tone 1.
  function taigiSyllables(reading) {
    return Array.from(reading.matchAll(/[^\s\-‐]+/g), (match) => {
      const syllable = match[0];
      if (/[-‐]{2}[^\s]*$/.test(reading.slice(0, match.index))) return { text: syllable, tone: "mc-nan-tone0" };
      const marks = syllable.normalize("NFD");
      const mark = Array.from(marks).find((character) => character in TAIGI_MARKS);
      if (!mark && /̋/.test(marks)) return { text: syllable, tone: "" };
      const letters = marks.replace(/[^a-z]/gi, ""); // The marks are removed, along with the dot of POJ's o͘ and the ⁿ.
      const tone = mark ? TAIGI_MARKS[mark] : /[ptkh]$/i.test(letters) ? 4 : 1;
      return { text: syllable, tone: letters ? `mc-nan-tone${tone}` : "" };
    });
  }

  // This section handles the Japanese pitch accent.

  // This reads the accent after a reading's ";", its downstep position (0 means no drop), with a k for a verb or an i-adjective that drops (kifuku).
  // It returns null when there is no accent.
  function pitchOf(mark) {
    const match = /^(k?)(\d+)$/i.exec(mark.trim());
    return match ? { position: Number(match[2]), conjugated: match[1] !== "" } : null;
  }

  // Morae of a kana reading: small kana belong to the previous one (きょう = きょ + う).
  function morae(kana) {
    const out = [];
    for (const ch of kana) {
      if (/[ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ]/.test(ch) && out.length) out[out.length - 1] += ch;
      else out.push(ch);
    }
    return out;
  }

  // The pattern is heiban (no drop), atamadaka (drop after the first mora), nakadaka (inside the word), odaka (after the last mora) or kifuku.
  // It is "" when the position does not fit the reading.
  function pitchPattern(reading, { position, conjugated }) {
    const count = morae(reading).length;
    if (count && position > count) return "";
    if (position === 0) return "heiban";
    if (conjugated) return "kifuku";
    if (position === 1) return "atamadaka";
    return position === count ? "odaka" : "nakadaka";
  }

  // The reading of a pitched word: its rubies' readings and its kana (お姉[ねえ]さん: おねえさん).
  function readingOf(node) {
    if (node.nodeType === Node.TEXT_NODE) return node.nodeValue;
    if (node.nodeName === "RUBY") return node.querySelector("rt").textContent;
    return Array.from(node.childNodes, readingOf).join("");
  }

  // The reading with its high morae overlined and ꜜ at the drop: たべꜜる.
  function pitchGraph(reading, { position }) {
    const graph = document.createElement("span");
    graph.className = "mc-pitch-graph";
    morae(reading).forEach((mora, index) => {
      const ordinal = index + 1;
      const part = document.createElement("span");
      const high = position === 0 ? ordinal > 1 : position === 1 ? ordinal === 1 : ordinal > 1 && ordinal <= position;
      part.className = high ? "mc-high" : "mc-low";
      part.textContent = mora;
      graph.appendChild(part);
      if (ordinal === position) graph.appendChild(document.createTextNode("ꜜ"));
    });
    return graph;
  }

  // Colors the pitched words of an element by their pattern; on the back, the word's graph follows it.
  function pitchAccents(elem) {
    elem.querySelectorAll(".mc-pitched").forEach((word) => {
      const pitch = pitchOf(word.dataset.mcPitch);
      const reading = readingOf(word).trim();
      const pattern = pitchPattern(reading, pitch);
      if (!pattern) return; // A position past the reading's last mora has no true pattern to show.
      word.title = `${pattern} [${pitch.position}]`;
      if (OPTIONS.toneColors) word.classList.add(`mc-pitch-${pattern}`);
      if (elem.matches(".mc-back .mc-word-field")) {
        const graph = pitchGraph(reading, pitch);
        if (OPTIONS.toneColors) graph.classList.add(`mc-pitch-${pattern}`);
        elem.after(graph);
      }
    });
  }

  function rubyOf(base, reading, tone) {
    const ruby = document.createElement("ruby");
    ruby.appendChild(document.createTextNode(base));
    const rt = document.createElement("rt");
    if (/\p{M}/u.test(reading)) {
      // Chromium (Anki desktop) spreads a ruby text over its base and draws combining marks apart from their letters (m̄ as m¯).
      // In a block of its own, the reading is not spread.
      const marked = document.createElement("span");
      marked.className = "mc-marked";
      marked.textContent = reading;
      rt.appendChild(marked);
    } else {
      rt.textContent = reading;
    }
    ruby.appendChild(rt);
    if (tone && OPTIONS.toneColors) ruby.classList.add(tone);
    return ruby;
  }

  // This returns [character, index of its syllable] when each character has a syllable, else null.
  // In a Mandarin erhua (一點兒[yi4 dianr3]), the 兒 has no syllable because its r is in the syllable before it.
  function pairs(chars, syllables, language) {
    const out = [];
    let syllableIndex = 0;
    for (const character of chars) {
      const erhua =
        language === "zh" &&
        "兒儿".includes(character) &&
        syllableIndex > 0 &&
        /[^e]r\d$/i.test(syllables[syllableIndex - 1]);
      if (erhua && chars.length - out.length > syllables.length - syllableIndex) {
        out.push([character, null]);
      } else {
        if (syllableIndex >= syllables.length) return null;
        out.push([character, syllableIndex++]);
      }
    }
    return syllableIndex === syllables.length ? out : null;
  }

  // A word with its reading above it. `lang`: the card's language (the Language field), "" when unknown.
  function wordWithReading(base, reading, lang) {
    const word = document.createElement("span");
    word.className = "mc-word";
    const chars = Array.from(base);
    const inCharacters = chars.every((character) => HAN.test(character));
    const { numbered, list } = syllablesOf(reading);
    let language = "";
    if (numbered && (lang === "zh" || lang === "yue")) language = lang;
    else if (numbered && !lang && inCharacters && list.every((syllable) => Number(syllable.slice(-1)) <= 5))
      language = "zh"; // Another note type's 字[zi4] is Mandarin.
    const syllables =
      !numbered && lang === "nan" ? taigiSyllables(reading) : list.map((syllable) => shown(syllable, language));
    const paired = inCharacters && pairs(chars, list, language);
    if (paired) {
      paired.forEach(([character, index]) => {
        word.appendChild(
          index === null
            ? document.createTextNode(character)
            : rubyOf(character, syllables[index].text, syllables[index].tone),
        );
      });
    } else {
      const joined = numbered
        ? syllables
            .map((syllable) => syllable.text)
            .join(OPTIONS.readings.zh === "zhuyin" && language === "zh" ? "" : " ")
        : reading;
      word.appendChild(rubyOf(base, joined, ""));
    }
    return word;
  }

  // Replaces the bracketed readings of a text node with the words and their readings.
  function annotateText(node, lang) {
    const text = node.nodeValue;
    const out = document.createDocumentFragment();
    // A word with a pitch accent collects its parts (食, べる; 取, り, 扱, い) until a space or a punctuation mark.
    let pitched = null;
    const put = (plain) => {
      let rest = plain;
      if (pitched) {
        const chars = Array.from(rest);
        const end = chars.findIndex((character) => WORD_END.test(character));
        const inside = end < 0 ? rest : chars.slice(0, end).join("");
        if (inside) pitched.appendChild(document.createTextNode(inside));
        if (end < 0) return;
        pitched = null;
        rest = chars.slice(end).join("");
      }
      if (rest) out.appendChild(document.createTextNode(rest));
    };
    let pos = 0;
    for (const match of text.matchAll(BRACKETS)) {
      // In 漢字[かんじ;h], what follows the ";" is not the reading but the pitch accent when it is a number.
      const [written, mark = ""] = match[1].split(";");
      const reading = written.trim();
      const pitch = lang === "ja" || !lang ? pitchOf(mark) : null;
      const before = Array.from(text.slice(pos, match.index));
      let start = before.length;
      if (start && HAN.test(before[start - 1])) {
        while (start && HAN.test(before[start - 1])) start--;
      } else {
        while (start && (!WORD_END.test(before[start - 1]) || INSIDE_WORD.test(before[start - 1]))) start--;
      }
      if (start === before.length || /^\d*$/.test(reading)) continue; // Skip it when no word comes before it or when it is a note call like [1].
      let lead = before.slice(0, start).join("");
      const spaced = lead.endsWith(" ");
      if (NO_SPACE.test(before[start]) && spaced) lead = lead.slice(0, -1);
      const base = before.slice(start).join("");
      let word;
      if (pitch && reading === base) {
        word = document.createElement("span"); // A word in kana like ここ[ここ;0] shows only its accent.
        word.className = "mc-word";
        word.textContent = base;
      } else {
        word = wordWithReading(base, reading, lang);
      }
      if (pitch) {
        // The kana before the first kanji belong to the word too (お姉[ねえ;0]さん).
        const kana = /[\p{Script=Hiragana}\p{Script=Katakana}ー]+$/u.exec(lead);
        put(kana ? lead.slice(0, kana.index) : lead);
        pitched = document.createElement("span");
        pitched.className = "mc-pitched";
        pitched.dataset.mcPitch = mark.trim();
        if (kana) pitched.appendChild(document.createTextNode(kana[0]));
        out.appendChild(pitched);
      } else {
        put(lead);
        if (spaced) pitched = null; // In 今日[きょう;1]は 日本[にほん], the space ends the word even though it is not shown.
      }
      (pitched || out).appendChild(word);
      pos = match.index + match[0].length;
    }
    if (pos === 0) return;
    put(text.slice(pos));
    node.parentNode.replaceChild(out, node);
  }

  function languageOf(elem) {
    const tagged = elem.closest("[lang]");
    return tagged ? tagged.lang.trim().toLowerCase().split("-")[0] : "";
  }

  function annotate(elem) {
    if (elem.dataset.mcDone) return; // Anki may run the script again on the same card.
    elem.dataset.mcDone = "1";
    const lang = languageOf(elem);
    const walker = document.createTreeWalker(elem, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (node.nodeValue.includes("[") && !node.parentNode.closest("ruby, script, style")) nodes.push(node);
    }
    nodes.forEach((node) => {
      annotateText(node, lang);
    });
    pitchAccents(elem);
  }

  document.querySelectorAll(".mc-card .mc-readings").forEach(annotate);

  // A word in characters without readings in brackets: its Reading field above it.
  document.querySelectorAll(".mc-card .mc-word-field").forEach((field) => {
    const reading = field.parentNode.querySelector(".mc-reading");
    const word = field.textContent.trim();
    if (!reading || field.querySelector("ruby") || !word) return;
    const text = reading.textContent.trim();
    if (!text || text === word || !Array.from(word).every((character) => NO_SPACE.test(character))) return;
    field.textContent = "";
    field.appendChild(wordWithReading(word, text, languageOf(field)));
    reading.hidden = true;
  });

  // On the front, a reading is a hint above the word and out of the line, since hidden readings would spread the characters apart.
  // A tap shows it, and so does hovering with a mouse.
  document.querySelectorAll(".mc-front .mc-word").forEach((word) => {
    const hint = document.createElement("span");
    hint.className = "mc-hint";
    word.querySelectorAll("ruby").forEach((ruby) => {
      const part = document.createElement("span");
      part.className = ruby.className;
      part.textContent = ruby.querySelector("rt").textContent;
      hint.appendChild(part);
    });
    word.appendChild(hint);
    word.addEventListener("click", () => word.classList.toggle("mc-shown"));
  });

  // This section handles copy.

  const COPY_ICON =
    '<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="12" height="12" rx="2"/>' +
    '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';
  const DONE_ICON =
    '<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>';

  // The words of a sentence as written, without their readings.
  function plainText(elem) {
    const copy = elem.cloneNode(true);
    copy.querySelectorAll("rt, rp, .mc-hint, .mc-copy").forEach((node) => {
      node.remove();
    });
    return copy.textContent.replace(/\s+/g, " ").trim();
  }

  // The selection is copied first, while the click still allows it, because Anki desktop never answers the clipboard permission request.
  function copyText(text) {
    if (copyWithSelection(text)) return Promise.resolve();
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return Promise.reject(new Error("no clipboard"));
  }

  function copyWithSelection(text) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      return document.execCommand("copy");
    } catch {
      return false;
    } finally {
      area.remove();
    }
  }

  // A button copying the text of `elem`, put by `place`. On the back only: the front is to be read.
  function addCopyButton(elem, place) {
    if (elem.dataset.mcCopy) return; // Anki may run the script again on the same card.
    elem.dataset.mcCopy = "1";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "mc-copy";
    button.title = "Copy";
    button.innerHTML = COPY_ICON;
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      button.blur(); // Without the blur, Space or Enter would press the button again instead of showing the answer.
      copyText(plainText(elem)).then(() => {
        button.innerHTML = DONE_ICON;
        setTimeout(() => {
          button.innerHTML = COPY_ICON;
        }, 1200);
      });
    });
    place(button);
  }

  document.querySelectorAll(".mc-back .mc-sentence").forEach((sentence) => {
    addCopyButton(sentence, (button) => sentence.appendChild(button));
  });
  document.querySelectorAll(".mc-back .mc-word-field").forEach((word) => {
    // The button goes after the word's pitch accent graph when it has one.
    addCopyButton(word, (button) => {
      let last = word;
      while (last.nextElementSibling && last.nextElementSibling.classList.contains("mc-pitch-graph")) {
        last = last.nextElementSibling;
      }
      last.after(button);
    });
  });
})();
