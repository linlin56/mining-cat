// Draws the characters of a writing card one after the other, and again when one is tapped.
// Hanzi Writer and the strokes are media files of the collection, so that the cards work offline.
(() => {
  const box = document.querySelector(".mc-strokes");
  if (!box) return;
  const characters = Array.from(box.dataset.word || "").filter((character) => /\p{Script=Han}/u.test(character));
  const strokes = () => window.miningcatStrokes || {};

  function load(name) {
    return new Promise((resolve) => {
      const script = document.createElement("script");
      script.src = name;
      script.onload = resolve;
      script.onerror = resolve; // A missing file only leaves its character without a drawing.
      document.head.append(script);
    });
  }

  function drawing(character) {
    const data = strokes()[character];
    if (!data) return null;
    const cell = document.createElement("div");
    cell.className = "mc-stroke-box";
    box.append(cell);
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

  async function show() {
    if (!window.HanziWriter) await load("__MEDIA_PREFIX__hanzi-writer.js");
    if (!window.HanziWriter) return;
    const missing = [...new Set(characters)].filter((character) => !strokes()[character]);
    await Promise.all(
      missing.map((character) => load(`__MEDIA_PREFIX__strokes-${character.codePointAt(0).toString(16)}.js`)),
    );
    // The next card may be shown already.
    if (!box.isConnected) return;
    box.replaceChildren();
    for (const writer of characters.map(drawing)) await writer?.animateCharacter();
  }

  show();
})();
