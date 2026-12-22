// This cuts a text into sentences, for the popup, the card creator and the reader's voice.
// It cuts where domain/text/sentences.py does, so that the sentences voiced ahead of time are the ones the reader asks for.
"use strict";

window.MiningCatSentences = (() => {
  // A sentence ends at a line break, or at final punctuation with its closing quotes.
  // A period only counts before a space or the end, so 3.5 is not cut.
  const SENTENCE_BREAK = /(?:[。！？!?…]+|\.+(?=\s|$))[」』）)】〉》”’"']*|\n/g;
  // These abbreviations come before a name or another word, so their period never ends a sentence.
  const ABBREVIATIONS = new Set(
    `M Mr Mrs Ms Dr Prof Mt Lt Sgt Capt Rev Hon Gov MM Mgr Mlle Mme Sr Sra Srta Dra Sig Dott Avv Hr
    Hrn Fr bzw vgl evtl ggf inkl zzgl vs cf dhr mevr bijv dr ul św np tzw tzv např
    ул вул ім ThS TS TP`.split(/\s+/),
  );
  // These can end a sentence, so what follows tells: a small letter goes on with the same sentence.
  const FINAL_ABBREVIATIONS = new Set(
    "etc usw prof approx U.S U.K U.N E.U D.C L.A N.Y Jr Inc Ltd Co Corp al ecc enz itd itp atd apod a.m p.m т.д т.п др пр".split(
      " ",
    ),
  );
  // These are ordinary words too, or end a sentence, except before a number.
  const NUMBER_ABBREVIATIONS = new Set(
    `ca No Nos no nos Nr nr vol Vol chap Chap ch Ch p pp art Art fig Fig cap Cap pág págs str núm núms
    S Abb Bd`.split(/\s+/),
  );

  // The word before a period comes after its opening quotes and brackets, and an apostrophe inside it is a part of it.
  const LAST_WORD = /(?:^|\s)[«“‘"'([¿¡„「『（]*(\S*)$/;
  const CHARS_BEFORE = 40;
  const ELLIPSIS = /^(?:…+|\.{2,})[」』）)】〉》”’"']*$/;
  // Initials and abbreviations of several parts are spaced or not, as in "J. K", "z.B" or "p. ex".
  const PARTS = /(?:^|[\s«“‘"'([])((?:[A-Za-zА-ЯЁІЇЄҐа-яёіїєґ]\.[^\S\n]?)+(?:[A-Za-zА-ЯЁІЇЄҐа-яёіїєґ]|ex|Chr))$/;
  // This is the next part of one of them, as in "z. B." or "p. ex.".
  const NEXT_PART = /[^\S\n]*(?:[A-Za-zА-ЯЁІЇЄҐа-яёіїєґ]|ex|Chr)\./y;
  const WORD_BEFORE = /(\S+)[^\S\n]+\S+$/;
  const NEXT_CHARACTER = /[^\S\n]*(\S)/uy;

  // The sentence goes on after the period or the ellipsis of "Mr. Smith", "z. B." or "Well... maybe".
  function goesOn(text, start, mark) {
    NEXT_CHARACTER.lastIndex = start + mark.length;
    const following = NEXT_CHARACTER.exec(text);
    if (!following) return false;
    const smallLetter = /^\p{Ll}$/u.test(following[1]);
    if (ELLIPSIS.test(mark)) return smallLetter;
    if (mark !== ".") return false;
    const before = text.slice(Math.max(0, start - CHARS_BEFORE), start);
    const parts = before.match(PARTS);
    const word = parts ? parts[1].replace(/\s/g, "") : before.match(LAST_WORD)[1];
    if (ABBREVIATIONS.has(word)) return true;
    if (NUMBER_ABBREVIATIONS.has(word) && /^[0-9]$/.test(following[1])) return true;
    if (FINAL_ABBREVIATIONS.has(word)) return smallLetter;
    if (parts || isInitial(before, word)) return true;
    NEXT_PART.lastIndex = start + 1;
    return word.length === 1 && NEXT_PART.test(text);
  }

  // This tells "St" before a saint's name, and the initial of a name.
  // A letter alone also ends sentences ("plan B.", "il y en a."), so an initial starts the text or follows a capital.
  function isInitial(before, word) {
    const previous = before.match(WORD_BEFORE);
    const afterCapital = previous !== null && /^\p{Lu}/u.test(previous[1]);
    // A street's name comes before its "St.".
    if (word === "St") return !afterCapital;
    if (!/^\p{Lu}$/u.test(word) || word === "I" || word === "Я") return false;
    return previous === null || afterCapital;
  }

  // [start, end] of each sentence of a text, surrounding spaces excluded.
  function spans(text) {
    const found = [];
    const add = (from, to) => {
      const piece = text.slice(from, to);
      const stripped = piece.trim();
      if (!stripped) return;
      const start = from + piece.length - piece.trimStart().length;
      found.push([start, start + stripped.length]);
    };
    let from = 0;
    for (const match of text.matchAll(SENTENCE_BREAK)) {
      if (goesOn(text, match.index, match[0])) continue;
      add(from, match.index + match[0].length);
      from = match.index + match[0].length;
    }
    add(from, text.length);
    return found;
  }

  return { spans };
})();
