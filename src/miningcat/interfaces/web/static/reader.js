// The MiningCat Reader is a library and a paginated reader for horizontal or vertical text.
// Pagination uses CSS multi-column layout, like ttu and epub.js, with columns exactly one page wide (or one page tall in vertical-rl).
// Turning a page translates the content by one column.
// The reading position is a character offset inside the chapter (text nodes, without ruby annotations).
// That offset survives font, size, margin and writing-mode changes, as well as window resizes.
"use strict";

const $ = (id) => document.getElementById(id);

// The language studied (see application/study_language.py): {id, name, tag, tags: [{tag, label}]}.
const STUDY = JSON.parse(document.body.dataset.study || "null");
const GAP = 48; // This is the gap in px between columns, which falls outside the viewport and never shows.
const SAVE_DELAY = 700; // This delay is in milliseconds.

const state = {
  settings: null,
  book: null,
  prefs: {},
  progress: {},
  chapter: 0,
  page: 0,
  pages: 1,
  offset: 0, // This is the character offset of the first character of the current page.
  chapterCache: new Map(),
  index: null, // This is the text index of the rendered chapter.
  vertical: false,
  step: 0, // This is the number of px per page.
  charsBefore: [], // These are the cumulative chapter sizes.
  saveTimer: null,
  token: 0,
  audio: null, // This holds {tracks, names} when the book has the audio of a MiningCat conversion.
  folder: null, // This is the library folder shown, or null for the library itself.
  folders: {}, // These are the library's folders, as {id: {name}}.
  imageExtensions: [], // Pictures with these extensions are imported as one-page comics.
  bookExtensions: [],
  places: {}, // This maps each sorted book and comic to its folder, as {"book:<id>": folder id}.
  items: {}, // These are the library's books and comics, as {"book:<id>": book}.
  dragging: null, // This is what is being dragged in the library, as {key, image}.
};

// This section handles API.

async function api(path, body) {
  const init =
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
          body: JSON.stringify(body),
        };
  const res = await fetch(path, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok)
    throw Object.assign(new Error(data.error || `Request failed (${res.status})`), { title: data.title || "Error" });
  return data;
}

// Resolves to whether the button of value true was clicked (ui.js).
function showDialog(title, message, buttons) {
  return MiningCatUI.dialog(title, message, buttons).then((value) => value === "true");
}
const showError = (err) => showDialog(err.title || "Error", err.message || String(err));

// This section handles settings & theme.

// The reader's own theme while a book is read; the library follows the site's day / night (theme.js).
function applyTheme() {
  MiningCatTheme.set(state.book ? state.settings.theme : "auto");
}

let settingsTimer = null;
function saveSettings() {
  clearTimeout(settingsTimer);
  settingsTimer = setTimeout(() => api("/reader/api/settings", state.settings).catch(() => {}), 400);
}

// This section handles library.

function placeholderColor(text) {
  let hash = 0;
  for (const ch of text) hash = (hash * 31 + ch.codePointAt(0)) % 360;
  return `hsl(${hash} 45% 42%)`;
}

async function showLibrary() {
  readReset();
  state.book = null;
  applyTheme();
  if (window.MiningCatMining) MiningCatMining.clearColours();
  $("reading").hidden = true;
  $("library").hidden = false;
  const [{ books, extensions }, comics, folders] = await Promise.all([
    api("/reader/api/books"),
    api("/reader/api/comics"),
    api("/reader/api/folders"),
  ]);
  state.folders = folders.folders;
  state.places = folders.items;
  state.folder = new URLSearchParams(location.search).get("folder");
  if (state.folder && !state.folders[state.folder]) {
    state.folder = null;
    history.replaceState({}, "", "/reader/");
  }
  // Pictures are imported as one-page comics.
  state.comicExtensions = [...comics.extensions, ...comics.images];
  state.imageExtensions = comics.images;
  state.bookExtensions = extensions;
  const upper = (list) => list.map((extension) => extension.toUpperCase()).join(", ");
  $("lib-formats").textContent =
    `Supported formats: ${upper(extensions)}; ` +
    `comics and manga: ${upper(comics.extensions)}; images: ${upper(comics.images)} (their text is read by OCR). ` +
    "Books are stored in the project's my-data/library/ folder.";
  $("book-input").accept = [...extensions, ...state.comicExtensions].map((item) => `.${item}`).join(",");
  // Books and comics are mixed in the chosen order, with the folders first by name.
  const items = sortItems([
    ...books.map((book) => ({ ...book, kind: "book" })),
    ...comics.comics.map((comic) => ({ ...comic, kind: "comic" })),
  ]);
  syncSort();
  state.items = Object.fromEntries(items.map((item) => [itemKey(item), item]));
  const here = items.filter((item) => (state.places[itemKey(item)] || null) === state.folder);
  // This counts what each folder holds: its books, comics and folders.
  const counts = {};
  for (const item of items) {
    const place = state.places[itemKey(item)];
    if (place) counts[place] = (counts[place] || 0) + 1;
  }
  for (const folder of Object.values(state.folders))
    if (folder.parent) counts[folder.parent] = (counts[folder.parent] || 0) + 1;
  const shownFolders = subfolders(state.folder);
  if (state.settings.library_sort === "title" && state.settings.library_reversed) shownFolders.reverse();
  const folderCards = shownFolders.map(([id, folder]) => folderCard(id, folder, counts[id] || 0));
  $("book-grid").replaceChildren(
    ...folderCards,
    ...here.map((item) => (item.kind === "comic" ? comicCard(item) : bookCard(item))),
  );
  document.title = state.folder ? `${state.folders[state.folder].name} · MiningCat Reader` : "MiningCat Reader";
  $("folder-bar").hidden = !state.folder;
  if (state.folder) renderPath();
  $("lib-empty").hidden = Boolean(state.folder) || items.length > 0 || folderCards.length > 0;
  $("folder-empty").hidden = !state.folder || here.length > 0 || folderCards.length > 0;
  loadComprehension(here.filter((item) => item.kind === "book" || item.kind === "comic"));
}

// The library is sorted by last read (then last added), or by title with chapter 2 before chapter 10.
// Reversed, it shows the oldest first, or Z to A.
const SORT_ORDERS = {
  recent: [
    ["bi-sort-down", "Last read first"],
    ["bi-sort-up", "Last read last"],
  ],
  title: [
    ["bi-sort-alpha-down", "A to Z"],
    ["bi-sort-alpha-down-alt", "Z to A"],
  ],
};

function sortItems(items) {
  const order =
    state.settings.library_sort === "title"
      ? (left, right) => left.title.localeCompare(right.title, undefined, { numeric: true, sensitivity: "base" })
      : (left, right) => (right.opened || 0) - (left.opened || 0) || (right.added || 0) - (left.added || 0);
  return items.sort(state.settings.library_reversed ? (left, right) => order(right, left) : order);
}

function syncSort() {
  const sort = state.settings.library_sort === "title" ? "title" : "recent";
  const [icon, label] = SORT_ORDERS[sort][state.settings.library_reversed ? 1 : 0];
  $("lib-sort").value = sort;
  $("lib-order").querySelector("i").className = `bi ${icon}`;
  $("lib-order").title = `${label} (click to reverse)`;
  $("lib-order").setAttribute("aria-label", label);
}

// This section handles folders.

// The key is "book:<id>", "comic:<id>" or "folder:<id>".
const itemKey = (item) => `${item.kind}:${item.id}`;
const DRAG_TYPE = "application/x-miningcat-item";

function libraryUrl(folder) {
  return folder ? `/reader/?folder=${folder}` : "/reader/";
}

function goToLibrary(folder) {
  history.pushState({}, "", libraryUrl(folder));
  route();
}

// The folders of a folder (null: of the library), by name.
function subfolders(parent) {
  return Object.entries(state.folders)
    .filter(([, folder]) => (folder.parent || null) === parent)
    .sort(([, left], [, right]) => left.name.localeCompare(right.name, undefined, { numeric: true }));
}

// All the folders, each followed by its own: [{id, name, depth}].
function folderTree(parent = null, depth = 0) {
  return subfolders(parent).flatMap(([id, folder]) => [{ id, name: folder.name, depth }, ...folderTree(id, depth + 1)]);
}

// Whether the folder `folder` is `ancestor` or one of its folders, at any depth (null: the library, in none).
function isInside(folder, ancestor) {
  for (let id = folder, steps = 0; id && steps < 1000; id = state.folders[id]?.parent, steps++) {
    if (id === ancestor) return true;
  }
  return false;
}

// Where a book, a comic or a folder is (null: in the library).
function placeOf(key) {
  return key.startsWith("folder:") ? state.folders[key.slice(7)]?.parent || null : state.places[key] || null;
}

// Library › Folder › Folder: the folders above can be opened, and take the books dropped on them.
function renderPath() {
  const path = [];
  for (let id = state.folder; id && !path.includes(id); id = state.folders[id]?.parent) path.unshift(id);
  const crumb = (id, name, current) => {
    const li = node("li", `breadcrumb-item text-truncate${current ? " active fw-semibold text-body" : ""}`);
    if (current) {
      li.setAttribute("aria-current", "page");
      li.innerHTML = '<i class="bi bi-folder2-open text-primary-emphasis me-1" aria-hidden="true"></i>';
      li.append(name);
      return li;
    }
    const link = node("a", "mc-folder-target rounded px-1", name);
    link.href = libraryUrl(id);
    link.dataset.folder = id || "";
    link.title = "Drop a book here to move it there";
    link.addEventListener("click", (event) => {
      event.preventDefault();
      goToLibrary(id);
    });
    li.append(link);
    return li;
  };
  $("folder-path").replaceChildren(
    crumb(null, "Library", false),
    ...path.map((id, index) => crumb(id, state.folders[id].name, index === path.length - 1)),
  );
}

// Puts books, comics and folders ("book:<id>"…) in a folder, or back in the library (folder null).
async function moveItems(keys, folder) {
  const items = keys.map((key) => {
    const [kind, id] = key.split(":");
    return { kind, id };
  });
  try {
    await api("/reader/api/folders/move", { items, folder });
  } catch (err) {
    showError(err);
  }
  showLibrary();
}

// Where a book or a folder goes, without dragging it (touch screens, keyboard): the library or a folder, as a tree.
function chooseFolder(key, title) {
  const modal = $("move-modal");
  const moving = key.startsWith("folder:") ? key.slice(7) : null;
  const current = placeOf(key);
  const entry = (id, name, depth, icon) => {
    const button = node("button", "list-group-item list-group-item-action d-flex align-items-center gap-2");
    button.type = "button";
    button.style.paddingLeft = `${1 + depth * 1.25}rem`;
    button.innerHTML = `<i class="bi ${icon} text-primary-emphasis" aria-hidden="true"></i>`;
    button.append(node("span", "text-truncate flex-grow-1", name));
    if (id === current) button.append(node("span", "small text-body-secondary", "here"));
    // A folder never goes into itself or into one of its own folders.
    button.disabled = id === current || Boolean(moving && isInside(id, moving));
    button.addEventListener("click", () => {
      MiningCatUI.hideModal(modal);
      moveItems([key], id);
    });
    return button;
  };
  $("move-what").textContent = `Where should “${title}” go?`;
  $("move-list").replaceChildren(
    entry(null, "Library", 0, "bi-book"),
    ...folderTree().map((folder) => entry(folder.id, folder.name, folder.depth + 1, "bi-folder2")),
  );
  MiningCatUI.showModal(modal);
}

// A book can go into another folder, and a folder into another folder that is not itself or inside it.
// A picture can be dropped onto another picture or an album.
function accepts(target, drag) {
  if (!target || !drag) return false;
  if (target.dataset.folder !== undefined) {
    const folder = target.dataset.folder || null;
    if (folder === placeOf(drag.key)) return false;
    return !drag.key.startsWith("folder:") || !isInside(folder, drag.key.slice(7));
  }
  return drag.image && target.dataset.merge !== drag.key;
}

// A picture dropped onto a picture (or an album) becomes its next page.
async function addToAlbum(imageKey, albumKey) {
  const image = state.items[imageKey],
    album = state.items[albumKey];
  const ok = await showDialog(
    "Make an album",
    `Add “${image.title}” to “${album.title}”, as its page ${album.pages + 1}? It leaves the library: it's a page of “${album.title}” now.`,
    [
      { label: "Cancel", value: false },
      { label: "Add", value: true, primary: true },
    ],
  );
  if (!ok) return;
  try {
    await api(`/reader/api/comics/${album.id}/append`, { image: image.id });
  } catch (err) {
    showError(err);
  }
  showLibrary();
}

