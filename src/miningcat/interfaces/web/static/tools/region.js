// This is the dialog where a region is drawn on a picture (templates/tools/region.html), for a video's subtitles or a game's areas.
"use strict";

window.MiningCatRegion = (() => {
  const { translate, $, showError } = MiningCatPage;
  const { toolState } = MiningCatTool;

  // The subtitle region and the video game areas share this picker, and `open` describes what to load and where to save.
  const ocr = { frames: [], index: 0, region: null, drag: null, token: 0, onOk: null };

  function drawOcrRect(region) {
    const [regionLeft, regionTop, regionWidth, regionHeight] = region;
    Object.assign($("ocr-rect").style, {
      left: `${regionLeft * 100}%`,
      top: `${regionTop * 100}%`,
      width: `${regionWidth * 100}%`,
      height: `${regionHeight * 100}%`,
    });
  }

  function showOcrFrame() {
    $("ocr-frame").src = ocr.frames[ocr.index];
    $("ocr-nav-label").textContent = translate("tools_region.frame_count", {
      index: ocr.index + 1,
      total: ocr.frames.length,
    });
  }

  // `load()` resolves to {frames, region?}. `onOk(region)` is called with the drawn region.
  async function open({ title, help, loading, region, load, onOk }) {
    const dlg = $("ocr-dialog");
    const token = ++ocr.token;
    ocr.region = region;
    ocr.onOk = onOk;
    ocr.frames = [];
    ocr.index = 0;
    $("ocr-title").textContent = title;
    $("ocr-help").textContent = help;
    $("ocr-loading").hidden = false;
    $("ocr-loading-text").textContent = loading;
    $("ocr-stage").hidden = true;
    $("ocr-nav").hidden = true;
    MiningCatUI.showModal(dlg);
    try {
      const data = await load();
      if (token !== ocr.token || !dlg.classList.contains("show")) return;
      ocr.frames = data.frames;
      if (data.region) ocr.region = data.region;
      $("ocr-loading").hidden = true;
      $("ocr-stage").hidden = false;
      $("ocr-nav").hidden = ocr.frames.length <= 1;
      showOcrFrame();
      drawOcrRect(ocr.region);
    } catch (err) {
      if (token !== ocr.token) return;
      MiningCatUI.hideModal(dlg);
      showError(err);
    }
  }

  function ocrPoint(event) {
    const rect = $("ocr-frame").getBoundingClientRect();
    return {
      x: Math.min(Math.max(event.clientX - rect.left, 0), rect.width),
      y: Math.min(Math.max(event.clientY - rect.top, 0), rect.height),
      w: rect.width,
      h: rect.height,
      left: rect.left,
      top: rect.top,
    };
  }

  function ocrDragRegion(event) {
    const drag = ocr.drag;
    const pointX = Math.min(Math.max(event.clientX - drag.left, 0), drag.w);
    const pointY = Math.min(Math.max(event.clientY - drag.top, 0), drag.h);
    const left = Math.min(drag.x, pointX),
      right = Math.max(drag.x, pointX);
    const top = Math.min(drag.y, pointY),
      bottom = Math.max(drag.y, pointY);
    return {
      px: [right - left, bottom - top],
      region: [left / drag.w, top / drag.h, (right - left) / drag.w, (bottom - top) / drag.h],
    };
  }

  function wire() {
    const stage = $("ocr-stage");
    stage.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      ocr.drag = ocrPoint(event);
      stage.setPointerCapture(event.pointerId);
      event.preventDefault();
    });
    stage.addEventListener("pointermove", (event) => {
      if (!ocr.drag) return;
      drawOcrRect(ocrDragRegion(event).region);
    });
    const endDrag = (event) => {
      if (!ocr.drag) return;
      const { px, region } = ocrDragRegion(event);
      ocr.drag = null;
      // A region this small is not an intentional selection, so the previous one stays.
      if (px[0] >= 4 && px[1] >= 4) ocr.region = region;
      drawOcrRect(ocr.region);
    };
    stage.addEventListener("pointerup", endDrag);
    stage.addEventListener("pointercancel", () => {
      ocr.drag = null;
      drawOcrRect(ocr.region);
    });

    $("ocr-prev").addEventListener("click", () => {
      ocr.index = (ocr.index - 1 + ocr.frames.length) % ocr.frames.length;
      showOcrFrame();
    });
    $("ocr-next").addEventListener("click", () => {
      ocr.index = (ocr.index + 1) % ocr.frames.length;
      showOcrFrame();
    });
    $("ocr-bottom").addEventListener("click", () => {
      ocr.region = toolState.opts.ocr.default_region;
      drawOcrRect(ocr.region);
    });
    $("ocr-full").addEventListener("click", () => {
      ocr.region = [0, 0, 1, 1];
      drawOcrRect(ocr.region);
    });
    $("ocr-ok").addEventListener("click", () => {
      const { onOk, region, frames } = ocr;
      MiningCatUI.hideModal($("ocr-dialog"));
      if (frames.length && onOk) onOk(region);
    });
    // Closing the dialog in any way drops the frames that are still loading.
    $("ocr-dialog").addEventListener("hide.bs.modal", () => {
      ocr.token++;
    });
  }

  return { open, wire };
})();
