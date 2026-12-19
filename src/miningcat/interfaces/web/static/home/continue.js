// The home page lists the books, comics and videos opened last and not finished.
"use strict";

window.MiningCatContinue = (() => {
  const { $, translate, api } = MiningCatHome;
  const { element } = MiningCatCharts;
  const SHOWN = 3;

  function timeLeft(video) {
    if (!video.duration) return translate("home_continue.video_watched", { percent: Math.round(video.percent) });
    const minutes = Math.round((video.duration * (1 - video.percent / 100)) / 60);
    return minutes < 1
      ? translate("home_continue.video_soon")
      : translate("home_continue.video_minutes_left", { minutes });
  }

  // Each library tells its list, the address of an item and how far the user is in it.
  const LIBRARIES = [
    {
      kind: "book",
      icon: "book",
      list: () => api("/reader/api/books").then((data) => data.books),
      href: (book) => `/reader/${book.id}`,
      detail: (book) => translate("home_continue.book_detail", { percent: Math.round(book.percent) }),
    },
    {
      kind: "comic",
      icon: "images",
      list: () => api("/reader/api/comics").then((data) => data.comics.filter((comic) => !comic.image)),
      href: (comic) => `/reader/comic/${comic.id}`,
      detail: (comic) => translate("home_continue.comic_detail", { percent: Math.round(comic.percent) }),
    },
    {
      kind: "video",
      icon: "play-circle",
      list: () => api("/player/api/videos").then((data) => data.videos),
      href: (video) => `/player/${video.id}`,
      detail: (video) => timeLeft(video),
    },
  ];

  function itemNode({ library, item }) {
    const icon = element("span", "mc-gel-icon", MiningCatUI.icon(library.icon));
    icon.dataset.kind = library.kind;
    const title = element("strong", "", item.title);
    title.title = item.title;
    const link = element(
      "a",
      "mc-media",
      icon,
      element("span", "mc-media-text", title, element("small", "", library.detail(item))),
      MiningCatUI.icon("chevron-right"),
    );
    link.href = library.href(item);
    return element("li", "", link);
  }

  async function load() {
    // A library that can't be read leaves the others shown.
    const lists = await Promise.all(
      LIBRARIES.map((library) =>
        library.list().then(
          (items) => items.map((item) => ({ library, item })),
          () => [],
        ),
      ),
    );
    const opened = lists
      .flat()
      .filter(({ item }) => item.opened && item.percent < 99.5)
      .sort((left, right) => right.item.opened - left.item.opened)
      .slice(0, SHOWN);
    $("continue-list").replaceChildren(...opened.map(itemNode));
    $("continue-empty").hidden = opened.length > 0;
  }

  return { load };
})();