// The name of a new folder, or of a folder renamed: resolves to it, or null when cancelled.
function askFolderName(title, value, action) {
  return new Promise((resolve) => {
    const modal = $("folder-modal");
    let name = null;
    $("folder-modal-title").textContent = title;
    $("folder-save").textContent = action;
    $("folder-input").value = value;
    $("folder-form").onsubmit = (event) => {
      event.preventDefault();
      name = $("folder-input").value.trim();
      if (name) MiningCatUI.hideModal(modal);
    };
    modal.addEventListener("shown.bs.modal", () => $("folder-input").select(), { once: true });
    modal.addEventListener("hidden.bs.modal", () => resolve(name), { once: true });
    MiningCatUI.showModal(modal);
  });
}

// A new folder, in the folder shown.
async function newFolder() {
  const name = await askFolderName("New folder", "", "Create");
  if (!name) return;
  try {
    await api("/reader/api/folders", { name, parent: state.folder });
  } catch (err) {
    showError(err);
  }
  showLibrary();
}

async function renameFolder() {
  const id = state.folder;
  const name = await askFolderName("Rename folder", state.folders[id].name, "Rename");
  if (!name) return;
  try {
    await api(`/reader/api/folders/${id}`, { name });
  } catch (err) {
    showError(err);
  }
  showLibrary();
}

async function deleteFolder() {
  const id = state.folder;
  const parent = state.folders[id].parent || null;
  const where = parent ? `goes up into “${state.folders[parent].name}”` : "goes back to the library";
  const ok = await showDialog(
    "Delete folder",
    `Delete the folder “${state.folders[id].name}”? What it holds (books and folders) ${where}.`,
    [
      { label: "Cancel", value: false },
      { label: "Delete", value: true, primary: true },
    ],
  );
  if (!ok) return;
  try {
    await api(`/reader/api/folders/${id}/delete`, {});
  } catch (err) {
    showError(err);
  }
  goToLibrary(parent);
}

// Makes a card of the library draggable: into a folder, or (a picture) onto another picture.
function draggable(link, key, image = false) {
  link.draggable = true;
  link.addEventListener("dragstart", (event) => {
    event.dataTransfer.setData(DRAG_TYPE, key);
    event.dataTransfer.effectAllowed = "move";
    state.dragging = { key, image };
    link.classList.add("mc-dragging");
  });
  link.addEventListener("dragend", () => {
    link.classList.remove("mc-dragging");
    state.dragging = null;
  });
}

// The round button on a cover that moves it, without dragging it.
function moveButton(key, title) {
  const move = node("button", "btn btn-sm btn-dark rounded-circle position-absolute top-0 start-0 m-1 mc-delete");
  move.type = "button";
  move.innerHTML = '<i class="bi bi-folder-symlink" aria-hidden="true"></i>';
  move.title = "Move to a folder";
  move.setAttribute("aria-label", `Move ${title} to a folder`);
  move.addEventListener("click", (event) => {
    event.preventDefault();
    chooseFolder(key, title);
  });
  return move;
}

