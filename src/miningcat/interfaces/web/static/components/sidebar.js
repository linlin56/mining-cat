// The side menu (templates/components/sidebar.html) marks the entry of the page shown and counts the words and the cards waiting.
// It is loaded right after the menu, so that the entry is marked before the page is drawn.
"use strict";

window.MiningCatSidebar = (() => {
  const menu = document.getElementById("sidebar");
  const language = menu.dataset.study;

  const opensThisPage = (link) =>
    link.pathname === "/" ? location.pathname === "/" : location.pathname.startsWith(link.pathname);

  function setCount(id, count, what) {
    const badge = document.getElementById(id);
    badge.textContent = count;
    badge.title = `${count} ${what}${count === 1 ? "" : "s"} waiting`;
    badge.hidden = !count;
  }
  const setInboxCount = (count) => setCount("inbox-count", count, "word");

  async function get(path) {
    const res = await fetch(path);
    if (!res.ok) throw new Error(`Request failed (${res.status})`);
    return res.json();
  }

  async function countWords() {
    const { counts } = await get("/api/inbox");
    setInboxCount(counts[language] || 0);
  }

  // The cards refused by Anki wait too, for the user to look at them.
  async function countCards() {
    const answers = await Promise.all(
      ["pending", "failed"].map((status) => get(`/api/cards?status=${status}&language=${language}`)),
    );
    setCount(
      "cards-count",
      answers.reduce((total, { cards }) => total + cards.length, 0),
      "card",
    );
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
