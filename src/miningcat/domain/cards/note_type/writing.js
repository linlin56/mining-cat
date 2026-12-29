// The front of a writing card says when its word is written with a variant, and the back draws its characters one after the other.
// Hanzi Writer, the strokes and the texts are media files of the collection, so that the cards work offline.
(() => {
  const HAN = "[__CHINESE_CHARACTERS__]";
  const isHan = (character) => new RegExp(HAN, "u").test(character);
  // The first writing cards were all in Mandarin, and some of their notes have no language.
  const languageOf = (box) => (box.dataset.language || "zh").split("-")[0];
  const strokes = (language) => window.miningcatStrokes?.[language] || {};

  // The word in its order: {character, reading} for a character to draw, {text} for the hangul between the hanja.
  // A Korean word gives its hanja with their hangul in brackets, one syllable for each: 紹介[소개]하다.
  function partsOf(box) {
    const { word = "", hanja } = box.dataset;
    if (!hanja)
      return Array.from(word)
        .filter(isHan)
        .map((character) => ({ character }));
    const runs = hanja.matchAll(new RegExp(`(${HAN}+)(?:\\[([^\\]]*)\\])?|((?!${HAN})[^])+`, "gu"));
    return Array.from(runs).flatMap(([text, characters, reading]) => {
      if (!characters) return [{ text }];
      const syllables = Array.from(reading || "");
      return Array.from(characters).map((character, index) => ({ character, reading: syllables[index] }));
    });
  }

  function load(name) {
    return new Promise((resolve) => {
      const script = document.createElement("script");
      script.src = `__MEDIA_PREFIX__${name}.js`;
      script.onload = resolve;
      script.onerror = resolve; // A card is shown all the same without one of its files.
      document.head.append(script);
    });
  }

  // The texts are in the language of MiningCat's interface.
  async function labels(language) {
    const loaded = () => window.miningcatWritingLabels?.[language]?.texts;
    if (!loaded()) await load(`${language}-labels`);
    return loaded() || { variants: {}, orders: {} };
  }

  async function showVariants(box) {
    const { variants } = await labels(languageOf(box));
    const texts = partsOf(box).map(({ character }) => variants[character]);
    box.textContent = [...new Set(texts)].filter(Boolean).join(" · ");
  }

  function line(className, text) {
    const element = document.createElement("div");
    element.className = className;
    element.textContent = text;
    return element;
  }

  function drawing(box, { character, reading }, order) {
    const data = strokes(languageOf(box))[character];
    const cell = document.createElement("div");
    cell.className = "mc-stroke-box";
    const figure = document.createElement("div");
    figure.className = "mc-stroke";
    figure.append(cell);
    if (reading) figure.append(line("mc-stroke-reading", reading));
    if (order) figure.append(line("mc-stroke-note", order));
    box.append(figure);
    // The stroke orders installed may lack a character, which is then written whole.
    if (!data) {
      cell.classList.add("mc-stroke-whole");
      cell.textContent = character;
      return null;
    }
    const writer = window.HanziWriter.create(cell, character, {
      width: 130,
      height: 130,
      padding: 6,
      showCharacter: false,
      strokeColor: getComputedStyle(box).color,
      outlineColor: "rgba(128, 128, 128, 0.3)",
      strokeAnimationSpeed: 1.5,
      delayBetweenStrokes: 120,
      charDataLoader: () => data,
    });
    cell.addEventListener("click", () => writer.animateCharacter());
    return writer;
  }

  async function showStrokes(box) {
    const language = languageOf(box);
    const parts = partsOf(box);
    const characters = parts.map(({ character }) => character).filter(Boolean);
    if (!window.HanziWriter) await load("hanzi-writer");
    if (!window.HanziWriter) return;
    const { orders } = await labels(language);
    const missing = [...new Set(characters)].filter((character) => !strokes(language)[character]);
    await Promise.all(missing.map((character) => load(`${language}-strokes-${character.codePointAt(0).toString(16)}`)));
    // The next card may be shown already.
    if (!box.isConnected) return;
    box.replaceChildren();
    const writers = [];
    for (const part of parts) {
      if (part.character) writers.push(drawing(box, part, orders[part.character]));
      else if (part.text.trim()) box.append(line("mc-stroke-text", part.text));
    }
    for (const writer of writers) await writer?.animateCharacter();
  }

  const variantsBox = document.querySelector(".mc-variants");
  const strokesBox = document.querySelector(".mc-strokes");
  if (variantsBox) showVariants(variantsBox);
  if (strokesBox) showStrokes(strokesBox);
})();
