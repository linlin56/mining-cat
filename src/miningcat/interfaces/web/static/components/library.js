// This draws the covers of a library (books, comics, videos), with the title, how far the user is and how much they know.
"use strict";

window.MiningCatLibrary = (() => {
  const FINISHED = 99.5;
  const COLORS = [
    ["#3fa08a", "#1d6a5c"],
    ["#e88a4a", "#b4431d"],
    ["#7c8fd6", "#43509b"],
    ["#8b6a5a", "#4e342b"],
    ["#4a6b8a", "#1f3550"],
    ["#d95f66", "#a52c43"],
    ["#3a9bb5", "#1a6f8d"],
    ["#7d9f45", "#4f7427"],
    ["#8b6bb5", "#4f357c"],
    ["#c98a24", "#96590f"],
  ];

  function node(tag, className, ...children) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    element.append(...children);
    return element;
  }

  // The same title always gets the same colour.
  function colorOf(title) {
    let hash = 0;
    for (const character of title) hash = (hash * 31 + character.codePointAt(0)) % 9973;
    return `linear-gradient(160deg, ${COLORS[hash % COLORS.length].join(", ")})`;
  }

  // This is the cover of a book without a picture. Titles with Chinese characters or kana are written from top to bottom.
  function titleArt(title, language) {
    const art = node("div", "mc-cover-title", title);
    art.lang = language;
    art.style.setProperty("--mc-cover-color", colorOf(title));
    art.toggleAttribute("data-vertical", /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(title));
    return art;
  }

  function picture(url) {
    const image = node("img");
    image.src = url;
    image.alt = "";
    image.loading = "lazy";
    image.draggable = false; // The whole cover is dragged, not its picture.
    return image;
  }

  const art = (...layers) => node("div", "mc-cover-art", ...layers);

  function name(title, language) {
    const element = node("div", "mc-cover-name", title);
    element.title = title;
    if (language) element.lang = language;
    return element;
  }

  // This line has a text at each end.
  const line = (start, end = "") => node("div", "mc-cover-line", node("span", "", start), node("span", "", end));

  // The state is "New", "62% read" then "Read", with the verb of the library (read, watched).
  function progressText(percent, verb) {
    if (!percent) return translate("library.new");
    if (percent >= FINISHED) return verb[0].toUpperCase() + verb.slice(1);
    return translate("library.percent_verb", { percent: Math.max(1, Math.floor(percent)), verb });
  }

  // The share of known words and the i+1 sentences come later under the picture, with showComprehension.
  function details({ title, language, percent, verb, about }) {
    const progress = line(progressText(percent, verb));
    progress.lastChild.dataset.part = "known";
    const bar = node("div", "progress", node("div", "progress-bar"));
    bar.firstChild.style.width = `${percent || 0}%`;
    bar.setAttribute("aria-hidden", "true");
    const more = line(about);
    more.firstChild.title = about;
    more.lastChild.dataset.part = "i1";
    more.lastChild.className = "mc-cover-i1";
    return [name(title, language), progress, bar, more];
  }

  function button(icon, label, side, onClick) {
    const element = node("button", "mc-cover-button", MiningCatUI.icon(icon));
    element.type = "button";
    element.dataset.side = side;
    element.title = label;
    element.setAttribute("aria-label", label);
    element.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      onClick();
    });
    return element;
  }

  function setKnown(cover, text, title = "") {
    const known = cover.querySelector('[data-part="known"]');
    known.textContent = text;
    known.title = title;
    cover.querySelector('[data-part="i1"]').textContent = "";
  }

  // `sentences` names what the text is made of: "sentences" in a book, "subtitle lines" in a video.
  function showComprehension(cover, comprehension, sentences, note = "") {
    if (!comprehension || !comprehension.total) {
      setKnown(cover, "", note);
      return;
    }
    const { known, learning, new: unknown, unique_new: different, i1, recommended, frequency } = comprehension;
    const frequent = frequency
      ? translate("library.frequent_part", {
          count: recommended,
          limit: frequency.limit.toLocaleString(UI_LOCALE),
        })
      : "";
    setKnown(
      cover,
      translate("library.percent_known", { percent: Math.floor(comprehension.percent) }),
      (
        translate("library.known_summary", { known, learning, unknown, different }) +
        " " +
        translate("library.i1_of", { i1, total: comprehension.sentences, sentences, frequent }) +
        ". " +
        note
      ).trim(),
    );
    const part = cover.querySelector('[data-part="i1"]');
    part.textContent = recommended ? translate("library.i1_count", { count: recommended }) : "";
    part.title = recommended ? translate("library.recommended_title", { sentences }) : "";
  }

  return { art, button, details, line, name, node, picture, setKnown, showComprehension, titleArt };
})();