// A folder: opened on click, books and folders dropped on it go in; dragged itself into another folder.
function folderCard(id, folder, count) {
  const link = node("a", "mc-cover mc-folder-target d-block position-relative rounded text-reset text-decoration-none");
  link.href = libraryUrl(id);
  link.dataset.folder = id;
  draggable(link, `folder:${id}`);
  const box = node("div", "ratio rounded overflow-hidden shadow-sm bg-body-tertiary mb-2");
  box.style.setProperty("--bs-aspect-ratio", "150%");
  const icon = node("div", "d-flex align-items-center justify-content-center text-primary-emphasis mc-folder-cover");
  icon.innerHTML = '<i class="bi bi-folder2" aria-hidden="true"></i>';
  box.append(icon);
  const name = node("div", "fw-semibold small text-truncate", folder.name);
  name.title = folder.name;
  link.append(
    box,
    name,
    node("div", "small text-body-secondary", count === 1 ? "1 item" : `${count} items`),
    moveButton(`folder:${id}`, folder.name),
  );
  link.addEventListener("click", (event) => {
    if (event.target.closest(".mc-delete")) return;
    event.preventDefault();
    goToLibrary(id);
  });
  const col = node("div", "col");
  col.append(link);
  return col;
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// A library card (a grid column) shows a book's or comic's cover, title, reading progress and remove button.
// Without a cover URL, the title is written on a colour, and the comprehension shows under it (see loadComprehension).
// The `item` argument is {kind, id, title}, used when the card is dragged into folders.
function libraryCard({ href, cover, title, language, about, percent, comprehension, remove, item }) {
  const link = node("a", "mc-cover d-block position-relative text-reset text-decoration-none");
  link.href = href;
  draggable(link, itemKey(item), Boolean(item.image));
  // A picture dropped on a picture or an album becomes its next page.
  if (item.image || item.album) {
    link.classList.add("mc-merge-target");
    link.dataset.merge = itemKey(item);
  }
  const box = node("div", "ratio rounded overflow-hidden shadow-sm bg-body-tertiary mb-2");
  box.style.setProperty("--bs-aspect-ratio", "150%");
  if (cover) {
    const img = node("img", "object-fit-cover");
    img.src = cover;
    img.alt = "";
    img.draggable = false; // The whole card is dragged, not its picture.
    img.loading = "lazy";
    box.append(img);
  } else {
    const ph = node(
      "div",
      "d-flex align-items-center justify-content-center p-3 text-center text-white fw-bold text-break",
      title,
    );
    ph.lang = language;
    ph.style.background = placeholderColor(title);
    box.append(ph);
  }
  const name = node("div", "fw-semibold small text-truncate", title);
  name.lang = language;
  name.title = title;
  const meta = node("div", "d-flex justify-content-between gap-2 small text-body-secondary");
  meta.append(node("span", "text-truncate", about), node("span", "", percent ? `${Math.floor(percent)}%` : "New"));
  const bar = node("div", "progress my-1");
  bar.style.height = "3px";
  bar.setAttribute("aria-hidden", "true");
  const fill = node("div", "progress-bar");
  fill.style.width = `${percent || 0}%`;
  bar.append(fill);
  const del = node("button", "btn btn-sm btn-dark rounded-circle position-absolute top-0 end-0 m-1 mc-delete");
  del.type = "button";
  del.innerHTML = '<i class="bi bi-x-lg" aria-hidden="true"></i>';
  del.title = "Remove from library";
  del.setAttribute("aria-label", `Remove ${title} from the library`);
  del.addEventListener("click", (event) => {
    event.preventDefault();
    remove();
  });
  link.append(box, name, meta, bar, del);
  if (state.folder || Object.keys(state.folders).length) link.append(moveButton(itemKey(item), title));
  if (comprehension) {
    const comp = node("div", "small text-body-secondary");
    comp.dataset.comprehension = itemKey(item);
    link.append(comp);
  }
  const col = node("div", "col");
  col.append(link);
  return col;
}

function bookCard(book) {
  const col = libraryCard({
    href: `/reader/${book.id}`,
    cover: book.cover,
    title: book.title,
    language: book.language,
    percent: book.percent,
    comprehension: true,
    item: book,
    about: [book.author, book.format.toUpperCase()].filter(Boolean).join(" · "),
    remove: async () => {
      const ok = await showDialog("Remove book", `Remove “${book.title}” and its reading progress from the library?`, [
        { label: "Cancel", value: false },
        { label: "Remove", value: true, primary: true },
      ]);
      if (!ok) return;
      try {
        await api(`/reader/api/books/${book.id}/delete`, {});
        showLibrary();
      } catch (err) {
        showError(err);
      }
    },
  });
  const link = col.firstChild;
  link.addEventListener("click", (event) => {
    if (event.target.closest(".mc-delete")) return;
    event.preventDefault();
    history.pushState({}, "", link.href);
    route();
  });
  return col;
}

// A comic or manga (or an image, a comic of one page; a PDF, a document): opened in its own page (static/comic.js).
function comicCard(comic) {
  const kind = comic.album ? "Album" : comic.pdf ? "Document" : "Comic";
  return libraryCard({
    href: `/reader/comic/${comic.id}`,
    cover: `/reader/api/comics/${comic.id}/thumb?v=${comic.added}`,
    title: comic.title,
    language: comic.language,
    percent: comic.percent,
    comprehension: true,
    about: comic.image ? "Image" : `${comic.pages} pages · ${kind}`,
    item: comic,
    remove: async () => {
      const ok = await showDialog(
        comic.image ? "Remove image" : `Remove ${kind.toLowerCase()}`,
        comic.image
          ? `Remove “${comic.title}” and the text read on it from the library?`
          : `Remove “${comic.title}”, the text read on its pages and its reading progress from the library?`,
        [
          { label: "Cancel", value: false },
          { label: "Remove", value: true, primary: true },
        ],
      );
      if (!ok) return;
      try {
        await api(`/reader/api/comics/${comic.id}/delete`, {});
        showLibrary();
      } catch (err) {
        showError(err);
      }
    },
  });
}

// Each book's and comic's comprehension is fetched one after the other, since a book never analysed takes a moment.
// A comic's comprehension needs the text of all its pages, so it shows "…" while OCR reads them in the background.
let comprehensionToken = 0;
async function loadComprehension(items) {
  const token = ++comprehensionToken;
  for (const item of items) {
    if (token !== comprehensionToken) return;
    const box = document.querySelector(`[data-comprehension="${itemKey(item)}"]`);
    if (!box) continue;
    box.textContent = "…";
    try {
      const url =
        item.kind === "comic"
          ? `/reader/api/comics/${item.id}/comprehension`
          : `/reader/api/books/${item.id}/comprehension`;
      const { comprehension, read, pages, error, failed } = await api(url);
      if (error) {
        // OCR cannot read pages without text.
        box.textContent = "";
        box.title = error;
        continue;
      }
      if (!comprehension && read < pages) {
        box.title = `Reading the text of the pages (${read} of ${pages})…`;
        continue;
      }
      box.textContent =
        comprehension && comprehension.total
          ? `${percentText(comprehension.percent)}${comprehension.recommended ? ` · ${comprehension.recommended} i+1` : ""}`
          : "";
      if (comprehension && comprehension.total)
        box.title =
          `${comprehension.known} known, ${comprehension.learning} learning and ${comprehension.new} new running words (${comprehension.unique_new} different new words). ` +
          `${comprehension.i1} of ${comprehension.sentences} sentences have only one new word` +
          (comprehension.frequency
            ? `, ${comprehension.recommended} of them a frequent one (up to #${comprehension.frequency.limit.toLocaleString(UI_LOCALE)}).`
            : ".") +
          (failed
            ? ` ${failed} page${failed === 1 ? "" : "s"} couldn't be read by OCR (open ${failed === 1 ? "it" : "them"} to try again).`
            : "");
    } catch {
      box.textContent = "";
    }
  }
}

// Comics (and images) are sent one by one, as the request's body: an archive can be hundreds of MB.
async function addComic(file, status) {
  status.textContent = `Importing ${file.name}…`;
  const res = await fetch(`/reader/api/comics?name=${encodeURIComponent(file.name)}`, {
    method: "POST",
    headers: { "X-MiningCat": "1", "Content-Type": "application/octet-stream" },
    body: file,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(`${file.name}: ${data.error || `import failed (${res.status})`}`);
  return data.comic;
}

const extensionOf = (file) => file.name.split(".").pop().toLowerCase();
const isComicFile = (file) => state.comicExtensions.includes(extensionOf(file));

// An import reports the items added ("comic:<id>"), the titles already in the library, the errors, and the books of another language.
const importResult = () => ({ added: [], known: [], errors: [], elsewhere: [] });

// Imports the files into `result`: the comics (and images) one by one, the books together.
async function importFiles(fileList, status, result) {
  for (const file of fileList.filter(isComicFile)) {
    try {
      const comic = await addComic(file, status);
      if (comic.new) result.added.push(`comic:${comic.id}`);
      else result.known.push(comic.title);
    } catch (err) {
      result.errors.push(err.message);
    }
  }
  fileList = fileList.filter((file) => !isComicFile(file));
  if (!fileList.length) return;
  const form = new FormData();
  for (const file of fileList) form.append("files", file, file.name);
  status.textContent = `Importing ${fileList.length} file${fileList.length > 1 ? "s" : ""}…`;
  try {
    const res = await fetch("/reader/api/books", { method: "POST", headers: { "X-MiningCat": "1" }, body: form });
    const data = await res.json();
    for (const book of data.added || []) {
      if (book.new) result.added.push(`book:${book.id}`);
      else result.known.push(book.title);
    }
    result.errors.push(...(data.errors || []));
    result.elsewhere.push(...(data.elsewhere || []));
  } catch (err) {
    result.errors.push(err.message);
  }
}

function reportImport(result) {
  if (result.errors.length) showDialog("Some files could not be imported", result.errors.join("\n"));
  if (result.elsewhere.length) {
    showDialog(
      "Books of another language",
      `These books were imported into the library of another language: choose it on the home page to read them.\n\n${result.elsewhere.join("\n")}`,
    );
  }
}

// The files imported go into `folder` (null: the library).
async function addBooks(fileList, folder = state.folder) {
  if (!fileList.length) return;
  const status = $("lib-status");
  const result = importResult();
  await importFiles(fileList, status, result);
  status.textContent = "";
  reportImport(result);
  // A book imported again stays where it is, in its folder.
  if (folder && result.known.length) MiningCatUI.toast(`Already in your library: ${result.known.join(", ")}`);
  if (folder && result.added.length) await moveItems(result.added, folder);
  else showLibrary();
}

// This section handles importing folders.

// A folder of the computer: {name, files, dirs}, its hidden files (.DS_Store…) left out.
const hidden = (name) => name.startsWith(".") || name === "__MACOSX";

// The folders chosen with "Add a folder": their files' paths (webkitRelativePath) give the tree.
function treeOfPaths(files) {
  const root = { name: "", files: [], dirs: [] };
  for (const file of files) {
    const parts = file.webkitRelativePath.split("/");
    if (parts.some(hidden)) continue;
    let dir = root;
    for (const name of parts.slice(0, -1)) {
      let sub = dir.dirs.find((subdir) => subdir.name === name);
      if (!sub) {
        sub = { name, files: [], dirs: [] };
        dir.dirs.push(sub);
      }
      dir = sub;
    }
    dir.files.push(file);
  }
  return root;
}

// A folder dropped (a FileSystemDirectoryEntry), read with its folders.
async function treeOfEntry(entry) {
  const dir = { name: entry.name, files: [], dirs: [] };
  const reader = entry.createReader();
  for (;;) {
    const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject)); // Entries come in batches of 100.
    if (!batch.length) return dir;
    for (const entry of batch.filter((item) => !hidden(item.name))) {
      if (entry.isDirectory) dir.dirs.push(await treeOfEntry(entry));
      else dir.files.push(await new Promise((resolve, reject) => entry.file(resolve, reject)));
    }
  }
}

const importable = (file) => isComicFile(file) || state.bookExtensions.includes(extensionOf(file));
const hasImportable = (dir) => dir.files.some(importable) || dir.dirs.some(hasImportable);
const byName = (left, right) => left.name.localeCompare(right.name, undefined, { numeric: true, sensitivity: "base" });

async function placeItems(keys, folder) {
  if (!folder || !keys.length) return;
  const items = keys.map((key) => {
    const [kind, id] = key.split(":");
    return { kind, id };
  });
  await api("/reader/api/folders/move", { items, folder });
}

// A computer folder imported into `parent` (null for the library) becomes a library folder with its books, comics, images and subfolders.
// Its other files are left out.
// A folder holding only images, such as a scanned manga chapter, becomes an album with pages in name order.
async function importFolder(dir, parent, status, result) {
  if (!hasImportable(dir)) return;
  const files = dir.files.filter(importable).sort(byName);
  if (
    !dir.dirs.length &&
    files.length > 1 &&
    files.every((file) => state.imageExtensions.includes(extensionOf(file)))
  ) {
    await importAlbum(dir.name, files, parent, status, result);
    return;
  }
  let folder;
  try {
    ({ folder } = await api("/reader/api/folders", { name: dir.name, parent }));
  } catch (err) {
    result.errors.push(`${dir.name}: ${err.message}`);
    return;
  }
  const before = result.added.length;
  await importFiles(files, status, result);
  try {
    await placeItems(result.added.slice(before), folder.id);
  } catch (err) {
    result.errors.push(err.message);
  }
  for (const sub of [...dir.dirs].sort(byName)) await importFolder(sub, folder.id, status, result);
}

async function importAlbum(title, files, parent, status, result) {
  const ids = [];
  for (const file of files) {
    try {
      ids.push((await addComic(file, status)).id);
    } catch (err) {
      result.errors.push(err.message);
    }
  }
  if (!ids.length) return;
  let key = `comic:${ids[0]}`;
  if (ids.length > 1) {
    status.textContent = `Making the album ${title}…`;
    try {
      key = `comic:${(await api("/reader/api/comics/album", { images: ids, title })).comic.id}`;
    } catch (err) {
      result.errors.push(`${title}: ${err.message}`);
      return;
    }
  }
  result.added.push(key);
  try {
    await placeItems([key], parent);
  } catch (err) {
    result.errors.push(err.message);
  }
}

// Folders (and files) of the computer, imported into `folder` (null: the library).
async function addFolders(root, folder = state.folder) {
  const status = $("lib-status");
  const result = importResult();
  if (root.files.length) {
    await importFiles(root.files, status, result);
    try {
      await placeItems(result.added, folder);
    } catch (err) {
      result.errors.push(err.message);
    }
  }
  for (const dir of [...root.dirs].sort(byName)) await importFolder(dir, folder, status, result);
  if (!result.added.length && !result.known.length && !result.errors.length) {
    result.errors.push("Nothing to import in this folder: no books, comics or images.");
  }
  status.textContent = "";
  reportImport(result);
  if (result.known.length) MiningCatUI.toast(`Already in your library: ${result.known.join(", ")}`);
  showLibrary();
}

// What is dropped from the computer: files, or folders with them.
async function addDropped(dataTransfer, folder) {
  // The entries must be read during the drop event, since they are gone after it.
  const entries = [...dataTransfer.items].map((item) => item.webkitGetAsEntry?.()).filter(Boolean);
  const files = [...dataTransfer.files];
  if (!entries.some((entry) => entry.isDirectory)) {
    addBooks(files, folder);
    return;
  }
  const root = { name: "", files: [], dirs: [] };
  for (const entry of entries) {
    if (hidden(entry.name)) continue;
    if (entry.isDirectory) root.dirs.push(await treeOfEntry(entry));
    else root.files.push(await new Promise((resolve, reject) => entry.file(resolve, reject)));
  }
  addFolders(root, folder);
}

// A pasted picture gets a name of its own, since browsers call every pasted image "image.png".
function pastedFile(file, index) {
  if (!file.type.startsWith("image/") || !/^(image\.\w+)?$/i.test(file.name)) return file;
  const now = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  const stamp = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}.${pad(now.getMinutes())}.${pad(now.getSeconds())}`;
  const ext = file.type === "image/jpeg" ? "jpg" : file.type.slice(6).replace(/\+.*/, "");
  return new File([file], `Pasted image ${stamp}${index ? ` (${index + 1})` : ""}.${ext}`, { type: file.type });
}

// This section handles opening a book.

async function openBook(bookId) {
  $("library").hidden = true;
  $("reading").hidden = false;
  $("loading").hidden = false;
  const token = ++state.token;
  const [data, folders] = await Promise.all([
    api(`/reader/api/books/${bookId}`),
    api("/reader/api/folders").catch(() => null),
  ]);
  if (token !== state.token) return;
  if (folders) state.places = folders.items;
  readReset();
  state.book = data.book;
  applyTheme();
  state.audio = null;
  renderAudio();
  readLoadVoices();
  if ("mediaSession" in navigator && window.MediaMetadata) {
    navigator.mediaSession.metadata = new MediaMetadata({ title: state.book.title, artist: state.book.author || "" });
  }
  loadAudiobook();
  api(`/reader/api/books/${bookId}/audio`)
    .then((data) => {
      if (state.book && state.book.id === bookId) {
        state.audio = data.audio;
        renderAudio();
      }
    })
    .catch(() => {});
  state.prefs = data.prefs || {};
  state.progress = data.progress || {};
  state.chapterCache = new Map();
  state.chapter = -1;
  state.index = null;
  $("content").replaceChildren();
  state.charsBefore = [];
  let sum = 0;
  for (const ch of state.book.chapters) {
    state.charsBefore.push(sum);
    sum += ch.chars;
  }
  document.title = `${state.book.title} · MiningCat Reader`;
  $("book-title").textContent = state.book.title;
  $("book-title").lang = state.book.language;
  buildToc();
  syncSettingsForm();
  const chapter = Math.min(state.progress.chapter || 0, state.book.chapters.length - 1);
  await goTo(chapter, { offset: state.progress.offset || 0 });
}

function effectiveWriting() {
  const writing = state.prefs.writing && state.prefs.writing !== "auto" ? state.prefs.writing : state.book.writing;
  return writing === "vertical" ? "vertical" : "horizontal";
}
function effectiveLanguage() {
  const own = state.prefs.language || state.book.language;
  return own && own !== "und" ? own : STUDY.tag;
}

// This section handles chapter rendering.

async function chapterHtml(index) {
  if (!state.chapterCache.has(index)) {
    state.chapterCache.set(
      index,
      api(`/reader/api/books/${state.book.id}/chapters/${index}`).then((data) => data.html),
    );
  }
  return state.chapterCache.get(index);
}

// In CJK books, paragraphs get a first-line indent unless they start with a space or an opening bracket.
// Short numbers are set upright in vertical text (縦中横, as in 第12章).
function decorate(content) {
  const lang = effectiveLanguage();
  if (!/^(ja|zh|yue|ko)/.test(lang)) return;
  for (const paragraph of content.querySelectorAll("p")) {
    const first = (paragraph.textContent || "").replace(/^[\n\r\t ]+/, "")[0] || "";
    if (first && !/[\s「『（(【〈《“‘\u2014―…]/.test(first)) paragraph.classList.add("indent");
  }
  if (content.querySelector(".tcy")) return;
  const NUMBER = /(^|[^0-9A-Za-z.,])([0-9]{1,2})(?![0-9A-Za-z.,])/g;
  const walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT);
  const targets = [];
  while (walker.nextNode()) {
    const node = walker.currentNode;
    NUMBER.lastIndex = 0;
    if (NUMBER.test(node.data) && !node.parentElement.closest("rt, rp")) targets.push(node);
  }
  for (const node of targets) {
    const frag = document.createDocumentFragment();
    let last = 0;
    for (const match of node.data.matchAll(NUMBER)) {
      const start = match.index + match[1].length;
      frag.append(node.data.slice(last, start));
      const span = document.createElement("span");
      span.className = "tcy";
      span.textContent = match[2];
      frag.append(span);
      last = start + match[2].length;
    }
    frag.append(node.data.slice(last));
    node.replaceWith(frag);
  }
}

async function waitForMedia(content) {
  const imgs = [...content.querySelectorAll("img")];
  for (const img of imgs) img.loading = "eager";
  const timeout = new Promise((resolve) => setTimeout(resolve, 2500));
  await Promise.race([Promise.all(imgs.map((img) => (img.complete ? null : img.decode().catch(() => null)))), timeout]);
  if (document.fonts && document.fonts.ready) await Promise.race([document.fonts.ready, timeout]);
}

async function renderChapter(index) {
  const content = $("content");
  const html = await chapterHtml(index);
  content.innerHTML = html;
  content.lang = effectiveLanguage();
  decorate(content);
  state.index = null;
  layout();
  colourWords();
  await waitForMedia(content);
  layout();
  readChapterShown();
  // The neighbouring chapters are prefetched.
  if (index + 1 < state.book.chapters.length) chapterHtml(index + 1).catch(() => {});
  if (index > 0) chapterHtml(index - 1).catch(() => {});
}

// This colours the chapter's words by status (new, learning) unless the settings turn it off.
// The statuses are read anyway, since they give the chapter's comprehension and its recommended sentences.
function colourWords() {
  if (!window.MiningCatMining) return;
  if (!state.book) MiningCatMining.clearColours();
  else
    MiningCatMining.colourWords($("content"), effectiveLanguage(), "main", { paint: state.settings.colors !== "off" });
}

// This section handles comprehension & recommended sentences.

const percentText = (percent) =>
  percent === null || percent === undefined ? "" : `${percent >= 99.95 ? 100 : percent.toFixed(1)}% known`;

// Recomputed whenever the chapter's words or their statuses change (a card made, a word marked known...).
function showComprehension(key) {
  if (key !== "main") return;
  const analysis = MiningCatMining.analyse("main");
  const recommended = analysis ? analysis.units.filter((unit) => unit.recommended) : [];
  state.recommended = recommended;
  $("comp-info").textContent =
    analysis && analysis.total
      ? `${percentText(analysis.percent)}${recommended.length ? ` · ${recommended.length} i+1` : ""}`
      : "";
  paintRecommended();
  const rarer = analysis ? analysis.units.filter((unit) => unit.i1 && !unit.recommended).length : 0;
  $("i1-summary").textContent =
    !analysis || !analysis.total
      ? "No dictionary words in this chapter (import a dictionary in Settings)."
      : `${percentText(analysis.percent)} · ${analysis.learning} learning · ${analysis.new} new words in this chapter · ${recommended.length} recommended sentence${recommended.length === 1 ? "" : "s"}.` +
        (analysis.frequency
          ? ` Only words up to #${analysis.frequency.limit.toLocaleString(UI_LOCALE)} of “${analysis.frequency.title}” (you know ${analysis.frequency.known.toLocaleString(UI_LOCALE)} of its words)` +
            `${rarer ? `: ${rarer} other sentence${rarer === 1 ? " teaches a rarer word" : "s teach rarer words"}` : ""}.`
          : " Import a frequency list in Settings to only get the frequent words.");
  $("i1-list").replaceChildren(
    ...recommended.map((unit) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "list-group-item list-group-item-action px-2";
      button.lang = effectiveLanguage();
      const before = document.createRange();
      before.setStart(unit.range.startContainer, unit.range.startOffset);
      before.setEnd(unit.targetRange.startContainer, unit.targetRange.startOffset);
      const after = document.createRange();
      after.setStart(unit.targetRange.endContainer, unit.targetRange.endOffset);
      after.setEnd(unit.range.endContainer, unit.range.endOffset);
      const word = document.createElement("strong");
      word.className = "text-primary-emphasis";
      word.textContent = unit.targetRange.toString();
      button.append(before.toString().trimStart(), word, after.toString().trimEnd());
      button.addEventListener("click", () => {
        togglePanel("i1-panel", false);
        showPage(pageOfRect(unit.range.getBoundingClientRect()));
        flashRange(unit.range);
      });
      return button;
    }),
  );
}

