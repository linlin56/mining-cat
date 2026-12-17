// This lays the OCR text over the picture it was read on, in comics and in the Live view of video games.
// Blocks, vertical or not, hold lines (".cl") whose data-box gives their place in the block as fractions of it.
"use strict";

// biome-ignore lint/correctness/noUnusedVariables: a global, used by the other scripts
const MiningCatOcrLayer = (() => {
  // Each line's font fills the box where it was read, with the box's thickness giving the font size.
  // CJK characters are spread along the line's length, and other fonts shrink when the line would overflow.
  function fitLines(box, cjk) {
    const width = box.clientWidth,
      height = box.clientHeight;
    if (!width || !height) return;
    const lines = [...box.querySelectorAll(".cl")];
    const sizes = lines.map((span) => {
      const block = span.parentElement;
      const vertical = block.classList.contains("vertical");
      const [, , boxWidth, boxHeight] = JSON.parse(span.dataset.box);
      const bw = (parseFloat(block.style.width) / 100) * width,
        bh = (parseFloat(block.style.height) / 100) * height;
      const thickness = vertical ? boxWidth * bw : boxHeight * bh;
      const length = vertical ? boxHeight * bh : boxWidth * bw;
      const count = Math.max(1, [...span.textContent].length);
      const size = Math.max(6, Math.min(thickness * 0.88, cjk ? length / count : thickness * 0.88));
      span.style.fontSize = `${size}px`;
      span.style.letterSpacing = "0px";
      return { span, vertical, length, count, size };
    });
    // Measuring all lines at once costs a single layout for the page.
    const measured = sizes.map((size) => (size.vertical ? size.span.scrollHeight : size.span.scrollWidth));
    sizes.forEach((size, index) => {
      const natural = measured[index];
      if (natural > size.length + 1) size.span.style.fontSize = `${Math.max(6, (size.size * size.length) / natural)}px`;
      else if (cjk && size.count > 1)
        size.span.style.letterSpacing = `${Math.max(0, (size.length - natural) / size.count)}px`;
    });
  }

  return { fitLines };
})();
