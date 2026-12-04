// The text read by OCR, laid over the picture it was read on (comics, the Live view of video games): blocks (with the
// class "vertical" or not) holding lines (".cl", data-box: their place in the block, in fractions of it).
"use strict";

// biome-ignore lint/correctness/noUnusedVariables: a global, used by the other scripts
const MiningCatOcrLayer = (() => {
  // Each line's font fills the box where it was read: its thickness gives the size, and the characters are spread
  // along its length (CJK), or the font made smaller when the line would overflow.
  function fitLines(box, cjk) {
    const width = box.clientWidth,
      height = box.clientHeight;
    if (!width || !height) return;
    const lines = [...box.querySelectorAll(".cl")];
    const sizes = lines.map((span) => {
      const block = span.parentElement;
      const vertical = block.classList.contains("vertical");
      const [, , w, h] = JSON.parse(span.dataset.box);
      const bw = (parseFloat(block.style.width) / 100) * width,
        bh = (parseFloat(block.style.height) / 100) * height;
      const thickness = vertical ? w * bw : h * bh;
      const length = vertical ? h * bh : w * bw;
      const count = Math.max(1, [...span.textContent].length);
      const size = Math.max(6, Math.min(thickness * 0.88, cjk ? length / count : thickness * 0.88));
      span.style.fontSize = `${size}px`;
      span.style.letterSpacing = "0px";
      return { span, vertical, length, count, size };
    });
    // measured all at once: one layout for the page
    const measured = sizes.map((s) => (s.vertical ? s.span.scrollHeight : s.span.scrollWidth));
    sizes.forEach((s, i) => {
      const natural = measured[i];
      if (natural > s.length + 1) s.span.style.fontSize = `${Math.max(6, (s.size * s.length) / natural)}px`;
      else if (cjk && s.count > 1) s.span.style.letterSpacing = `${Math.max(0, (s.length - natural) / s.count)}px`;
    });
  }

  return { fitLines };
})();