function paintRecommended() {
  if (!window.CSS || !CSS.highlights || !window.Highlight) return;
  const ranges = state.settings.i1 !== false && state.recommended ? state.recommended.map((unit) => unit.range) : [];
  CSS.highlights.set("mc-i1", new Highlight(...ranges));
}

function flashRange(range) {
  if (!window.CSS || !CSS.highlights || !window.Highlight) return;
  CSS.highlights.set("mc-i1-focus", new Highlight(range));
  clearTimeout(state.flashTimer);
  state.flashTimer = setTimeout(() => CSS.highlights.delete("mc-i1-focus"), 1800);
}

// Sizes the column layout to the viewport and counts the pages of the current chapter.
function layout() {
  const settings = state.settings;
  const root = document.documentElement.style;
  root.setProperty("--font-size", `${settings.font_size}px`);
  root.setProperty("--line-height", String(settings.line_height));
  root.setProperty("--margin", `${settings.margin}px`);
  root.setProperty("--gap", `${GAP}px`);

  const viewport = $("viewport");
  const width = Math.floor(viewport.clientWidth);
  const height = Math.floor(viewport.clientHeight);
  root.setProperty("--page-w", `${width}px`);
  root.setProperty("--page-h", `${height}px`);

  const content = $("content");
  state.vertical = effectiveWriting() === "vertical";
  content.className = `content ${state.vertical ? "vertical" : "horizontal"} ${settings.font}${settings.furigana ? "" : " no-rt"}`;
  content.style.transform = "none";
  state.step = state.vertical ? height + GAP : width + GAP;
  const extent = state.vertical ? content.scrollHeight : content.scrollWidth;
  state.pages = Math.max(1, Math.round((extent + GAP) / state.step));
  state.index = null;
}

// The `anchor` argument is the character the reader is at, when it is known and on this page.
// Keeping it, instead of the page's first character, stops repeated layout changes from drifting backwards.
function showPage(page, anchor) {
  if (window.MiningCatMining) MiningCatMining.hide();
  state.page = Math.max(0, Math.min(page, state.pages - 1));
  const shift = state.page * state.step;
  $("content").style.transform = state.vertical ? `translateY(${-shift}px)` : `translateX(${-shift}px)`;
  state.offset = typeof anchor === "number" && pageOfOffset(anchor) === state.page ? anchor : offsetForPage(state.page);
  updateStatus();
  scheduleSave();
}

// This section handles reading position.

// Text nodes of the chapter in reading order, with their cumulative character offsets.
function textIndex() {
  if (state.index) return state.index;
  const content = $("content");
  const nodes = [],
    starts = [];
  let total = 0;
  const walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (!node.data.trim()) return NodeFilter.FILTER_REJECT;
      if (node.parentElement && node.parentElement.closest("rt, rp")) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  while (walker.nextNode()) {
    nodes.push(walker.currentNode);
    starts.push(total);
    total += walker.currentNode.data.length;
  }
  state.index = { nodes, starts, total };
  return state.index;
}

function locate(offset) {
  const { nodes, starts } = textIndex();
  let lo = 0,
    hi = nodes.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (starts[mid] <= offset) lo = mid;
    else hi = mid - 1;
  }
  return { node: nodes[lo], at: offset - starts[lo] };
}

const range = document.createRange();

// Page on which the character at `offset` is laid out.
function pageOfOffset(offset) {
  const { nodes, total } = textIndex();
  if (!nodes.length) return 0;
  const { node, at } = locate(Math.max(0, Math.min(offset, total - 1)));
  range.setStart(node, Math.min(at, node.data.length - 1));
  range.setEnd(node, Math.min(at + 1, node.data.length));
  let rect = range.getClientRects()[0] || range.getBoundingClientRect();
  if (!rect || (rect.width === 0 && rect.height === 0)) rect = node.parentElement.getBoundingClientRect();
  return pageOfRect(rect);
}

function pageOfRect(rect) {
  const origin = $("content").getBoundingClientRect();
  const pos = state.vertical ? (rect.top + rect.bottom) / 2 - origin.top : (rect.left + rect.right) / 2 - origin.left;
  return Math.max(0, Math.min(state.pages - 1, Math.floor(pos / state.step)));
}

// First character shown on `page` (binary search: pages grow with the offset).
function offsetForPage(page) {
  const { total } = textIndex();
  if (!total || page <= 0) return 0;
  let lo = 0,
    hi = total - 1;
  if (pageOfOffset(hi) < page) return hi;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (pageOfOffset(mid) >= page) hi = mid;
    else lo = mid + 1;
  }
  return lo;
}

// This is the share of the book read up to the current page, where `R.offset` is the first character shown.
// On a chapter's last page the whole chapter counts as read, otherwise the book's last page would never reach 100%.
function percent() {
  const total = state.book.total_chars || 1;
  const chapter = state.book.chapters[state.chapter];
  const read = state.page >= state.pages - 1 && chapter ? chapter.chars : state.offset;
  return Math.min(100, (((state.charsBefore[state.chapter] || 0) + read) / total) * 100);
}

function updateStatus() {
  const ch = state.book.chapters[state.chapter];
  $("chapter-title").textContent = ch ? ch.title : "";
  $("chapter-title").lang = effectiveLanguage();
  $("page-info").textContent = `${state.page + 1} / ${state.pages}`;
  const pct = percent();
  $("percent-info").textContent = `${pct.toFixed(1)}%`;
  $("progress-fill").style.width = `${pct}%`;
  for (const link of document.querySelectorAll("#toc a")) {
    const current = Number(link.dataset.chapter) === state.chapter;
    link.classList.toggle("active", current);
    if (current) link.setAttribute("aria-current", "true");
    else link.removeAttribute("aria-current");
  }
}

function progressBody() {
  return { chapter: state.chapter, offset: state.offset, percent: percent() };
}

function scheduleSave() {
  clearTimeout(state.saveTimer);
  const bookId = state.book.id;
  const body = progressBody();
  state.saveTimer = setTimeout(() => api(`/reader/api/books/${bookId}/progress`, body).catch(() => {}), SAVE_DELAY);
}

function saveNow() {
  if (!state.book) return;
  clearTimeout(state.saveTimer);
  fetch(`/reader/api/books/${state.book.id}/progress`, {
    method: "POST",
    keepalive: true,
    headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
    body: JSON.stringify(progressBody()),
  }).catch(() => {});
}

// This section handles navigation.

// The target is {page}, {offset}, {anchor} or {end: true}.
async function goTo(chapter, target = {}) {
  const token = ++state.token;
  $("loading").hidden = false;
  try {
    if (chapter !== state.chapter || !$("content").childNodes.length || target.reload) {
      state.chapter = chapter;
      await renderChapter(chapter);
    }
    if (token !== state.token) return;
    let page = 0;
    if (target.end) page = state.pages - 1;
    else if (typeof target.page === "number") page = target.page;
    else if (typeof target.offset === "number") {
      page = pageOfOffset(target.offset);
      showPage(page, target.offset);
      return;
    } else if (target.anchor) {
      const el = $("content").querySelector(`#${CSS.escape(target.anchor)}`);
      if (el) {
        page = pageOfRect(el.getBoundingClientRect());
        el.classList.add("flash");
        setTimeout(() => el.classList.remove("flash"), 1700);
      }
    }
    showPage(page);
  } catch (err) {
    showError(err);
  } finally {
    if (token === state.token) $("loading").hidden = true;
  }
}

function next() {
  if (!state.book) return;
  if (state.page < state.pages - 1) showPage(state.page + 1);
  else if (state.chapter < state.book.chapters.length - 1) goTo(state.chapter + 1, { page: 0 });
}

function prev() {
  if (!state.book) return;
  if (state.page > 0) showPage(state.page - 1);
  else if (state.chapter > 0) goTo(state.chapter - 1, { end: true });
}

// In vertical (right-to-left) books the next page is on the left.
const leftAction = () => (state.vertical ? next() : prev());
const rightAction = () => (state.vertical ? prev() : next());

// Keeps the current character on screen after anything that changes the layout.
function relayout() {
  if (!state.book || $("reading").hidden) return;
  const offset = state.offset;
  $("content").lang = effectiveLanguage();
  layout();
  showPage(pageOfOffset(offset), offset);
}

// This section handles contents & settings panels.

function buildToc() {
  const list = $("toc");
  const entries = state.book.toc.length
    ? state.book.toc
    : state.book.chapters.map((chapter, index) => ({ title: chapter.title, chapter: index, anchor: "", depth: 0 }));
  list.replaceChildren(
    ...entries.map((entry) => {
      const link = document.createElement("a");
      link.className = "nav-link py-1";
      link.href = "#";
      link.textContent = entry.title;
      link.lang = state.book.language;
      link.dataset.chapter = entry.chapter;
      link.style.paddingInlineStart = `${16 + 16 * (entry.depth || 0)}px`;
      link.addEventListener("click", (event) => {
        event.preventDefault();
        togglePanel("toc-panel", false);
        goTo(entry.chapter, entry.anchor ? { anchor: entry.anchor } : { page: 0 });
      });
      return link;
    }),
  );
}

// The side panels (Bootstrap offcanvases): one at a time.
function togglePanel(id, force) {
  const open = force !== undefined ? force : !$(id).classList.contains("show");
  for (const panel of document.querySelectorAll(".offcanvas.show")) {
    if (panel.id !== id) bootstrap.Offcanvas.getOrCreateInstance(panel).hide();
  }
  const panel = bootstrap.Offcanvas.getOrCreateInstance($(id));
  if (open) panel.show();
  else panel.hide();
}

const panelOpen = () => Boolean(document.querySelector(".offcanvas.show"));

function syncSettingsForm() {
  const settings = state.settings;
  $("set-font-size").value = settings.font_size;
  $("out-font-size").textContent = `${settings.font_size}px`;
  $("set-line-height").value = settings.line_height;
  $("out-line-height").textContent = Number(settings.line_height).toFixed(1);
  $("set-margin").value = settings.margin;
  $("out-margin").textContent = `${settings.margin}px`;
  $("set-furigana").checked = settings.furigana;
  $("set-lookup").value = settings.lookup || "click";
  $("set-colors").value = settings.colors || "status";
  $("set-i1").checked = settings.i1 !== false;
  $("set-read-pause").checked = settings.read_pause !== false;
  for (const [id, value] of [
    ["set-font", settings.font],
    ["set-theme", settings.theme],
  ]) {
    for (const button of $(id).children) {
      button.setAttribute("aria-pressed", String(button.dataset.value === value));
      button.classList.toggle("active", button.dataset.value === value);
    }
  }
  if (state.book) {
    $("set-writing").value = state.prefs.writing || "auto";
    // Only the forms of the language studied (Mandarin: traditional or simplified characters).
    const lang = $("set-language");
    const detected = STUDY.tags.find((tag) => tag.tag === state.book.language);
    lang.replaceChildren(
      new Option(`Automatic (${detected ? detected.label : state.book.language})`, ""),
      ...STUDY.tags.map((tag) => new Option(tag.label, tag.tag)),
    );
    if (state.prefs.language && !STUDY.tags.some((tag) => tag.tag === state.prefs.language))
      lang.append(new Option(state.prefs.language, state.prefs.language));
    lang.value = state.prefs.language || "";
    $("language-setting").hidden = STUDY.tags.length <= 1;
  }
}

