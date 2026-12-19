// The side menu (templates/components/sidebar.html) marks the entry of the page shown and counts the words and the cards waiting.
// It is loaded right after the menu, so that the entry is marked before the page is drawn.
"use strict";

window.MiningCatSidebar = (() => {
  const menu = document.getElementById("sidebar");
  const language = menu.dataset.study;

  // The page of a live game (/game/) belongs to Games (/games/).
  const page = location.pathname === "/game/" ? "/games/" : location.pathname;
  const opensThisPage = (link) => (link.pathname === "/" ? page === "/" : page.startsWith(link.pathname));

  function setCount(id, count, key) {
    const badge = document.getElementById(id);
    badge.textContent = count;
    badge.title = translate(key, { count, s: count === 1 ? "" : "s" });
    badge.hidden = !count;
  }
  const setInboxCount = (count) => setCount("inbox-count", count, "sidebar.words_waiting");

  async function get(path) {
    const res = await fetch(path);
    if (!res.ok) throw new Error(translate("ui.request_failed", { status: res.status }));
    return res.json();
  }

  async function countWords() {
    const { counts } = await get("/api/inbox");
    setInboxCount(counts[language] || 0);
  }

  // The cards refused by Anki wait too, for the user to look at them.
  async function countCards() {
    const { count } = await get(`/api/cards/waiting?language=${language}`);
    setCount("cards-count", count, "sidebar.cards_waiting");
  }

  // When MiningCat is not answering, the last counts stay.
  const refreshCounts = () => Promise.allSettled([countWords(), countCards()]);

  for (const link of menu.querySelectorAll(".mc-nav-link[href]"))
    if (opensThisPage(link)) link.setAttribute("aria-current", "page");
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refreshCounts();
  });
  refreshCounts();

  return { refreshCounts, setInboxCount };
})();
