// This throws the confetti of the home page, for a vocabulary goal reached today.
"use strict";

window.MiningCatConfetti = (() => {
  // Confetti fall on the day a goal is reached, once per page and goal, and not with reduced motion.
  // Only the new plan counts, since the cached one's today may be another day.
  const celebrated = new Set();

  function celebrate(goals) {
    const reached = goals.goals.filter(
      (goal) => goal.reached_on === goals.today && !celebrated.has(`${MiningCatHome.study.id}/${goal.id}`),
    );
    if (!reached.length) return;
    reached.forEach((goal) => {
      celebrated.add(`${MiningCatHome.study.id}/${goal.id}`);
    });
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    canvas.style.cssText = "position: fixed; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 2000";
    document.body.append(canvas);
    const ctx = canvas.getContext("2d");
    const fit = () => {
      // The canvas is sized for sharp Retina screens and covers the whole window even after a resize.
      canvas.width = Math.round(innerWidth * devicePixelRatio);
      canvas.height = Math.round(innerHeight * devicePixelRatio);
    };
    fit();
    addEventListener("resize", fit);
    const colors = ["#f94144", "#f8961e", "#f9c74f", "#90be6d", "#43aa8b", "#577590", "#c77dff"];
    const pieces = Array.from({ length: 180 }, () => ({
      x: innerWidth * (0.2 + Math.random() * 0.6),
      y: innerHeight * 0.3,
      vx: (Math.random() - 0.5) * 14,
      vy: -6 - Math.random() * 12,
      size: 6 + Math.random() * 6,
      angle: Math.random() * Math.PI,
      spin: (Math.random() - 0.5) * 0.3,
      color: colors[Math.floor(Math.random() * colors.length)],
    }));
    // Timing starts at the first frame, since a background tab has none, and moves by elapsed 60 Hz frames, at most 3.
    // This keeps the pieces from jumping after a pause, whatever the screen's refresh rate.
    const DURATION = 5000;
    let start, last;
    const frame = (now) => {
      start ??= now;
      const elapsed = now - start,
        step = Math.min(3, (now - (last ?? now - 1000 / 60)) / (1000 / 60));
      last = now;
      ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
      ctx.clearRect(0, 0, innerWidth, innerHeight);
      ctx.globalAlpha = Math.max(0, Math.min(1, (DURATION - elapsed) / 1000));
      for (const piece of pieces) {
        piece.vy += 0.3 * step;
        piece.vx *= 0.99 ** step;
        piece.x += piece.vx * step;
        piece.y += piece.vy * step;
        piece.angle += piece.spin * step;
        ctx.save();
        ctx.translate(piece.x, piece.y);
        ctx.rotate(piece.angle);
        ctx.fillStyle = piece.color;
        ctx.fillRect(-piece.size / 2, -piece.size / 4, piece.size, piece.size / 2);
        ctx.restore();
      }
      if (elapsed < DURATION) requestAnimationFrame(frame);
      else {
        canvas.remove();
        removeEventListener("resize", fit);
      }
    };
    requestAnimationFrame(frame);
  }

  return { celebrate };
})();