async function savePrefs(changes) {
  Object.assign(state.prefs, changes);
  try {
    state.prefs = await api(`/reader/api/books/${state.book.id}/prefs`, changes);
  } catch (err) {
    showError(err);
  }
}

function wireSettings() {
  const numeric = [
    ["set-font-size", "font_size"],
    ["set-line-height", "line_height"],
    ["set-margin", "margin"],
  ];
  for (const [id, key] of numeric) {
    $(id).addEventListener("input", (event) => {
      state.settings[key] = Number(event.target.value);
      syncSettingsForm();
      relayout();
      saveSettings();
    });
  }
  $("set-furigana").addEventListener("change", (event) => {
    state.settings.furigana = event.target.checked;
    relayout();
    saveSettings();
  });
  $("set-lookup").addEventListener("change", (event) => {
    state.settings.lookup = event.target.value;
    saveSettings();
  });
  $("audio-link").addEventListener("click", linkAudio);
  $("audiobook-add").addEventListener("click", () => $("audiobook-files").click());
  $("audiobook-add-folder").addEventListener("click", () => $("audiobook-folder").click());
  for (const id of ["audiobook-files", "audiobook-folder"]) {
    $(id).addEventListener("change", (event) => {
      // A folder's other files, such as a cover or a PDF, are not sent.
      const files = [...event.target.files].filter((file) => /\.(mp3|m4a|m4b|aac|ogg|opus|wav|flac)$/i.test(file.name));
      event.target.value = "";
      if (files.length) addAudiobook(files);
    });
  }
  $("audiobook-stop").addEventListener("click", () => {
    $("audiobook-stop").disabled = true;
    $("audiobook-status").textContent = "Stopping once the file it's at is done…";
    api(`/reader/api/books/${state.book.id}/audiobook/cancel`, {}).catch(showError);
  });
  $("audio-remove").addEventListener("click", removeAudio);
  $("set-colors").addEventListener("change", (event) => {
    state.settings.colors = event.target.value;
    colourWords();
    saveSettings();
  });
  $("set-i1").addEventListener("change", (event) => {
    state.settings.i1 = event.target.checked;
    paintRecommended();
    saveSettings();
  });
  for (const [id, key] of [
    ["set-font", "font"],
    ["set-theme", "theme"],
  ]) {
    for (const button of $(id).children) {
      button.addEventListener("click", () => {
        state.settings[key] = button.dataset.value;
        syncSettingsForm();
        applyTheme();
        relayout();
        saveSettings();
      });
    }
  }
  $("set-writing").addEventListener("change", async (event) => {
    await savePrefs({ writing: event.target.value });
    relayout();
  });
  $("set-language").addEventListener("change", async (event) => {
    await savePrefs({ language: event.target.value });
    decorate($("content"));
    relayout();
    colourWords();
    // Since decorate() replaced the text nodes, the sentences are cut again, matched again in the audio and read by the new language's voices.
    READ.syncs.clear();
    READ.spans = null;
    READ.loaded = -1;
    readChapterShown();
    if (state.book) readLoadVoices();
  });
}

// This section handles audio.

function renderAudio() {
  const has = Boolean(state.audio);
  const readAloud = [" (", MiningCatUI.icon("headphones"), ", P)"];
  $("audio-status").replaceChildren(
    ...(has
      ? [
          `${state.audio.tracks} audio file${state.audio.tracks > 1 ? "s" : ""} linked: read the book along with it`,
          ...readAloud,
          ", or click a word, then ▶ Sentence to hear it.",
        ]
      : ["No audio: a voice reads the book aloud", ...readAloud, ". Add its audiobook to read along with it."]),
  );
  READ.syncs.clear();
  READ.spans = null;
  READ.loaded = -1;
  if (READ.track >= 0) readSourceChanged();
  renderReadSources();
  renderReadBar();
  $("audio-link").querySelector("span").textContent = has
    ? "Link the last conversion again"
    : "Link the last conversion's audio";
  $("audio-remove").hidden = !has;
}

// This section handles an audiobook added.
// Its files are sent, then the server aligns them on the book in the background (application/library/book_audiobook.py).
// The page polls until it is done, and then the audiobook becomes the book's audio.

const AUDIOBOOK = { timer: 0, sending: "" }; // The `sending` field names the book whose files are being sent.

async function loadAudiobook() {
  clearTimeout(AUDIOBOOK.timer);
  const book = state.book.id;
  try {
    const data = await api(`/reader/api/books/${book}/audiobook`);
    if (!state.book || state.book.id !== book) return;
    const select = $("audiobook-precision");
    select.replaceChildren(...data.precision.values.map((value) => new Option(value, value)));
    select.value = data.precision.default;
    select.hidden = data.precision.values.length < 2;
    $("audiobook-add").disabled = Boolean(data.precision.missing);
    $("audiobook-hint").textContent =
      data.precision.missing ||
      "Its audio files (MP3, M4A, M4B...), as they are: MiningCat finds what each one reads in the book, then aligns the book on it.";
    showAudiobook(data.addition, true);
  } catch {
    showAudiobook(null);
  }
}

// What the server is at (null: nothing). quiet: an addition already over isn't told again (the book just opened).
function showAudiobook(addition, quiet = false) {
  // An uploading state means another page is sending the files.
  const running = Boolean(addition && (addition.state === "running" || addition.state === "uploading"));
  const sending = Boolean(state.book && AUDIOBOOK.sending === state.book.id);
  const shown = sending || running || Boolean(addition && !quiet);
  $("audiobook-progress").hidden = !shown;
  $("audiobook-add").hidden = $("audiobook-add-folder").hidden = running || sending;
  $("audiobook-stop").hidden = !running || addition.state === "uploading";
  if (!running) $("audiobook-stop").disabled = false;
  $("audiobook-bar").parentElement.hidden = !running && !sending;
  if (!shown || sending) return;
  const status = $("audiobook-status");
  status.classList.toggle("text-danger", addition.state === "error");
  const share = addition.total ? addition.done / addition.total : 0;
  $("audiobook-bar").style.width = `${Math.round((running ? share : 1) * 100)}%`;
  if (running) {
    if (!$("audiobook-stop").disabled)
      status.textContent = `${addition.step}${addition.total ? ` (${addition.done}/${addition.total})` : ""}…`;
    clearTimeout(AUDIOBOOK.timer);
    const book = state.book.id;
    AUDIOBOOK.timer = setTimeout(async () => {
      if (!state.book || state.book.id !== book) return;
      try {
        showAudiobook((await api(`/reader/api/books/${book}/audiobook`)).addition);
      } catch {
        AUDIOBOOK.timer = setTimeout(() => showAudiobook(addition), 5000);
      }
    }, 2000);
    return;
  }
  if (addition.state === "error") status.textContent = `The audiobook couldn't be added: ${addition.error}`;
  else if (addition.state === "cancelled") status.textContent = "Stopped: the audiobook wasn't added.";
  else {
    const transcribed = addition.transcribed;
    status.replaceChildren(
      "The audiobook is added: ",
      MiningCatUI.icon("headphones"),
      " reads the book along with it.",
      transcribed ? ` ${transcribed} of its files weren't found in the book: they were transcribed instead.` : "",
    );
    if (!quiet) {
      api(`/reader/api/books/${state.book.id}/audio`)
        .then((data) => {
          state.audio = data.audio;
          renderAudio();
        })
        .catch(() => {});
    }
  }
}

async function addAudiobook(files) {
  if (state.audio) {
    const ok = await showDialog("Add an audiobook", "It replaces the audio linked to this book.", [
      { label: "Cancel", value: false },
      { label: "Add", value: true, primary: true },
    ]);
    if (!ok) return;
  }
  const book = state.book.id;
  const form = new FormData();
  // For a picked folder, the files' paths in it keep them in order (CD1/01.mp3, CD2/01.mp3).
  for (const file of files) form.append("files", file, file.webkitRelativePath || file.name);
  form.append("precision", $("audiobook-precision").value);
  AUDIOBOOK.sending = book;
  showAudiobook(null);
  $("audiobook-progress").hidden = false;
  $("audiobook-stop").hidden = true;
  const status = $("audiobook-status");
  status.classList.remove("text-danger");
  // XMLHttpRequest reports upload progress, which matters because an audiobook is big.
  const xhr = new XMLHttpRequest();
  xhr.open("POST", `/reader/api/books/${book}/audiobook`);
  xhr.setRequestHeader("X-MiningCat", "1");
  xhr.responseType = "json";
  xhr.upload.onprogress = (event) => {
    if (!state.book || state.book.id !== book) return;
    const share = event.lengthComputable ? event.loaded / event.total : 0;
    status.textContent = `Sending ${files.length} file${files.length > 1 ? "s" : ""}… ${Math.round(share * 100)}%`;
    $("audiobook-bar").style.width = `${Math.round(share * 100)}%`;
  };
  const done = new Promise((resolve) => {
    xhr.onloadend = () => resolve(xhr);
  });
  xhr.send(form);
  await done;
  AUDIOBOOK.sending = "";
  const data = xhr.response || {};
  if (!state.book || state.book.id !== book) {
    if (state.book) loadAudiobook(); // Another book opened meanwhile is shown as it is.
    return;
  }
  if (xhr.status !== 200) {
    showAudiobook(null);
    showError({ title: data.title || "Audio", message: data.error || "The files couldn't be sent." });
    return;
  }
  if (data.rejected && data.rejected.length)
    MiningCatUI.toast(`Not audio, left out: ${data.rejected.join(", ")}`, "info");
  showAudiobook(data.addition);
}

async function linkAudio() {
  try {
    state.audio = (await api(`/reader/api/books/${state.book.id}/audio/link`, {})).audio;
    renderAudio();
  } catch (err) {
    showError(err);
  }
}

async function removeAudio() {
  const ok = await showDialog(
    "Remove audio",
    "Remove the audio linked to this book? (The conversion's files in my-data/output/ are kept.)",
    [
      { label: "Cancel", value: false },
      { label: "Remove", value: true, primary: true },
    ],
  );
  if (!ok) return;
  try {
    await api(`/reader/api/books/${state.book.id}/audio/delete`, {});
    state.audio = null;
    renderAudio();
  } catch (err) {
    showError(err);
  }
}

async function sentenceAudio(sentence, kind) {
  if (!state.book || !state.audio) return null;
  const data = await api(`/reader/api/books/${state.book.id}/audio/${kind}`, { sentence, chapter: state.chapter });
  return data.found ? data : null;
}

// This section handles reading aloud.
// The chapter shown is read sentence by sentence, with the book's own audio or with a voice.
// The book's audio comes from a linked conversion, each sentence found in its subtitles by /audio/sync.
// A voice reads each sentence once on the server, which keeps it (application/library/book_speech.py).
// The sentence read is highlighted, the pages turn with it, and the reading goes on into the next chapter.
// The speed is the audio's playback rate, so nothing is made again.

const READ_AHEAD = 3; // The voice reads this many sentences before they are reached.
const READ_SPEECH_KEPT = 40; // This many sentences read by the voice are kept in memory.
// The book's audio jumps to the next sentence found when it is further than this from the one read.
// What lies between is not the book's text, such as another chapter's when a table of contents is read.
const READ_JUMP_S = 4;
// A line of the chapter's text ends with these elements, as in chapter_text() of application/library/books/library.py.
// Both sides must cut the chapter into the same sentences.
const LINE_ENDS = "p, div, li, h1, h2, h3, h4, h5, h6, tr, blockquote, dd, dt, figcaption";
const SPOKEN = /[\p{L}\p{N}]/u; // A sentence without letters or digits (＊＊＊, ……) has nothing to read.

const READ = {
  open: false, // This says whether the bar is shown.
  playing: false,
  once: false, // This reads one sentence and stops, as the popup's ▶ Sentence does while the bar is closed.
  chapter: -1, // This is the chapter that `sentences` belong to.
  sentences: [], // Each sentence is {text, range}.
  index: -1, // This is the sentence being read, or about to be read.
  loaded: -1, // This is the sentence loaded in the audio element, to resume it where it was paused.
  spans: null, // This holds each sentence's span in the book's audio, [{track, start, end} | null], once known.
  syncs: new Map(), // This maps "<book>:<chapter>" to the promise of its spans.
  voices: null, // This holds {voices: [{id, label, paid}], default}.
  speech: new Map(), // This maps "<voice>\n<text>" to the promise of an object URL of its MP3.
  generation: null, // This tracks reading ahead of time as {state, done, total, error}.
  stored: null, // This holds {sentences, bytes} read by the voices so far.
  audio: null,
  track: -1, // This is the loaded track of the book's audio.
  advancing: false, // This says that the reading itself opened the next chapter.
  token: 0,
  frame: 0,
  turn: null, // When a sentence goes on to the next page, {page, at} turns it once that share of the sentence is read.
  genTimer: 0,
  message: "",
};

