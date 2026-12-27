// The front of a writing card says when its word is written with a variant, and the back draws its characters one after the other.
// Hanzi Writer, the strokes and the texts are media files of the collection, so that the cards work offline.
(() => {
  const strokes = () => window.miningcatStrokes || {};

  const charactersOf = (box) =>
    Array.from(box.dataset.word || "").filter((character) => /\p{Script=Han}/u.test(character));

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
  async function labels() {
    if (!window.miningcatWritingLabels) await load("labels");
    return window.miningcatWritingLabels || { variants: {}, orders: {} };
  }

  async function showVariants(box) {
    const { variants } = await labels();
    const texts = charactersOf(box).map((character) => variants[character]);
    box.textContent = [...new Set(texts)].filter(Boolean).join(" · ");
  }

  function drawing(box, character, order) {
    const data = strokes()[character];
    const cell = document.createElement("div");
    cell.className = "mc-stroke-box";
    const figure = document.createElement("div");
    figure.className = "mc-stroke";
    figure.append(cell);
    if (order) {
      const note = document.createElement("div");
      note.className = "mc-stroke-note";
      note.textContent = order;
      figure.append(note);
    }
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
    const characters = charactersOf(box);
    if (!window.HanziWriter) await load("hanzi-writer");
    if (!window.HanziWriter) return;
    const { orders } = await labels();
    const missing = [...new Set(characters)].filter((character) => !strokes()[character]);
    await Promise.all(missing.map((character) => load(`strokes-${character.codePointAt(0).toString(16)}`)));
    // The next card may be shown already.
    if (!box.isConnected) return;
    box.replaceChildren();
    const writers = characters.map((character) => drawing(box, character, orders[character]));
    for (const writer of writers) await writer?.animateCharacter();
  }

  const variantsBox = document.querySelector(".mc-variants");
  const strokesBox = document.querySelector(".mc-strokes");
  if (variantsBox) showVariants(variantsBox);
  if (strokesBox) showStrokes(strokesBox);
})();