const readAudioUrl = (track) => `/reader/api/books/${state.book.id}/audio/${track}`;
const readSpeechKey = (voice, text) => `${voice}\n${text}`;

// The voice chosen for the language studied, else the default one (never a voice that uses credits).
function readVoice() {
  if (!READ.voices) return "";
  const chosen = (state.settings.read_voices || {})[STUDY.id];
  return READ.voices.voices.some((voice) => voice.id === chosen) ? chosen : READ.voices.default;
}

const readVoiceInfo = (id) => (READ.voices ? READ.voices.voices.find((voice) => voice.id === id) : null);

// "audio" (the book's own), "voice", or null when the book can't be read aloud.
function readSource() {
  if (state.audio && (state.settings.read_source !== "voice" || !readVoice())) return "audio";
  return readVoice() ? "voice" : null;
}

// This lists the sentences of the chapter shown, each with its range in the page, from text nodes without ruby annotations.
// A line break ends each line, and mining.js cuts them as the popup cuts a sentence.
function readSentences() {
  const nodes = [],
    starts = [];
  let text = "",
    line = null;
  const walker = document.createTreeWalker($("content"), NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, {
    acceptNode(node) {
      if (node.nodeType === Node.TEXT_NODE) return NodeFilter.FILTER_ACCEPT;
      if (node.matches("rt, rp")) return NodeFilter.FILTER_REJECT;
      return node.tagName === "BR" ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
    },
  });
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (node.nodeType !== Node.TEXT_NODE) {
      text += "\n";
      continue;
    }
    const block = node.parentElement.closest(LINE_ENDS);
    if (text && block !== line) text += "\n";
    line = block;
    nodes.push(node);
    starts.push(text.length);
    text += node.data;
  }
  const at = (offset) => {
    let lo = 0,
      hi = nodes.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (starts[mid] <= offset) lo = mid;
      else hi = mid - 1;
    }
    return { node: nodes[lo], at: Math.max(0, Math.min(offset - starts[lo], nodes[lo].data.length)) };
  };
  const sentences = [];
  if (!nodes.length || !window.MiningCatMining) return sentences;
  for (const [start, end] of MiningCatMining.sentenceSpans(text)) {
    const sentence = text.slice(start, end).replace(/\s+/g, " ").trim();
    if (!SPOKEN.test(sentence)) continue;
    const first = at(start),
      last = at(end - 1);
    const range = document.createRange();
    range.setStart(first.node, first.at);
    range.setEnd(last.node, Math.min(last.at + 1, last.node.data.length));
    sentences.push({ text: sentence, range });
  }
  return sentences;
}

// The sentences of the chapter shown, cut again when the chapter changed.
function readEnsureSentences() {
  if (READ.chapter === state.chapter && READ.sentences.length) return;
  READ.chapter = state.chapter;
  READ.sentences = readSentences();
  READ.spans = null;
  READ.index = -1;
  READ.loaded = -1;
}

const readRects = (index) =>
  [...READ.sentences[index].range.getClientRects()].filter((rect) => rect.width || rect.height);

// The page a sentence ends on (-1: not laid out).
function readEndPage(index) {
  const rects = readRects(index);
  return rects.length ? pageOfRect(rects[rects.length - 1]) : -1;
}

// The first sentence ending on the page shown or after (pages grow with the sentences).
function readFirstOnPage() {
  let lo = 0,
    hi = READ.sentences.length - 1;
  if (hi < 0) return -1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (readEndPage(mid) >= state.page) hi = mid;
    else lo = mid + 1;
  }
  return lo;
}

function readOnPage(index) {
  const rects = index >= 0 && index < READ.sentences.length ? readRects(index) : [];
  return rects.some((rect) => pageOfRect(rect) === state.page);
}

function paintRead() {
  if (!window.CSS || !CSS.highlights || !window.Highlight) return;
  const sentence = (READ.open || READ.playing) && READ.chapter === state.chapter && READ.sentences[READ.index];
  if (sentence) CSS.highlights.set("mc-read", new Highlight(sentence.range));
  else CSS.highlights.delete("mc-read");
}

// This shows the page where the sentence begins.
// When the sentence goes on to the next page, that page turns once the share of the sentence on the first page is read.
function readFollow() {
  READ.turn = null;
  if (READ.chapter !== state.chapter || READ.index < 0) return;
  const rects = readRects(READ.index);
  if (!rects.length) return;
  const first = pageOfRect(rects[0]),
    last = pageOfRect(rects[rects.length - 1]);
  if (first !== state.page) showPage(first);
  if (last > first)
    READ.turn = { page: first + 1, at: rects.filter((rect) => pageOfRect(rect) === first).length / rects.length };
}

function readTurn(share) {
  if (READ.turn && share >= READ.turn.at && state.page === READ.turn.page - 1) {
    showPage(READ.turn.page);
    READ.turn = null;
  }
}

function readSetIndex(index) {
  READ.index = index;
  paintRead();
  readFollow();
}

// The time span of each sentence of the chapter in the book's audio (asked once per chapter).
function readSpans() {
  const chapter = READ.chapter,
    key = `${state.book.id}:${chapter}`;
  if (!READ.syncs.has(key)) {
    const texts = READ.sentences.map((sentence) => sentence.text);
    const asked = api(`/reader/api/books/${state.book.id}/audio/sync`, { chapter, sentences: texts }).then(
      (data) => data.spans,
    );
    asked.catch(() => READ.syncs.delete(key));
    READ.syncs.set(key, asked);
  }
  return READ.syncs.get(key).then((spans) => {
    if (READ.chapter === chapter) READ.spans = spans;
    return spans;
  });
}

const readNextSpan = (from, step = 1) => {
  for (let spanIndex = from; READ.spans && spanIndex >= 0 && spanIndex < READ.spans.length; spanIndex += step)
    if (READ.spans[spanIndex]) return spanIndex;
  return -1;
};

// A sentence read by the voice: an object URL of its MP3 (the last ones kept in memory).
function readSpeech(text, voice = readVoice()) {
  const key = readSpeechKey(voice, text);
  if (!READ.speech.has(key)) {
    const book = state.book.id;
    const made = fetch(`/reader/api/books/${book}/speech/sentence`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
      body: JSON.stringify({ voice, text }),
    }).then(async (res) => {
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw Object.assign(new Error(data.error || `The voice couldn't read it (${res.status})`), {
          title: data.title || "Text-to-speech",
        });
      }
      const notice = res.headers.get("X-MiningCat-Notice");
      if (notice) MiningCatUI.toast(notice);
      return URL.createObjectURL(await res.blob());
    });
    made.catch(() => READ.speech.delete(key));
    READ.speech.set(key, made);
    for (const [old, url] of READ.speech) {
      if (READ.speech.size <= READ_SPEECH_KEPT) break;
      READ.speech.delete(old);
      url.then((objectUrl) => READ.audio.src !== objectUrl && URL.revokeObjectURL(objectUrl)).catch(() => {});
    }
  }
  return READ.speech.get(key);
}

function readForgetSpeech() {
  for (const url of READ.speech.values()) url.then((objectUrl) => URL.revokeObjectURL(objectUrl)).catch(() => {});
  READ.speech.clear();
}

// The next sentences read by the voice before they're reached, one after the other.
async function readAhead(index) {
  const voice = readVoice(),
    chapter = READ.chapter;
  for (let ahead = index + 1; ahead <= index + READ_AHEAD && ahead < READ.sentences.length; ahead++) {
    if (READ.chapter !== chapter || readVoice() !== voice) return;
    try {
      await readSpeech(READ.sentences[ahead].text, voice);
    } catch {
      return;
    }
  }
}

function readRate() {
  const rate = Number(state.settings.read_rate) || 1;
  return Math.min(2, Math.max(0.5, rate));
}

function renderReadRate() {
  const rate = readRate();
  $("read-rate").value = String(rate);
  $("read-rate-value").textContent = `${Number(rate.toFixed(2))}×`;
}

// The sentence read by the voice, for the card creator: the audio heard, as a data URL (read now if it wasn't yet).
async function readClip(text) {
  const blob = await (await fetch(await readSpeech(text))).blob();
  const data = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
  return { data, name: "sentence.mp3" };
}

// Who gives the card its sentence's audio: the voice reading the book aloud, else the book's own audio.
const readCardVoice = () => READ.open && readSource() === "voice";

function readStatus(message) {
  READ.message = message || "";
  renderReadBar();
}

// This reads from sentence `index` of the chapter shown onward.
// With `once`, only that sentence is read (the popup's ▶ with the bar closed), and errors are told by a toast.
// With `going`, the reading itself opened this chapter, so a chapter without any sentence found is passed over.
async function readAt(index, { once = false, going = false } = {}) {
  const token = ++READ.token;
  const audio = READ.audio;
  READ.once = once;
  READ.message = "";
  const fail = (message, kind = "error") =>
    once && !READ.open ? MiningCatUI.toast(message, kind) : readStatus(message);
  const source = readSource();
  if (!source) {
    fail("No voice reads this language: link the audio of a conversion in Settings › Audio.");
    return;
  }
  if (index < 0 || index >= READ.sentences.length) {
    // A chapter with nothing to read (a cover, a picture) passes the reading on to the next one.
    if (going && !once) readNextChapter(source === "audio");
    return;
  }
  READ.playing = true;
  renderReadBar();
  try {
    if (source === "audio") {
      const spans = READ.spans || (await readSpans());
      if (token !== READ.token) return;
      // With `once`, it is that sentence or none, neither the next one found nor the next chapter.
      const spanIndex = once ? (spans[index] ? index : -1) : readNextSpan(index);
      if (spanIndex < 0 && once) {
        readPause();
        fail("This sentence wasn't found in the book's audio.", "info");
        return;
      }
      if (spanIndex < 0) {
        // A chapter missing from the audio (a table of contents) passes the reading on to the next one.
        if (going || index > 0) readNextChapter(true);
        else {
          readPause();
          readStatus("This chapter wasn't found in the book's audio.");
        }
        return;
      }
      readSetIndex(spanIndex);
      if (READ.track !== spans[spanIndex].track) {
        audio.src = readAudioUrl(spans[spanIndex].track);
        READ.track = spans[spanIndex].track;
      }
      audio.currentTime = spans[spanIndex].start;
    } else {
      readSetIndex(index);
      const voice = readVoice();
      if (!READ.speech.has(readSpeechKey(voice, READ.sentences[index].text))) readStatus("The voice is reading…");
      const url = await readSpeech(READ.sentences[index].text, voice);
      if (token !== READ.token) return;
      READ.message = "";
      audio.src = url;
      READ.track = -1;
      readAhead(index);
    }
    READ.loaded = READ.index;
    audio.defaultPlaybackRate = readRate();
    audio.playbackRate = readRate();
    audio.preservesPitch = true;
    await audio.play();
    readTick();
  } catch (err) {
    if (token !== READ.token || err.name === "AbortError") return;
    readPause();
    fail(err.message || String(err));
  }
  renderReadBar();
}

function readPause() {
  READ.token++;
  READ.playing = false;
  if (READ.audio) READ.audio.pause();
  cancelAnimationFrame(READ.frame);
  READ.frame = 0;
  if (READ.once && !READ.open) {
    READ.once = false;
    paintRead();
  }
  renderReadBar();
}

// This follows the audio while it plays, highlighting the sentence whose time has come with the book's audio.
// It also turns the page in the middle of a sentence and opens the next track or chapter.
function readTick() {
  cancelAnimationFrame(READ.frame);
  READ.frame = 0;
  if (!READ.playing || READ.audio.paused) return;
  const audio = READ.audio,
    time = audio.currentTime;
  if (READ.track >= 0 && READ.spans && READ.chapter === state.chapter && !READ.advancing) {
    let lastIndex = READ.index;
    for (let spanIndex = lastIndex + 1; spanIndex < READ.spans.length; spanIndex++) {
      const span = READ.spans[spanIndex];
      if (!span) continue;
      if (span.track !== READ.track || span.start > time + 0.02) break;
      lastIndex = spanIndex;
    }
    if (lastIndex !== READ.index && !READ.once) {
      readSetIndex(lastIndex);
      READ.loaded = lastIndex;
    }
    const current = READ.spans[READ.index];
    if (current && time >= current.end) {
      const next = readNextSpan(READ.index + 1);
      if (READ.once) return readPause();
      const gap = next < 0 ? 0 : READ.spans[next].start - current.end;
      if (next < 0) readNextChapter(true);
      else if (READ.spans[next].track !== READ.track || gap > READ_JUMP_S || gap < -0.5) return readAt(next);
    }
    if (current) readTurn((time - current.start) / Math.max(0.01, current.end - current.start));
  } else if (READ.track < 0 && audio.duration) readTurn(time / audio.duration);
  READ.frame = requestAnimationFrame(readTick);
}

function readEnded() {
  if (!READ.playing) return;
  if (READ.once) return readPause();
  if (READ.track < 0) {
    if (READ.index + 1 < READ.sentences.length) readAt(READ.index + 1);
    else readNextChapter(false);
    return;
  }
  // This is the end of a track of the book's audio.
  const next = readNextSpan(READ.index + 1);
  if (next >= 0) readAt(next);
  else readNextChapter(false);
}

// The reading goes on with the next chapter, and with `keepAudio` the book's audio plays on meanwhile.
// That works because the next chapter usually follows in the same track.
function readNextChapter(keepAudio) {
  if (READ.advancing) return;
  if (!state.book || state.chapter !== READ.chapter || state.chapter >= state.book.chapters.length - 1) {
    readPause();
    readStatus(state.book && state.chapter >= state.book.chapters.length - 1 ? "The end of the book." : "");
    return;
  }
  if (!keepAudio && READ.audio) READ.audio.pause();
  READ.advancing = true;
  goTo(state.chapter + 1, { page: 0 });
}

// A chapter was rendered: its sentences are cut again; the reading goes on in it when it opened it.
async function readChapterShown() {
  const advancing = READ.advancing;
  READ.chapter = -1;
  READ.sentences = [];
  if (!READ.open && !READ.playing) {
    READ.advancing = false;
    return;
  }
  readEnsureSentences();
  if (!advancing) {
    if (READ.playing) readPause();
    paintRead();
    renderReadBar();
    return;
  }
  if (!READ.playing) {
    READ.advancing = false;
    return;
  }
  const audio = READ.audio;
  if (readSource() === "audio" && READ.track >= 0 && !audio.paused) {
    // The book's audio still plays and goes on from where it is when this chapter follows in the same track.
    const token = READ.token;
    try {
      await readSpans();
    } catch {
      // Otherwise the chapter is read again from its first sentence below.
    }
    READ.advancing = false;
    if (token !== READ.token) return;
    const first = readNextSpan(0);
    if (
      first >= 0 &&
      READ.spans[first].track === READ.track &&
      Math.abs(audio.currentTime - READ.spans[first].start) < 3
    ) {
      readSetIndex(first);
      READ.loaded = first;
      readTick();
      return;
    }
    await readAt(0, { going: true }); // A chapter missing from the audio is passed over.
    return;
  }
  READ.advancing = false;
  await readAt(0, { going: true });
}

function readTogglePlay() {
  if (!state.book) return;
  if (!READ.open) readOpen();
  if (READ.playing) return readPause();
  readEnsureSentences();
  if (!READ.sentences.length) return readStatus("Nothing to read on this page.");
  // When the reader went to another page meanwhile, reading starts from the first sentence of the page shown.
  if (!readOnPage(READ.index)) {
    READ.index = readFirstOnPage();
    READ.loaded = -1;
  }
  const audio = READ.audio;
  if (
    READ.loaded === READ.index &&
    audio.src &&
    !audio.ended &&
    readSource() === (READ.track >= 0 ? "audio" : "voice")
  ) {
    READ.token++;
    READ.playing = true;
    READ.once = false;
    audio.playbackRate = readRate();
    audio
      .play()
      .then(readTick)
      .catch((err) => readStatus(err.message));
    renderReadBar();
    return;
  }
  readAt(READ.index);
}

// The previous (step -1) or next (+1) sentence: read at once while reading, else only highlighted.
function readStep(step) {
  if (!state.book) return;
  if (!READ.open) readOpen();
  readEnsureSentences();
  if (!READ.sentences.length) return;
  let index = READ.index < 0 || !readOnPage(READ.index) ? readFirstOnPage() : READ.index + step;
  if (readSource() === "audio" && READ.spans) {
    const found = readNextSpan(index, step);
    if (found >= 0) index = found;
  }
  if (index >= READ.sentences.length) {
    if (READ.playing) readNextChapter(false);
    return;
  }
  index = Math.max(0, index);
  if (READ.playing) {
    readAt(index);
    return;
  }
  READ.loaded = -1;
  readSetIndex(index);
  renderReadBar();
}

// The sentence of a word looked up (the popup's ▶ button), read: from there on while the bar is shown, else alone.
async function readFrom(node, text) {
  if (!state.book) return;
  readEnsureSentences();
  const hits = READ.sentences
    .map((sentence, index) => [sentence, index])
    .filter(([sentence]) => sentence.range.intersectsNode(node));
  const wanted = text.replace(/\s+/g, " ").trim();
  const hit = hits.find(([sentence]) => sentence.text.includes(wanted) || wanted.includes(sentence.text)) || hits[0];
  if (!hit) throw new Error("This sentence couldn't be found on the page.");
  await readAt(hit[1], { once: !READ.open });
}

async function readLoadVoices() {
  const book = state.book.id;
  try {
    const data = await api(`/reader/api/books/${book}/speech`);
    if (!state.book || state.book.id !== book) return;
    READ.voices = { voices: data.voices, default: data.default };
    READ.stored = data.stored;
    READ.generation = data.generation;
    if (data.generation && data.generation.state === "running") readPollGeneration();
  } catch {
    READ.voices = { voices: [], default: "" };
  }
  renderReadSources();
  renderReadBar();
}

function readOpen() {
  READ.open = true;
  readEnsureSentences();
  if (READ.index < 0 || !readOnPage(READ.index)) READ.index = readFirstOnPage();
  paintRead();
  renderReadBar();
}

function readClose() {
  readPause();
  READ.open = false;
  READ.message = "";
  paintRead();
  renderReadBar();
}

// Everything of the book left (another book opened, the library shown).
function readReset() {
  readPause();
  clearTimeout(READ.genTimer);
  READ.open = false;
  READ.once = false;
  READ.advancing = false;
  READ.chapter = -1;
  READ.sentences = [];
  READ.spans = null;
  READ.index = -1;
  READ.loaded = -1;
  READ.track = -1;
  READ.syncs.clear();
  READ.voices = null;
  READ.generation = null;
  READ.stored = null;
  READ.message = "";
  readForgetSpeech();
  if (READ.audio) READ.audio.removeAttribute("src");
  paintRead();
  renderReadBar();
}

// Who reads changed: the book's audio or another voice.
function readSourceChanged() {
  const wasPlaying = READ.playing;
  readPause();
  READ.loaded = -1;
  READ.track = -1;
  if (READ.audio) READ.audio.removeAttribute("src");
  if (wasPlaying && READ.index >= 0) readAt(READ.index);
  renderReadBar();
}

function renderReadSources() {
  const select = $("read-source");
  const options = [];
  if (state.audio) options.push(new Option("Book audio", "audio"));
  if (READ.voices) {
    for (const voice of READ.voices.voices) {
      options.push(new Option(voice.paid ? `${voice.label} (uses credits)` : voice.label, `voice:${voice.id}`));
    }
  }
  select.replaceChildren(...options);
  const source = readSource();
  select.value = source === "audio" ? "audio" : `voice:${readVoice()}`;
  select.disabled = options.length < 2;
}

function renderReadBar() {
  const bar = $("read-bar");
  if (!bar) return;
  bar.hidden = !READ.open;
  $("read-btn").classList.toggle("text-primary", READ.open);
  $("read-btn").setAttribute("aria-pressed", String(READ.open));
  const icon = $("read-play").querySelector("i");
  icon.className = `bi ${READ.playing ? "bi-pause-fill" : "bi-play-fill"}`;
  $("read-play").title = READ.playing ? "Pause (Space, P)" : "Play (Space, P)";
  $("read-play").setAttribute("aria-label", READ.playing ? "Pause" : "Play");
  renderReadRate();
  const source = readSource();
  $("read-ahead").hidden = source !== "voice";
  const generation = READ.generation;
  const running = Boolean(generation && generation.state === "running");
  $("read-ahead-stop").hidden = !running;
  $("read-ahead-delete").disabled = !READ.stored || !READ.stored.sentences;
  for (const button of document.querySelectorAll("[data-ahead=chapter], [data-ahead=book]")) button.disabled = running;
  let status = READ.message;
  if (!status && running) status = `Reading ahead: ${generation.done} / ${generation.total || "…"} sentences`;
  else if (!status && generation && generation.state === "error") status = `Reading ahead stopped: ${generation.error}`;
  else if (!status && !source && READ.voices) status = "No voice reads this language, and the book has no audio.";
  $("read-status").textContent = status;
  $("read-status").title = status;
  if ("mediaSession" in navigator && state.book && READ.open) {
    navigator.mediaSession.playbackState = READ.playing ? "playing" : "paused";
  }
}

function readPollGeneration() {
  clearTimeout(READ.genTimer);
  const book = state.book && state.book.id;
  if (!book) return;
  api(`/reader/api/books/${book}/speech/generate`)
    .then((data) => {
      if (!state.book || state.book.id !== book) return;
      READ.generation = data.generation;
      READ.stored = data.stored;
      renderReadBar();
      if (data.generation && data.generation.state === "running") READ.genTimer = setTimeout(readPollGeneration, 1500);
    })
    .catch(() => {});
}

// The chapter shown, or the whole book, read by the voice ahead of time (on the server, in the background).
async function readAheadOfTime(what) {
  const voice = readVoice();
  if (!voice) return;
  const chapters = what === "chapter" ? [state.chapter] : null;
  const info = readVoiceInfo(voice);
  if (info && info.paid) {
    const chars = what === "chapter" ? state.book.chapters[state.chapter].chars : state.book.total_chars;
    const ok = await showDialog(
      "Read ahead of time",
      `${info.label} uses credits: reading ${what === "chapter" ? "this chapter" : "the whole book"} ahead of time takes about ${chars.toLocaleString(UI_LOCALE)} characters of them. Go on?`,
      [
        { label: "Cancel", value: false },
        { label: "Read it", value: true, primary: true },
      ],
    );
    if (!ok) return;
  }
  try {
    READ.generation = (await api(`/reader/api/books/${state.book.id}/speech/generate`, { voice, chapters })).generation;
    READ.message = "";
    renderReadBar();
    readPollGeneration();
  } catch (err) {
    showError(err);
  }
}

async function readDeleteSpeech() {
  const ok = await showDialog(
    "Delete the voices' audio",
    `Delete the ${READ.stored.sentences.toLocaleString(UI_LOCALE)} sentences of this book read by the voices (${(READ.stored.bytes / 1e6).toFixed(1)} MB)? They're read again when they're played.`,
    [
      { label: "Cancel", value: false },
      { label: "Delete", value: true, primary: true },
    ],
  );
  if (!ok) return;
  try {
    readPause();
    READ.stored = (await api(`/reader/api/books/${state.book.id}/speech/delete`, {})).stored;
    READ.generation = null;
    readForgetSpeech();
    READ.loaded = -1;
    renderReadBar();
  } catch (err) {
    showError(err);
  }
}

function wireReadAloud() {
  READ.audio = new Audio();
  READ.audio.preload = "auto";
  READ.audio.addEventListener("ended", readEnded);
  READ.audio.addEventListener("play", readTick);
  READ.audio.addEventListener("error", () => {
    if (READ.playing && READ.audio.getAttribute("src")) {
      readPause();
      readStatus("The audio couldn't be played.");
    }
  });
  $("read-btn").addEventListener("click", () => (READ.open ? readClose() : readOpen()));
  $("read-play").addEventListener("click", readTogglePlay);
  $("read-prev").addEventListener("click", () => readStep(-1));
  $("read-next").addEventListener("click", () => readStep(1));
  $("read-close").addEventListener("click", readClose);
  // The speed changes while the slider is moved, and is saved when it's let go.
  const setRate = (rate, save) => {
    state.settings.read_rate = rate;
    READ.audio.playbackRate = readRate();
    READ.audio.defaultPlaybackRate = readRate();
    renderReadRate();
    if (save) saveSettings();
  };
  $("read-rate").addEventListener("input", (event) => setRate(Number(event.target.value), false));
  $("read-rate").addEventListener("change", (event) => setRate(Number(event.target.value), true));
  $("read-rate").addEventListener("dblclick", () => setRate(1, true));
  $("read-source").addEventListener("change", (event) => {
    const value = event.target.value;
    if (value === "audio") state.settings.read_source = "audio";
    else {
      state.settings.read_source = "voice";
      state.settings.read_voices = { ...(state.settings.read_voices || {}), [STUDY.id]: value.slice(6) };
    }
    saveSettings();
    readSourceChanged();
  });
  for (const button of document.querySelectorAll("[data-ahead]")) {
    button.addEventListener("click", () => {
      const what = button.dataset.ahead;
      if (what === "stop") {
        api(`/reader/api/books/${state.book.id}/speech/generate/cancel`, {}).then(readPollGeneration).catch(showError);
      } else if (what === "delete") readDeleteSpeech();
      else readAheadOfTime(what);
    });
  }
  $("set-read-pause").addEventListener("change", (event) => {
    state.settings.read_pause = event.target.checked;
    saveSettings();
  });
  // With the bar shown, a click on a sentence reads from there, when a click doesn't look words up.
  $("content").addEventListener("click", (event) => {
    // Shift + click looks a word up when words are looked up with Shift.
    if (!READ.open || (state.settings.lookup || "click") === "click" || event.shiftKey || event.target.closest("a"))
      return;
    if (window.getSelection && String(window.getSelection())) return;
    const pos = document.caretPositionFromPoint
      ? document.caretPositionFromPoint(event.clientX, event.clientY)
      : document.caretRangeFromPoint?.(event.clientX, event.clientY);
    const node = pos && (pos.offsetNode || pos.startContainer);
    const offset = pos && (pos.offset ?? pos.startOffset);
    if (!node || node.nodeType !== Node.TEXT_NODE) return;
    readEnsureSentences();
    const index = READ.sentences.findIndex((sentence) => sentence.range.isPointInRange(node, offset));
    if (index >= 0) readAt(index);
  });
  if ("mediaSession" in navigator) {
    const handlers = {
      play: () => !READ.playing && readTogglePlay(),
      pause: () => READ.playing && readPause(),
      previoustrack: () => readStep(-1),
      nexttrack: () => readStep(1),
    };
    for (const [action, handler] of Object.entries(handlers)) {
      try {
        navigator.mediaSession.setActionHandler(action, handler);
      } catch {
        // The browser has no such action.
      }
    }
  }
}

// This section handles input.

function isEditing(target) {
  return target && (target.closest("input, select, textarea") || target.isContentEditable);
}

function wireReading() {
  $("zone-left").addEventListener("click", leftAction);
  $("zone-right").addEventListener("click", rightAction);
  $("toc-btn").addEventListener("click", () => togglePanel("toc-panel"));
  $("i1-btn").addEventListener("click", () => togglePanel("i1-panel"));
  if (window.MiningCatMining) MiningCatMining.onAnalysis(showComprehension);
  $("settings-btn").addEventListener("click", () => togglePanel("settings-panel"));
  $("back").addEventListener("click", (event) => {
    event.preventDefault();
    saveNow();
    goToLibrary((state.book && state.places[`book:${state.book.id}`]) || null); // This goes back to the folder the book is in.
  });

  // Internal links (notes, cross references) jump inside the book.
  $("content").addEventListener("click", (event) => {
    const link = event.target.closest("a[data-chapter]");
    if (!link) return;
    event.preventDefault();
    goTo(Number(link.dataset.chapter), link.dataset.anchor ? { anchor: link.dataset.anchor } : { page: 0 });
  });

  document.addEventListener("keydown", (event) => {
    const slider =
      event.key === " " && event.target && event.target.matches && event.target.matches("input[type=range]");
    if (
      $("reading").hidden ||
      (isEditing(event.target) && !slider) ||
      event.ctrlKey ||
      event.metaKey ||
      event.altKey ||
      MiningCatUI.isModalOpen()
    )
      return;
    // Shift + arrows read the previous or next sentence aloud, the next one being on the left in vertical books.
    if (event.shiftKey && ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) {
      event.preventDefault();
      const forward =
        event.key === "ArrowDown" ||
        (event.key === "ArrowRight" && !state.vertical) ||
        (event.key === "ArrowLeft" && state.vertical);
      readStep(forward ? 1 : -1);
      return;
    }
    // Space plays or pauses the reading aloud while its bar is open, even with the speed slider focused, else it turns the page.
    if (event.key === " " && !event.shiftKey && READ.open) {
      event.preventDefault();
      readTogglePlay();
      return;
    }
    const keys = {
      ArrowLeft: leftAction,
      ArrowRight: rightAction,
      ArrowDown: next,
      ArrowUp: prev,
      PageDown: next,
      PageUp: prev,
      " ": event.shiftKey ? prev : next,
      Home: () => goTo(state.chapter, { page: 0 }),
      End: () => goTo(state.chapter, { end: true }),
      t: () => togglePanel("toc-panel"),
      s: () => togglePanel("settings-panel"),
      r: () => togglePanel("i1-panel"),
      p: readTogglePlay,
      P: readTogglePlay,
      Escape: () => {
        if (panelOpen()) togglePanel("toc-panel", false);
        else $("back").click();
      },
    };
    const action = keys[event.key];
    if (!action) return;
    event.preventDefault();
    action();
  });

  // One page per wheel gesture.
  let wheelLock = 0;
  $("stage").addEventListener(
    "wheel",
    (event) => {
      if (event.target.closest(".offcanvas")) return;
      event.preventDefault();
      const now = Date.now();
      const delta = Math.abs(event.deltaY) > Math.abs(event.deltaX) ? event.deltaY : event.deltaX;
      if (now < wheelLock || Math.abs(delta) < 4) return;
      wheelLock = now + 280;
      if (delta > 0) next();
      else prev();
    },
    { passive: false },
  );

  // Swipes on touch screens.
  let touch = null;
  $("stage").addEventListener("pointerdown", (event) => {
    if (event.pointerType === "touch") touch = { x: event.clientX, y: event.clientY, t: Date.now() };
  });
  $("stage").addEventListener("pointerup", (event) => {
    if (!touch || event.pointerType !== "touch") return;
    const dx = event.clientX - touch.x,
      dy = event.clientY - touch.y;
    const quick = Date.now() - touch.t < 600;
    touch = null;
    if (!quick || Math.abs(dx) < 45 || Math.abs(dx) < Math.abs(dy)) return;
    if (window.getSelection && String(window.getSelection())) return;
    if (dx < 0) rightAction();
    else leftAction();
  });

  let resizeTimer = null;
  new ResizeObserver(() => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(relayout, 120);
  }).observe($("viewport"));

  window.addEventListener("pagehide", saveNow);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) saveNow();
  });
}

function wireLibrary() {
  const input = $("book-input");
  $("add-books").addEventListener("click", () => input.click());
  input.addEventListener("change", () => {
    const files = [...input.files];
    input.value = "";
    addBooks(files);
  });
  const folderInput = $("folder-files");
  $("add-folder").addEventListener("click", () => folderInput.click());
  folderInput.addEventListener("change", () => {
    const files = [...folderInput.files];
    folderInput.value = "";
    if (files.length) addFolders(treeOfPaths(files));
  });
  const drop = $("lib-drop");
  const over = ["border-primary", "bg-primary-subtle"];
  // Only files from outside the page count, since Chrome attaches a dragged cover's picture as a file that would be imported again.
  const outsideFiles = (event) =>
    event.dataTransfer.types.includes("Files") && !state.dragging && !event.dataTransfer.types.includes(DRAG_TYPE);
  window.addEventListener("dragover", (event) => event.preventDefault());
  window.addEventListener("drop", (event) => event.preventDefault());

  // A book or folder dragged onto a folder goes in it, and onto "Library" it leaves its folders.
  // A picture dragged onto a picture makes an album.
  const targetOf = (event) => event.target.closest?.(".mc-folder-target, .mc-merge-target");
  const clearTargets = (except) => {
    for (const target of document.querySelectorAll(".mc-drop-over"))
      if (target !== except) target.classList.remove("mc-drop-over");
  };
  // Files from outside go into the folder they're dropped on (a folder of the path too), else into the folder shown.
  const folderOf = (event) => event.target.closest?.(".mc-folder-target");
  document.addEventListener("dragover", (event) => {
    if (outsideFiles(event)) {
      const target = folderOf(event);
      clearTargets(target);
      target?.classList.add("mc-drop-over");
      drop.classList.toggle(over[0], !target && drop.contains(event.target));
      drop.classList.toggle(over[1], !target && drop.contains(event.target));
      return;
    }
    const target = accepts(targetOf(event), state.dragging) ? targetOf(event) : null;
    clearTargets(target);
    if (!target) return;
    event.dataTransfer.dropEffect = "move";
    target.classList.add("mc-drop-over");
  });
  document.addEventListener("dragleave", (event) => {
    if (!event.relatedTarget) {
      clearTargets(null);
      drop.classList.remove(...over);
    }
  });
  document.addEventListener("dragend", () => clearTargets(null));
  document.addEventListener("drop", (event) => {
    clearTargets(null);
    drop.classList.remove(...over);
    if (outsideFiles(event)) {
      const target = folderOf(event);
      if (target) addDropped(event.dataTransfer, target.dataset.folder || null);
      else if (drop.contains(event.target)) addDropped(event.dataTransfer, state.folder);
      return;
    }
    const target = targetOf(event),
      drag = state.dragging;
    state.dragging = null;
    if (!accepts(target, drag)) return;
    if (target.dataset.folder !== undefined) moveItems([drag.key], target.dataset.folder || null);
    else addToAlbum(drag.key, target.dataset.merge);
  });

  // Another order starts from its natural direction, the last read first or A to Z.
  $("lib-sort").addEventListener("change", (event) => {
    Object.assign(state.settings, { library_sort: event.target.value, library_reversed: false });
    saveSettings();
    showLibrary();
  });
  $("lib-order").addEventListener("click", () => {
    state.settings.library_reversed = !state.settings.library_reversed;
    saveSettings();
    showLibrary();
  });

  $("new-folder").addEventListener("click", newFolder);
  $("folder-rename").addEventListener("click", renameFolder);
  $("folder-delete").addEventListener("click", deleteFolder);

  // Ctrl+V (⌘V): the images (or files) of the clipboard are imported, no need to save them first.
  document.addEventListener("paste", (pasteEvent) => {
    if ($("library").hidden || isEditing(pasteEvent.target) || MiningCatUI.isModalOpen()) return;
    const files = [...(pasteEvent.clipboardData?.files || [])].map(pastedFile);
    if (!files.length) return;
    pasteEvent.preventDefault();
    const imported = (file) =>
      !file.type.startsWith("image/") || state.imageExtensions.includes(file.name.split(".").pop().toLowerCase());
    const refused = files.filter((file) => !imported(file));
    if (refused.length) {
      showDialog(
        "Some pictures could not be imported",
        `${refused.map((file) => file.type).join(", ")}: not a supported image format ` +
          `(supported: ${state.imageExtensions.join(", ")}).`,
      );
    }
    addBooks(files.filter(imported));
  });
}

// This section handles routing.

async function route() {
  const match = location.pathname.match(/^\/reader\/([0-9a-f]{16})\/?$/);
  try {
    if (match) await openBook(match[1]);
    else await showLibrary();
  } catch (err) {
    await showError(err);
    if (match) {
      history.replaceState({}, "", "/reader/");
      showLibrary();
    }
  }
}

async function init() {
  state.settings = await api("/reader/api/settings");
  applyTheme();
  syncSettingsForm();
  wireLibrary();
  wireReading();
  wireSettings();
  wireReadAloud();
  if (window.MiningCatMining) {
    MiningCatMining.attach($("content"), {
      getLanguage: effectiveLanguage,
      getSource: () => (state.book ? state.book.title : ""),
      getMode: () => state.settings.lookup || "click",
      isVertical: () => state.vertical,
      hasAudio: () => Boolean(state.audio) || readCardVoice(),
      sentenceAudio: (text) => sentenceAudio(text, "find"),
      sentenceClip: (text) =>
        readCardVoice()
          ? readClip(text)
          : sentenceAudio(text, "clip").then((clip) => (clip ? { data: clip.data, name: clip.name } : null)),
      // The popup's ▶ reads the sentence aloud with the book's audio or a voice, and goes on from there while the bar is shown.
      canPlaySentence: () => Boolean(state.book && readSource()),
      playSentence: (text, node) => readFrom(node, text),
      playSentenceLabel: () => (READ.open ? "Read from here" : "Sentence"),
      onLookup: () => {
        if (READ.playing && !READ.once && state.settings.read_pause !== false) readPause();
      },
    });
  }
  window.addEventListener("popstate", () => {
    saveNow();
    route();
  });
  route();
}

document.addEventListener("DOMContentLoaded", init);

// This is exposed for debugging and tests.
window.MiningCatReader = { state: state, read: READ, goTo, next, prev, pageOfOffset, offsetForPage, readSentences };
