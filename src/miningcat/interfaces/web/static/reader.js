// MiningCat Reader - library + paginated reader (horizontal or vertical text).
//
// Pagination uses CSS multi-column layout, like ttu / epub.js: the chapter is laid out in columns
// exactly one page wide (horizontal) or one page tall (vertical-rl, where columns stack downwards),
// and turning a page translates the content by one column.
//
// The reading position is a character offset inside the chapter (text nodes, ruby annotations
// excluded), so it survives font, size, margin or writing-mode changes and window resizes.
"use strict";

const $ = (id) => document.getElementById(id);

// The language studied (see application/study_language.py): {id, name, tag, tags: [{tag, label}]}.
const STUDY = JSON.parse(document.body.dataset.study || "null");
const GAP = 48; // px between columns (never visible: it falls outside the viewport)
const SAVE_DELAY = 700; // ms

const R = {
  settings: null,
  book: null,
  prefs: {},
  progress: {},
  chapter: 0,
  page: 0,
  pages: 1,
  offset: 0, // character offset of the first character of the current page
  chapterCache: new Map(),
  index: null, // text index of the rendered chapter
  vertical: false,
  step: 0, // px per page
  charsBefore: [], // cumulative chapter sizes
  saveTimer: null,
  token: 0,
  audio: null, // {tracks, names} when the book has the audio of a MiningCat conversion
  folder: null, // the folder of the library shown (null: the library itself)
  folders: {}, // the folders of the library, {id: {name}}
  imageExtensions: [], // the pictures imported as comics of one page
  bookExtensions: [],
  places: {}, // the folder of each book and comic sorted, {"book:<id>": folder id}
  items: {}, // the books and comics of the library, {"book:<id>": book}
  dragging: null, // what is dragged in the library: {key, image}
};

// ---------------------------------------------------------------- API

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

// ---------------------------------------------------------------- settings & theme

// The reader's own theme while a book is read; the library follows the site's day / night (theme.js).
function applyTheme() {
  MiningCatTheme.set(R.book ? R.settings.theme : "auto");
}

let settingsTimer = null;
function saveSettings() {
  clearTimeout(settingsTimer);
  settingsTimer = setTimeout(() => api("/reader/api/settings", R.settings).catch(() => {}), 400);
}

// ---------------------------------------------------------------- library

function placeholderColor(text) {
  let h = 0;
  for (const ch of text) h = (h * 31 + ch.codePointAt(0)) % 360;
  return `hsl(${h} 45% 42%)`;
}

async function showLibrary() {
  readReset();
  R.book = null;
  applyTheme();
  if (window.MiningCatMining) MiningCatMining.clearColours();
  $("reading").hidden = true;
  $("library").hidden = false;
  const [{ books, extensions }, comics, folders] = await Promise.all([
    api("/reader/api/books"),
    api("/reader/api/comics"),
    api("/reader/api/folders"),
  ]);
  R.folders = folders.folders;
  R.places = folders.items;
  R.folder = new URLSearchParams(location.search).get("folder");
  if (R.folder && !R.folders[R.folder]) {
    R.folder = null;
    history.replaceState({}, "", "/reader/");
  }
  // pictures are imported as comics of one page
  R.comicExtensions = [...comics.extensions, ...comics.images];
  R.imageExtensions = comics.images;
  R.bookExtensions = extensions;
  const upper = (list) => list.map((e) => e.toUpperCase()).join(", ");
  $("lib-formats").textContent =
    `Supported formats: ${upper(extensions)}; ` +
    `comics and manga: ${upper(comics.extensions)}; images: ${upper(comics.images)} (their text is read by OCR). ` +
    "Books are stored in the project's my-data/library/ folder.";
  $("book-input").accept = [...extensions, ...R.comicExtensions].map((e) => `.${e}`).join(",");
  // books and comics together, in the order chosen; the folders first, by name
  const items = sortItems([
    ...books.map((b) => ({ ...b, kind: "book" })),
    ...comics.comics.map((c) => ({ ...c, kind: "comic" })),
  ]);
  syncSort();
  R.items = Object.fromEntries(items.map((item) => [itemKey(item), item]));
  const here = items.filter((item) => (R.places[itemKey(item)] || null) === R.folder);
  // what each folder holds: its books and comics, and its folders
  const counts = {};
  for (const item of items) {
    const f = R.places[itemKey(item)];
    if (f) counts[f] = (counts[f] || 0) + 1;
  }
  for (const f of Object.values(R.folders)) if (f.parent) counts[f.parent] = (counts[f.parent] || 0) + 1;
  const shownFolders = subfolders(R.folder);
  if (R.settings.library_sort === "title" && R.settings.library_reversed) shownFolders.reverse();
  const folderCards = shownFolders.map(([id, f]) => folderCard(id, f, counts[id] || 0));
  $("book-grid").replaceChildren(
    ...folderCards,
    ...here.map((item) => (item.kind === "comic" ? comicCard(item) : bookCard(item))),
  );
  document.title = R.folder ? `${R.folders[R.folder].name} · MiningCat Reader` : "MiningCat Reader";
  $("folder-bar").hidden = !R.folder;
  if (R.folder) renderPath();
  $("lib-empty").hidden = Boolean(R.folder) || items.length > 0 || folderCards.length > 0;
  $("folder-empty").hidden = !R.folder || here.length > 0 || folderCards.length > 0;
  loadComprehension(here.filter((item) => item.kind === "book" || item.kind === "comic"));
}

// The library's order: the last read first (then the last added), or by title (chapter 2 before chapter 10);
// reversed: the oldest first, or Z to A.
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
    R.settings.library_sort === "title"
      ? (a, b) => a.title.localeCompare(b.title, undefined, { numeric: true, sensitivity: "base" })
      : (a, b) => (b.opened || 0) - (a.opened || 0) || (b.added || 0) - (a.added || 0);
  return items.sort(R.settings.library_reversed ? (a, b) => order(b, a) : order);
}

function syncSort() {
  const sort = R.settings.library_sort === "title" ? "title" : "recent";
  const [icon, label] = SORT_ORDERS[sort][R.settings.library_reversed ? 1 : 0];
  $("lib-sort").value = sort;
  $("lib-order").querySelector("i").className = `bi ${icon}`;
  $("lib-order").title = `${label} (click to reverse)`;
  $("lib-order").setAttribute("aria-label", label);
}

// ---------------------------------------------------------------- folders

// "book:<id>", "comic:<id>" or "folder:<id>"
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
  return Object.entries(R.folders)
    .filter(([, f]) => (f.parent || null) === parent)
    .sort(([, a], [, b]) => a.name.localeCompare(b.name, undefined, { numeric: true }));
}

// All the folders, each followed by its own: [{id, name, depth}].
function folderTree(parent = null, depth = 0) {
  return subfolders(parent).flatMap(([id, f]) => [{ id, name: f.name, depth }, ...folderTree(id, depth + 1)]);
}

// Whether the folder `folder` is `ancestor` or one of its folders, at any depth (null: the library, in none).
function isInside(folder, ancestor) {
  for (let id = folder, steps = 0; id && steps < 1000; id = R.folders[id]?.parent, steps++) {
    if (id === ancestor) return true;
  }
  return false;
}

// Where a book, a comic or a folder is (null: in the library).
function placeOf(key) {
  return key.startsWith("folder:") ? R.folders[key.slice(7)]?.parent || null : R.places[key] || null;
}

// Library › Folder › Folder: the folders above can be opened, and take the books dropped on them.
function renderPath() {
  const path = [];
  for (let id = R.folder; id && !path.includes(id); id = R.folders[id]?.parent) path.unshift(id);
  const crumb = (id, name, current) => {
    const li = node("li", `breadcrumb-item text-truncate${current ? " active fw-semibold text-body" : ""}`);
    if (current) {
      li.setAttribute("aria-current", "page");
      li.innerHTML = '<i class="bi bi-folder2-open text-primary-emphasis me-1" aria-hidden="true"></i>';
      li.append(name);
      return li;
    }
    const a = node("a", "mc-folder-target rounded px-1", name);
    a.href = libraryUrl(id);
    a.dataset.folder = id || "";
    a.title = "Drop a book here to move it there";
    a.addEventListener("click", (e) => {
      e.preventDefault();
      goToLibrary(id);
    });
    li.append(a);
    return li;
  };
  $("folder-path").replaceChildren(
    crumb(null, "Library", false),
    ...path.map((id, i) => crumb(id, R.folders[id].name, i === path.length - 1)),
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
    // a folder never goes into itself, nor into one of its folders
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
    ...folderTree().map((f) => entry(f.id, f.name, f.depth + 1, "bi-folder2")),
  );
  MiningCatUI.showModal(modal);
}

// Whether what is dragged can be dropped on `target`: a book into another folder, a folder into another folder (never
// into itself or its own folders), a picture onto another picture or an album.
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
  const image = R.items[imageKey],
    album = R.items[albumKey];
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
    $("folder-form").onsubmit = (e) => {
      e.preventDefault();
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
    await api("/reader/api/folders", { name, parent: R.folder });
  } catch (err) {
    showError(err);
  }
  showLibrary();
}

async function renameFolder() {
  const id = R.folder;
  const name = await askFolderName("Rename folder", R.folders[id].name, "Rename");
  if (!name) return;
  try {
    await api(`/reader/api/folders/${id}`, { name });
  } catch (err) {
    showError(err);
  }
  showLibrary();
}

async function deleteFolder() {
  const id = R.folder;
  const parent = R.folders[id].parent || null;
  const where = parent ? `goes up into “${R.folders[parent].name}”` : "goes back to the library";
  const ok = await showDialog(
    "Delete folder",
    `Delete the folder “${R.folders[id].name}”? What it holds (books and folders) ${where}.`,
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
function draggable(a, key, image = false) {
  a.draggable = true;
  a.addEventListener("dragstart", (e) => {
    e.dataTransfer.setData(DRAG_TYPE, key);
    e.dataTransfer.effectAllowed = "move";
    R.dragging = { key, image };
    a.classList.add("mc-dragging");
  });
  a.addEventListener("dragend", () => {
    a.classList.remove("mc-dragging");
    R.dragging = null;
  });
}

// The round button on a cover that moves it, without dragging it.
function moveButton(key, title) {
  const move = node("button", "btn btn-sm btn-dark rounded-circle position-absolute top-0 start-0 m-1 mc-delete");
  move.type = "button";
  move.innerHTML = '<i class="bi bi-folder-symlink" aria-hidden="true"></i>';
  move.title = "Move to a folder";
  move.setAttribute("aria-label", `Move ${title} to a folder`);
  move.addEventListener("click", (e) => {
    e.preventDefault();
    chooseFolder(key, title);
  });
  return move;
}

// A folder: opened on click, books and folders dropped on it go in; dragged itself into another folder.
function folderCard(id, folder, count) {
  const a = node("a", "mc-cover mc-folder-target d-block position-relative rounded text-reset text-decoration-none");
  a.href = libraryUrl(id);
  a.dataset.folder = id;
  draggable(a, `folder:${id}`);
  const box = node("div", "ratio rounded overflow-hidden shadow-sm bg-body-tertiary mb-2");
  box.style.setProperty("--bs-aspect-ratio", "150%");
  const icon = node("div", "d-flex align-items-center justify-content-center text-primary-emphasis mc-folder-cover");
  icon.innerHTML = '<i class="bi bi-folder2" aria-hidden="true"></i>';
  box.append(icon);
  const name = node("div", "fw-semibold small text-truncate", folder.name);
  name.title = folder.name;
  a.append(
    box,
    name,
    node("div", "small text-body-secondary", count === 1 ? "1 item" : `${count} items`),
    moveButton(`folder:${id}`, folder.name),
  );
  a.addEventListener("click", (e) => {
    if (e.target.closest(".mc-delete")) return;
    e.preventDefault();
    goToLibrary(id);
  });
  const col = node("div", "col");
  col.append(a);
  return col;
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// A book or a comic in the library (a column of the grid): its cover, title, reading progress and remove button.
// cover: the image's URL, else the title is written on a colour. comprehension: shown under it (see loadComprehension).
// item: {kind, id, title}, dragged into the folders.
function libraryCard({ href, cover, title, language, about, percent, comprehension, remove, item }) {
  const a = node("a", "mc-cover d-block position-relative text-reset text-decoration-none");
  a.href = href;
  draggable(a, itemKey(item), Boolean(item.image));
  // a picture dropped on a picture or an album becomes its next page
  if (item.image || item.album) {
    a.classList.add("mc-merge-target");
    a.dataset.merge = itemKey(item);
  }
  const box = node("div", "ratio rounded overflow-hidden shadow-sm bg-body-tertiary mb-2");
  box.style.setProperty("--bs-aspect-ratio", "150%");
  if (cover) {
    const img = node("img", "object-fit-cover");
    img.src = cover;
    img.alt = "";
    img.draggable = false; // the whole card is dragged, not its picture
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
  del.addEventListener("click", (e) => {
    e.preventDefault();
    remove();
  });
  a.append(box, name, meta, bar, del);
  if (R.folder || Object.keys(R.folders).length) a.append(moveButton(itemKey(item), title));
  if (comprehension) {
    const comp = node("div", "small text-body-secondary");
    comp.dataset.comprehension = itemKey(item);
    a.append(comp);
  }
  const col = node("div", "col");
  col.append(a);
  return col;
}

function bookCard(b) {
  const col = libraryCard({
    href: `/reader/${b.id}`,
    cover: b.cover,
    title: b.title,
    language: b.language,
    percent: b.percent,
    comprehension: true,
    item: b,
    about: [b.author, b.format.toUpperCase()].filter(Boolean).join(" · "),
    remove: async () => {
      const ok = await showDialog("Remove book", `Remove “${b.title}” and its reading progress from the library?`, [
        { label: "Cancel", value: false },
        { label: "Remove", value: true, primary: true },
      ]);
      if (!ok) return;
      try {
        await api(`/reader/api/books/${b.id}/delete`, {});
        showLibrary();
      } catch (err) {
        showError(err);
      }
    },
  });
  const a = col.firstChild;
  a.addEventListener("click", (e) => {
    if (e.target.closest(".mc-delete")) return;
    e.preventDefault();
    history.pushState({}, "", a.href);
    route();
  });
  return col;
}

// A comic or manga (or an image, a comic of one page; a PDF, a document): opened in its own page (static/comic.js).
function comicCard(c) {
  const kind = c.album ? "Album" : c.pdf ? "Document" : "Comic";
  return libraryCard({
    href: `/reader/comic/${c.id}`,
    cover: `/reader/api/comics/${c.id}/thumb?v=${c.added}`,
    title: c.title,
    language: c.language,
    percent: c.percent,
    comprehension: true,
    about: c.image ? "Image" : `${c.pages} pages · ${kind}`,
    item: c,
    remove: async () => {
      const ok = await showDialog(
        c.image ? "Remove image" : `Remove ${kind.toLowerCase()}`,
        c.image
          ? `Remove “${c.title}” and the text read on it from the library?`
          : `Remove “${c.title}”, the text read on its pages and its reading progress from the library?`,
        [
          { label: "Cancel", value: false },
          { label: "Remove", value: true, primary: true },
        ],
      );
      if (!ok) return;
      try {
        await api(`/reader/api/comics/${c.id}/delete`, {});
        showLibrary();
      } catch (err) {
        showError(err);
      }
    },
  });
}

// Each book's (and comic's) comprehension, one after the other (a book never analysed takes a moment). A comic's
// needs the text of all its pages: while they're read by OCR in the background, it stays "…" (until the library is
// shown again).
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
      const { comprehension: c, read, pages, error, failed } = await api(url);
      if (error) {
        // the pages without text can't be read by OCR
        box.textContent = "";
        box.title = error;
        continue;
      }
      if (!c && read < pages) {
        box.title = `Reading the text of the pages (${read} of ${pages})…`;
        continue;
      }
      box.textContent =
        c && c.total ? `${percentText(c.percent)}${c.recommended ? ` · ${c.recommended} i+1` : ""}` : "";
      if (c && c.total)
        box.title =
          `${c.known} known, ${c.learning} learning and ${c.new} new running words (${c.unique_new} different new words). ` +
          `${c.i1} of ${c.sentences} sentences have only one new word` +
          (c.frequency
            ? `, ${c.recommended} of them a frequent one (up to #${c.frequency.limit.toLocaleString(UI_LOCALE)}).`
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

const extensionOf = (f) => f.name.split(".").pop().toLowerCase();
const isComicFile = (f) => R.comicExtensions.includes(extensionOf(f));

// What an import did: the items added ("comic:<id>"…), the titles already in the library, the errors, and the books of
// another language.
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
  fileList = fileList.filter((f) => !isComicFile(f));
  if (!fileList.length) return;
  const form = new FormData();
  for (const f of fileList) form.append("files", f, f.name);
  status.textContent = `Importing ${fileList.length} file${fileList.length > 1 ? "s" : ""}…`;
  try {
    const res = await fetch("/reader/api/books", { method: "POST", headers: { "X-MiningCat": "1" }, body: form });
    const data = await res.json();
    for (const b of data.added || []) {
      if (b.new) result.added.push(`book:${b.id}`);
      else result.known.push(b.title);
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
async function addBooks(fileList, folder = R.folder) {
  if (!fileList.length) return;
  const status = $("lib-status");
  const result = importResult();
  await importFiles(fileList, status, result);
  status.textContent = "";
  reportImport(result);
  // a book imported again stays where it is (in its folder)
  if (folder && result.known.length) MiningCatUI.toast(`Already in your library: ${result.known.join(", ")}`);
  if (folder && result.added.length) await moveItems(result.added, folder);
  else showLibrary();
}

// ---------------------------------------------------------------- importing folders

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
      let sub = dir.dirs.find((d) => d.name === name);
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
    const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject)); // by batches of 100
    if (!batch.length) return dir;
    for (const e of batch.filter((e) => !hidden(e.name))) {
      if (e.isDirectory) dir.dirs.push(await treeOfEntry(e));
      else dir.files.push(await new Promise((resolve, reject) => e.file(resolve, reject)));
    }
  }
}

const importable = (f) => isComicFile(f) || R.bookExtensions.includes(extensionOf(f));
const hasImportable = (dir) => dir.files.some(importable) || dir.dirs.some(hasImportable);
const byName = (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" });

async function placeItems(keys, folder) {
  if (!folder || !keys.length) return;
  const items = keys.map((key) => {
    const [kind, id] = key.split(":");
    return { kind, id };
  });
  await api("/reader/api/folders/move", { items, folder });
}

// A folder of the computer imported into `parent` (null: the library): it becomes a folder of the library, with its
// books, comics and images (its other files left out), and its folders inside; a folder of images only (a chapter
// of a manga scanned) becomes an album, its pages in the order of their names.
async function importFolder(dir, parent, status, result) {
  if (!hasImportable(dir)) return;
  const files = dir.files.filter(importable).sort(byName);
  if (!dir.dirs.length && files.length > 1 && files.every((f) => R.imageExtensions.includes(extensionOf(f)))) {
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
async function addFolders(root, folder = R.folder) {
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
  // the entries are read during the drop event: they're gone after it
  const entries = [...dataTransfer.items].map((item) => item.webkitGetAsEntry?.()).filter(Boolean);
  const files = [...dataTransfer.files];
  if (!entries.some((e) => e.isDirectory)) {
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

// A picture pasted (a screenshot, an image copied in the browser) gets a name of its own: browsers call them all
// "image.png".
function pastedFile(file, index) {
  if (!file.type.startsWith("image/") || !/^(image\.\w+)?$/i.test(file.name)) return file;
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const stamp = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}.${pad(d.getMinutes())}.${pad(d.getSeconds())}`;
  const ext = file.type === "image/jpeg" ? "jpg" : file.type.slice(6).replace(/\+.*/, "");
  return new File([file], `Pasted image ${stamp}${index ? ` (${index + 1})` : ""}.${ext}`, { type: file.type });
}

// ---------------------------------------------------------------- opening a book

async function openBook(bookId) {
  $("library").hidden = true;
  $("reading").hidden = false;
  $("loading").hidden = false;
  const token = ++R.token;
  const [data, folders] = await Promise.all([
    api(`/reader/api/books/${bookId}`),
    api("/reader/api/folders").catch(() => null),
  ]);
  if (token !== R.token) return;
  if (folders) R.places = folders.items;
  readReset();
  R.book = data.book;
  applyTheme();
  R.audio = null;
  renderAudio();
  readLoadVoices();
  if ("mediaSession" in navigator && window.MediaMetadata) {
    navigator.mediaSession.metadata = new MediaMetadata({ title: R.book.title, artist: R.book.author || "" });
  }
  loadAudiobook();
  api(`/reader/api/books/${bookId}/audio`)
    .then((d) => {
      if (R.book && R.book.id === bookId) {
        R.audio = d.audio;
        renderAudio();
      }
    })
    .catch(() => {});
  R.prefs = data.prefs || {};
  R.progress = data.progress || {};
  R.chapterCache = new Map();
  R.chapter = -1;
  R.index = null;
  $("content").replaceChildren();
  R.charsBefore = [];
  let sum = 0;
  for (const ch of R.book.chapters) {
    R.charsBefore.push(sum);
    sum += ch.chars;
  }
  document.title = `${R.book.title} · MiningCat Reader`;
  $("book-title").textContent = R.book.title;
  $("book-title").lang = R.book.language;
  buildToc();
  syncSettingsForm();
  const chapter = Math.min(R.progress.chapter || 0, R.book.chapters.length - 1);
  await goTo(chapter, { offset: R.progress.offset || 0 });
}

function effectiveWriting() {
  const w = R.prefs.writing && R.prefs.writing !== "auto" ? R.prefs.writing : R.book.writing;
  return w === "vertical" ? "vertical" : "horizontal";
}
function effectiveLanguage() {
  const own = R.prefs.language || R.book.language;
  return own && own !== "und" ? own : STUDY.tag;
}

// ---------------------------------------------------------------- chapter rendering

async function chapterHtml(i) {
  if (!R.chapterCache.has(i)) {
    R.chapterCache.set(
      i,
      api(`/reader/api/books/${R.book.id}/chapters/${i}`).then((d) => d.html),
    );
  }
  return R.chapterCache.get(i);
}

// CJK books: paragraphs get a first-line indent unless they already start with a space or an
// opening bracket, and short numbers are set upright in vertical text (縦中横, e.g. 第12章).
function decorate(content) {
  const lang = effectiveLanguage();
  if (!/^(ja|zh|yue|ko)/.test(lang)) return;
  for (const p of content.querySelectorAll("p")) {
    const first = (p.textContent || "").replace(/^[\n\r\t ]+/, "")[0] || "";
    if (first && !/[\s「『（(【〈《“‘—―…]/.test(first)) p.classList.add("indent");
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
    for (const m of node.data.matchAll(NUMBER)) {
      const start = m.index + m[1].length;
      frag.append(node.data.slice(last, start));
      const span = document.createElement("span");
      span.className = "tcy";
      span.textContent = m[2];
      frag.append(span);
      last = start + m[2].length;
    }
    frag.append(node.data.slice(last));
    node.replaceWith(frag);
  }
}

async function waitForMedia(content) {
  const imgs = [...content.querySelectorAll("img")];
  for (const img of imgs) img.loading = "eager";
  const timeout = new Promise((r) => setTimeout(r, 2500));
  await Promise.race([Promise.all(imgs.map((img) => (img.complete ? null : img.decode().catch(() => null)))), timeout]);
  if (document.fonts && document.fonts.ready) await Promise.race([document.fonts.ready, timeout]);
}

async function renderChapter(i) {
  const content = $("content");
  const html = await chapterHtml(i);
  content.innerHTML = html;
  content.lang = effectiveLanguage();
  decorate(content);
  R.index = null;
  layout();
  colourWords();
  await waitForMedia(content);
  layout();
  readChapterShown();
  // prefetch the neighbours
  if (i + 1 < R.book.chapters.length) chapterHtml(i + 1).catch(() => {});
  if (i > 0) chapterHtml(i - 1).catch(() => {});
}

// Colours the chapter's words by status (new, learning), unless turned off in the settings. Their statuses are
// read anyway: they give the chapter's comprehension and its recommended sentences.
function colourWords() {
  if (!window.MiningCatMining) return;
  if (!R.book) MiningCatMining.clearColours();
  else MiningCatMining.colourWords($("content"), effectiveLanguage(), "main", { paint: R.settings.colors !== "off" });
}

// ---------------------------------------------------------------- comprehension & recommended sentences

const percentText = (p) => (p === null || p === undefined ? "" : `${p >= 99.95 ? 100 : p.toFixed(1)}% known`);

// Recomputed whenever the chapter's words or their statuses change (a card made, a word marked known...).
function showComprehension(key) {
  if (key !== "main") return;
  const a = MiningCatMining.analyse("main");
  const recommended = a ? a.units.filter((u) => u.recommended) : [];
  R.recommended = recommended;
  $("comp-info").textContent =
    a && a.total ? `${percentText(a.percent)}${recommended.length ? ` · ${recommended.length} i+1` : ""}` : "";
  paintRecommended();
  const rarer = a ? a.units.filter((u) => u.i1 && !u.recommended).length : 0;
  $("i1-summary").textContent =
    !a || !a.total
      ? "No dictionary words in this chapter (import a dictionary in Settings)."
      : `${percentText(a.percent)} · ${a.learning} learning · ${a.new} new words in this chapter · ${recommended.length} recommended sentence${recommended.length === 1 ? "" : "s"}.` +
        (a.frequency
          ? ` Only words up to #${a.frequency.limit.toLocaleString(UI_LOCALE)} of “${a.frequency.title}” (you know ${a.frequency.known.toLocaleString(UI_LOCALE)} of its words)` +
            `${rarer ? `: ${rarer} other sentence${rarer === 1 ? " teaches a rarer word" : "s teach rarer words"}` : ""}.`
          : " Import a frequency list in Settings to only get the frequent words.");
  $("i1-list").replaceChildren(
    ...recommended.map((u) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "list-group-item list-group-item-action px-2";
      button.lang = effectiveLanguage();
      const before = document.createRange();
      before.setStart(u.range.startContainer, u.range.startOffset);
      before.setEnd(u.targetRange.startContainer, u.targetRange.startOffset);
      const after = document.createRange();
      after.setStart(u.targetRange.endContainer, u.targetRange.endOffset);
      after.setEnd(u.range.endContainer, u.range.endOffset);
      const word = document.createElement("strong");
      word.className = "text-primary-emphasis";
      word.textContent = u.targetRange.toString();
      button.append(before.toString().trimStart(), word, after.toString().trimEnd());
      button.addEventListener("click", () => {
        togglePanel("i1-panel", false);
        showPage(pageOfRect(u.range.getBoundingClientRect()));
        flashRange(u.range);
      });
      return button;
    }),
  );
}

function paintRecommended() {
  if (!window.CSS || !CSS.highlights || !window.Highlight) return;
  const ranges = R.settings.i1 !== false && R.recommended ? R.recommended.map((u) => u.range) : [];
  CSS.highlights.set("mc-i1", new Highlight(...ranges));
}

function flashRange(range) {
  if (!window.CSS || !CSS.highlights || !window.Highlight) return;
  CSS.highlights.set("mc-i1-focus", new Highlight(range));
  clearTimeout(R.flashTimer);
  R.flashTimer = setTimeout(() => CSS.highlights.delete("mc-i1-focus"), 1800);
}

// Sizes the column layout to the viewport and counts the pages of the current chapter.
function layout() {
  const s = R.settings;
  const root = document.documentElement.style;
  root.setProperty("--font-size", `${s.font_size}px`);
  root.setProperty("--line-height", String(s.line_height));
  root.setProperty("--margin", `${s.margin}px`);
  root.setProperty("--gap", `${GAP}px`);

  const viewport = $("viewport");
  const w = Math.floor(viewport.clientWidth);
  const h = Math.floor(viewport.clientHeight);
  root.setProperty("--page-w", `${w}px`);
  root.setProperty("--page-h", `${h}px`);

  const content = $("content");
  R.vertical = effectiveWriting() === "vertical";
  content.className = `content ${R.vertical ? "vertical" : "horizontal"} ${s.font}${s.furigana ? "" : " no-rt"}`;
  content.style.transform = "none";
  R.step = R.vertical ? h + GAP : w + GAP;
  const extent = R.vertical ? content.scrollHeight : content.scrollWidth;
  R.pages = Math.max(1, Math.round((extent + GAP) / R.step));
  R.index = null;
}

// `anchor`: the character the reader is at, when it's known and on this page. Keeping it (instead of
// the first character of the page) means repeated layout changes don't drift backwards.
function showPage(page, anchor) {
  if (window.MiningCatMining) MiningCatMining.hide();
  R.page = Math.max(0, Math.min(page, R.pages - 1));
  const shift = R.page * R.step;
  $("content").style.transform = R.vertical ? `translateY(${-shift}px)` : `translateX(${-shift}px)`;
  R.offset = typeof anchor === "number" && pageOfOffset(anchor) === R.page ? anchor : offsetForPage(R.page);
  updateStatus();
  scheduleSave();
}

// ---------------------------------------------------------------- reading position

// Text nodes of the chapter in reading order, with their cumulative character offsets.
function textIndex() {
  if (R.index) return R.index;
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
  R.index = { nodes, starts, total };
  return R.index;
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
  const pos = R.vertical ? (rect.top + rect.bottom) / 2 - origin.top : (rect.left + rect.right) / 2 - origin.left;
  return Math.max(0, Math.min(R.pages - 1, Math.floor(pos / R.step)));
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

// Share of the book read up to the current page. `R.offset` is the first character shown, so on a chapter's
// last page the whole chapter counts as read: otherwise the book's last page would never reach 100%.
function percent() {
  const total = R.book.total_chars || 1;
  const chapter = R.book.chapters[R.chapter];
  const read = R.page >= R.pages - 1 && chapter ? chapter.chars : R.offset;
  return Math.min(100, (((R.charsBefore[R.chapter] || 0) + read) / total) * 100);
}

function updateStatus() {
  const ch = R.book.chapters[R.chapter];
  $("chapter-title").textContent = ch ? ch.title : "";
  $("chapter-title").lang = effectiveLanguage();
  $("page-info").textContent = `${R.page + 1} / ${R.pages}`;
  const pct = percent();
  $("percent-info").textContent = `${pct.toFixed(1)}%`;
  $("progress-fill").style.width = `${pct}%`;
  for (const a of document.querySelectorAll("#toc a")) {
    const current = Number(a.dataset.chapter) === R.chapter;
    a.classList.toggle("active", current);
    if (current) a.setAttribute("aria-current", "true");
    else a.removeAttribute("aria-current");
  }
}

function progressBody() {
  return { chapter: R.chapter, offset: R.offset, percent: percent() };
}

function scheduleSave() {
  clearTimeout(R.saveTimer);
  const bookId = R.book.id;
  const body = progressBody();
  R.saveTimer = setTimeout(() => api(`/reader/api/books/${bookId}/progress`, body).catch(() => {}), SAVE_DELAY);
}

function saveNow() {
  if (!R.book) return;
  clearTimeout(R.saveTimer);
  fetch(`/reader/api/books/${R.book.id}/progress`, {
    method: "POST",
    keepalive: true,
    headers: { "Content-Type": "application/json", "X-MiningCat": "1" },
    body: JSON.stringify(progressBody()),
  }).catch(() => {});
}

// ---------------------------------------------------------------- navigation

// target: {page} | {offset} | {anchor} | {end: true}
async function goTo(chapter, target = {}) {
  const token = ++R.token;
  $("loading").hidden = false;
  try {
    if (chapter !== R.chapter || !$("content").childNodes.length || target.reload) {
      R.chapter = chapter;
      await renderChapter(chapter);
    }
    if (token !== R.token) return;
    let page = 0;
    if (target.end) page = R.pages - 1;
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
    if (token === R.token) $("loading").hidden = true;
  }
}

function next() {
  if (!R.book) return;
  if (R.page < R.pages - 1) showPage(R.page + 1);
  else if (R.chapter < R.book.chapters.length - 1) goTo(R.chapter + 1, { page: 0 });
}

function prev() {
  if (!R.book) return;
  if (R.page > 0) showPage(R.page - 1);
  else if (R.chapter > 0) goTo(R.chapter - 1, { end: true });
}

// In vertical (right-to-left) books the next page is on the left.
const leftAction = () => (R.vertical ? next() : prev());
const rightAction = () => (R.vertical ? prev() : next());

// Keeps the current character on screen after anything that changes the layout.
function relayout() {
  if (!R.book || $("reading").hidden) return;
  const offset = R.offset;
  $("content").lang = effectiveLanguage();
  layout();
  showPage(pageOfOffset(offset), offset);
}

// ---------------------------------------------------------------- contents & settings panels

function buildToc() {
  const list = $("toc");
  const entries = R.book.toc.length
    ? R.book.toc
    : R.book.chapters.map((c, i) => ({ title: c.title, chapter: i, anchor: "", depth: 0 }));
  list.replaceChildren(
    ...entries.map((t) => {
      const a = document.createElement("a");
      a.className = "nav-link py-1";
      a.href = "#";
      a.textContent = t.title;
      a.lang = R.book.language;
      a.dataset.chapter = t.chapter;
      a.style.paddingInlineStart = `${16 + 16 * (t.depth || 0)}px`;
      a.addEventListener("click", (e) => {
        e.preventDefault();
        togglePanel("toc-panel", false);
        goTo(t.chapter, t.anchor ? { anchor: t.anchor } : { page: 0 });
      });
      return a;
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
  const s = R.settings;
  $("set-font-size").value = s.font_size;
  $("out-font-size").textContent = `${s.font_size}px`;
  $("set-line-height").value = s.line_height;
  $("out-line-height").textContent = Number(s.line_height).toFixed(1);
  $("set-margin").value = s.margin;
  $("out-margin").textContent = `${s.margin}px`;
  $("set-furigana").checked = s.furigana;
  $("set-lookup").value = s.lookup || "click";
  $("set-colors").value = s.colors || "status";
  $("set-i1").checked = s.i1 !== false;
  $("set-read-pause").checked = s.read_pause !== false;
  for (const [id, value] of [
    ["set-font", s.font],
    ["set-theme", s.theme],
  ]) {
    for (const b of $(id).children) {
      b.setAttribute("aria-pressed", String(b.dataset.value === value));
      b.classList.toggle("active", b.dataset.value === value);
    }
  }
  if (R.book) {
    $("set-writing").value = R.prefs.writing || "auto";
    // Only the forms of the language studied (Mandarin: traditional or simplified characters).
    const lang = $("set-language");
    const detected = STUDY.tags.find((t) => t.tag === R.book.language);
    lang.replaceChildren(
      new Option(`Automatic (${detected ? detected.label : R.book.language})`, ""),
      ...STUDY.tags.map((t) => new Option(t.label, t.tag)),
    );
    if (R.prefs.language && !STUDY.tags.some((t) => t.tag === R.prefs.language))
      lang.append(new Option(R.prefs.language, R.prefs.language));
    lang.value = R.prefs.language || "";
    $("language-setting").hidden = STUDY.tags.length <= 1;
  }
}

async function savePrefs(changes) {
  Object.assign(R.prefs, changes);
  try {
    R.prefs = await api(`/reader/api/books/${R.book.id}/prefs`, changes);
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
    $(id).addEventListener("input", (e) => {
      R.settings[key] = Number(e.target.value);
      syncSettingsForm();
      relayout();
      saveSettings();
    });
  }
  $("set-furigana").addEventListener("change", (e) => {
    R.settings.furigana = e.target.checked;
    relayout();
    saveSettings();
  });
  $("set-lookup").addEventListener("change", (e) => {
    R.settings.lookup = e.target.value;
    saveSettings();
  });
  $("audio-link").addEventListener("click", linkAudio);
  $("audiobook-add").addEventListener("click", () => $("audiobook-files").click());
  $("audiobook-add-folder").addEventListener("click", () => $("audiobook-folder").click());
  for (const id of ["audiobook-files", "audiobook-folder"]) {
    $(id).addEventListener("change", (e) => {
      // a folder's other files (a cover, a PDF) aren't sent
      const files = [...e.target.files].filter((f) => /\.(mp3|m4a|m4b|aac|ogg|opus|wav|flac)$/i.test(f.name));
      e.target.value = "";
      if (files.length) addAudiobook(files);
    });
  }
  $("audiobook-stop").addEventListener("click", () => {
    $("audiobook-stop").disabled = true;
    $("audiobook-status").textContent = "Stopping once the file it's at is done…";
    api(`/reader/api/books/${R.book.id}/audiobook/cancel`, {}).catch(showError);
  });
  $("audio-remove").addEventListener("click", removeAudio);
  $("set-colors").addEventListener("change", (e) => {
    R.settings.colors = e.target.value;
    colourWords();
    saveSettings();
  });
  $("set-i1").addEventListener("change", (e) => {
    R.settings.i1 = e.target.checked;
    paintRecommended();
    saveSettings();
  });
  for (const [id, key] of [
    ["set-font", "font"],
    ["set-theme", "theme"],
  ]) {
    for (const b of $(id).children) {
      b.addEventListener("click", () => {
        R.settings[key] = b.dataset.value;
        syncSettingsForm();
        applyTheme();
        relayout();
        saveSettings();
      });
    }
  }
  $("set-writing").addEventListener("change", async (e) => {
    await savePrefs({ writing: e.target.value });
    relayout();
  });
  $("set-language").addEventListener("change", async (e) => {
    await savePrefs({ language: e.target.value });
    decorate($("content"));
    relayout();
    colourWords();
    // decorate() replaced text nodes: the sentences are cut again, found again in the audio in the new language's
    // words, and read by its voices
    READ.syncs.clear();
    READ.spans = null;
    READ.loaded = -1;
    readChapterShown();
    if (R.book) readLoadVoices();
  });
}

// ---------------------------------------------------------------- audio

function renderAudio() {
  const has = Boolean(R.audio);
  $("audio-status").textContent = has
    ? `${R.audio.tracks} audio file${R.audio.tracks > 1 ? "s" : ""} linked: read the book along with it (🎧, P), or click a word, then ▶ Sentence to hear it.`
    : "No audio: a voice reads the book aloud (🎧, P). Add its audiobook to read along with it.";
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

// ---------------------------------------------------------------- an audiobook added
//
// Its files are sent, then aligned on the book by the server in the background (application/library/book_audiobook.py):
// the page asks how it goes until it's done, then the audiobook is the book's audio.

const AUDIOBOOK = { timer: 0, sending: "" }; // sending: the book whose files are being sent

async function loadAudiobook() {
  clearTimeout(AUDIOBOOK.timer);
  const book = R.book.id;
  try {
    const d = await api(`/reader/api/books/${book}/audiobook`);
    if (!R.book || R.book.id !== book) return;
    const select = $("audiobook-precision");
    select.replaceChildren(...d.precision.values.map((v) => new Option(v, v)));
    select.value = d.precision.default;
    select.hidden = d.precision.values.length < 2;
    $("audiobook-add").disabled = Boolean(d.precision.missing);
    $("audiobook-hint").textContent =
      d.precision.missing ||
      "Its audio files (MP3, M4A, M4B...), as they are: MiningCat finds what each one reads in the book, then aligns the book on it.";
    showAudiobook(d.addition, true);
  } catch {
    showAudiobook(null);
  }
}

// What the server is at (null: nothing). quiet: an addition already over isn't told again (the book just opened).
function showAudiobook(addition, quiet = false) {
  // (uploading: its files are being sent by another page)
  const running = Boolean(addition && (addition.state === "running" || addition.state === "uploading"));
  const sending = Boolean(R.book && AUDIOBOOK.sending === R.book.id);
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
    const book = R.book.id;
    AUDIOBOOK.timer = setTimeout(async () => {
      if (!R.book || R.book.id !== book) return;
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
    const t = addition.transcribed;
    status.textContent =
      "The audiobook is added: 🎧 reads the book along with it." +
      (t ? ` ${t} of its files weren't found in the book: they were transcribed instead.` : "");
    if (!quiet) {
      api(`/reader/api/books/${R.book.id}/audio`)
        .then((d) => {
          R.audio = d.audio;
          renderAudio();
        })
        .catch(() => {});
    }
  }
}

async function addAudiobook(files) {
  if (R.audio) {
    const ok = await showDialog("Add an audiobook", "It replaces the audio linked to this book.", [
      { label: "Cancel", value: false },
      { label: "Add", value: true, primary: true },
    ]);
    if (!ok) return;
  }
  const book = R.book.id;
  const form = new FormData();
  // a folder picked: the files' paths in it, to put them in order (CD1/01.mp3, CD2/01.mp3)
  for (const f of files) form.append("files", f, f.webkitRelativePath || f.name);
  form.append("precision", $("audiobook-precision").value);
  AUDIOBOOK.sending = book;
  showAudiobook(null);
  $("audiobook-progress").hidden = false;
  $("audiobook-stop").hidden = true;
  const status = $("audiobook-status");
  status.classList.remove("text-danger");
  // sent with XMLHttpRequest to show how far: an audiobook is big
  const xhr = new XMLHttpRequest();
  xhr.open("POST", `/reader/api/books/${book}/audiobook`);
  xhr.setRequestHeader("X-MiningCat", "1");
  xhr.responseType = "json";
  xhr.upload.onprogress = (e) => {
    if (!R.book || R.book.id !== book) return;
    const share = e.lengthComputable ? e.loaded / e.total : 0;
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
  if (!R.book || R.book.id !== book) {
    if (R.book) loadAudiobook(); // another book opened meanwhile: shown as it is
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
    R.audio = (await api(`/reader/api/books/${R.book.id}/audio/link`, {})).audio;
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
    await api(`/reader/api/books/${R.book.id}/audio/delete`, {});
    R.audio = null;
    renderAudio();
  } catch (err) {
    showError(err);
  }
}

async function sentenceAudio(sentence, kind) {
  if (!R.book || !R.audio) return null;
  const data = await api(`/reader/api/books/${R.book.id}/audio/${kind}`, { sentence, chapter: R.chapter });
  return data.found ? data : null;
}

// ---------------------------------------------------------------- reading aloud
//
// The chapter shown is read aloud sentence by sentence: by the book's own audio (the audio of a conversion linked,
// each sentence found in its subtitles by /audio/sync), or by a voice (each sentence read once by the server, then
// kept: application/library/book_speech.py). The sentence read is highlighted, the pages turn with it, and the
// reading goes on into the next chapter. The speed is the audio's playback rate: nothing is made again.

const READ_AHEAD = 3; // sentences read by the voice before they're reached
const READ_SPEECH_KEPT = 40; // sentences read by the voice kept in memory
// The book's audio jumps to the next sentence found when it's further than this after the one read (or before it):
// what's between isn't the book's text (another chapter's, when a table of contents is read).
const READ_JUMP_S = 4;
// The elements a line of the chapter's text ends with, as the server cuts it (chapter_text() in
// application/library/books/library.py): both must cut the chapter into the same sentences.
const LINE_ENDS = "p, div, li, h1, h2, h3, h4, h5, h6, tr, blockquote, dd, dt, figcaption";
const SPOKEN = /[\p{L}\p{N}]/u; // a sentence with none of these has nothing to read (＊＊＊, ……)

const READ = {
  open: false, // the bar is shown
  playing: false,
  once: false, // only one sentence, then stop (the popup's ▶ Sentence while the bar is closed)
  chapter: -1, // the chapter `sentences` are of
  sentences: [], // [{text, range}]
  index: -1, // the sentence read, or to be read
  loaded: -1, // the sentence the audio element is in (to resume it where it was paused)
  spans: null, // the book's audio: [{track, start, end} | null] of each sentence, once known
  syncs: new Map(), // "<book>:<chapter>" -> promise of its spans
  voices: null, // {voices: [{id, label, paid}], default}
  speech: new Map(), // "<voice>\n<text>" -> promise of an object URL of its MP3
  generation: null, // reading ahead of time: {state, done, total, error}
  stored: null, // {sentences, bytes} read by the voices so far
  audio: null,
  track: -1, // the book audio's track loaded
  advancing: false, // the next chapter is opened by the reading itself
  token: 0,
  frame: 0,
  turn: null, // {page, at}: the sentence goes on onto the next page, turned once this share of it is read
  genTimer: 0,
  message: "",
};

const readAudioUrl = (track) => `/reader/api/books/${R.book.id}/audio/${track}`;
const readSpeechKey = (voice, text) => `${voice}\n${text}`;

// The voice chosen for the language studied, else the default one (never a voice that uses credits).
function readVoice() {
  if (!READ.voices) return "";
  const chosen = (R.settings.read_voices || {})[STUDY.id];
  return READ.voices.voices.some((v) => v.id === chosen) ? chosen : READ.voices.default;
}

const readVoiceInfo = (id) => (READ.voices ? READ.voices.voices.find((v) => v.id === id) : null);

// "audio" (the book's own), "voice", or null when the book can't be read aloud.
function readSource() {
  if (R.audio && (R.settings.read_source !== "voice" || !readVoice())) return "audio";
  return readVoice() ? "voice" : null;
}

// The sentences of the chapter shown, each with its range in the page: the text nodes (ruby annotations left out),
// a line break at each line's end, cut by mining.js as the popup cuts a sentence.
function readSentences() {
  const nodes = [],
    starts = [];
  let text = "",
    line = null;
  const walker = document.createTreeWalker($("content"), NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, {
    acceptNode(n) {
      if (n.nodeType === Node.TEXT_NODE) return NodeFilter.FILTER_ACCEPT;
      if (n.matches("rt, rp")) return NodeFilter.FILTER_REJECT;
      return n.tagName === "BR" ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
    },
  });
  while (walker.nextNode()) {
    const n = walker.currentNode;
    if (n.nodeType !== Node.TEXT_NODE) {
      text += "\n";
      continue;
    }
    const block = n.parentElement.closest(LINE_ENDS);
    if (text && block !== line) text += "\n";
    line = block;
    nodes.push(n);
    starts.push(text.length);
    text += n.data;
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
  for (const [a, b] of MiningCatMining.sentenceSpans(text)) {
    const sentence = text.slice(a, b).replace(/\s+/g, " ").trim();
    if (!SPOKEN.test(sentence)) continue;
    const first = at(a),
      last = at(b - 1);
    const range = document.createRange();
    range.setStart(first.node, first.at);
    range.setEnd(last.node, Math.min(last.at + 1, last.node.data.length));
    sentences.push({ text: sentence, range });
  }
  return sentences;
}

// The sentences of the chapter shown, cut again when the chapter changed.
function readEnsureSentences() {
  if (READ.chapter === R.chapter && READ.sentences.length) return;
  READ.chapter = R.chapter;
  READ.sentences = readSentences();
  READ.spans = null;
  READ.index = -1;
  READ.loaded = -1;
}

const readRects = (i) => [...READ.sentences[i].range.getClientRects()].filter((r) => r.width || r.height);

// The page a sentence ends on (-1: not laid out).
function readEndPage(i) {
  const rects = readRects(i);
  return rects.length ? pageOfRect(rects[rects.length - 1]) : -1;
}

// The first sentence ending on the page shown or after (pages grow with the sentences).
function readFirstOnPage() {
  let lo = 0,
    hi = READ.sentences.length - 1;
  if (hi < 0) return -1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (readEndPage(mid) >= R.page) hi = mid;
    else lo = mid + 1;
  }
  return lo;
}

function readOnPage(i) {
  const rects = i >= 0 && i < READ.sentences.length ? readRects(i) : [];
  return rects.some((r) => pageOfRect(r) === R.page);
}

function paintRead() {
  if (!window.CSS || !CSS.highlights || !window.Highlight) return;
  const s = (READ.open || READ.playing) && READ.chapter === R.chapter && READ.sentences[READ.index];
  if (s) CSS.highlights.set("mc-read", new Highlight(s.range));
  else CSS.highlights.delete("mc-read");
}

// Shows the page where the sentence begins; when it goes on onto the next page, that page is turned once its share of
// the sentence is read (its lines on the first page, out of all of them).
function readFollow() {
  READ.turn = null;
  if (READ.chapter !== R.chapter || READ.index < 0) return;
  const rects = readRects(READ.index);
  if (!rects.length) return;
  const first = pageOfRect(rects[0]),
    last = pageOfRect(rects[rects.length - 1]);
  if (first !== R.page) showPage(first);
  if (last > first)
    READ.turn = { page: first + 1, at: rects.filter((r) => pageOfRect(r) === first).length / rects.length };
}

function readTurn(share) {
  if (READ.turn && share >= READ.turn.at && R.page === READ.turn.page - 1) {
    showPage(READ.turn.page);
    READ.turn = null;
  }
}

function readSetIndex(i) {
  READ.index = i;
  paintRead();
  readFollow();
}

// The time span of each sentence of the chapter in the book's audio (asked once per chapter).
function readSpans() {
  const chapter = READ.chapter,
    key = `${R.book.id}:${chapter}`;
  if (!READ.syncs.has(key)) {
    const texts = READ.sentences.map((s) => s.text);
    const asked = api(`/reader/api/books/${R.book.id}/audio/sync`, { chapter, sentences: texts }).then((d) => d.spans);
    asked.catch(() => READ.syncs.delete(key));
    READ.syncs.set(key, asked);
  }
  return READ.syncs.get(key).then((spans) => {
    if (READ.chapter === chapter) READ.spans = spans;
    return spans;
  });
}

const readNextSpan = (from, step = 1) => {
  for (let j = from; READ.spans && j >= 0 && j < READ.spans.length; j += step) if (READ.spans[j]) return j;
  return -1;
};

// A sentence read by the voice: an object URL of its MP3 (the last ones kept in memory).
function readSpeech(text, voice = readVoice()) {
  const key = readSpeechKey(voice, text);
  if (!READ.speech.has(key)) {
    const book = R.book.id;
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
      url.then((u) => READ.audio.src !== u && URL.revokeObjectURL(u)).catch(() => {});
    }
  }
  return READ.speech.get(key);
}

function readForgetSpeech() {
  for (const url of READ.speech.values()) url.then((u) => URL.revokeObjectURL(u)).catch(() => {});
  READ.speech.clear();
}

// The next sentences read by the voice before they're reached, one after the other.
async function readAhead(i) {
  const voice = readVoice(),
    chapter = READ.chapter;
  for (let k = i + 1; k <= i + READ_AHEAD && k < READ.sentences.length; k++) {
    if (READ.chapter !== chapter || readVoice() !== voice) return;
    try {
      await readSpeech(READ.sentences[k].text, voice);
    } catch {
      return;
    }
  }
}

function readRate() {
  const rate = Number(R.settings.read_rate) || 1;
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

// Reads from sentence i of the chapter shown on. once: that sentence only (the popup's ▶, the bar closed: what goes
// wrong is told by a toast). going: the reading itself opened this chapter (a chapter without any sentence found is
// passed over).
async function readAt(i, { once = false, going = false } = {}) {
  const token = ++READ.token;
  const a = READ.audio;
  READ.once = once;
  READ.message = "";
  const fail = (message, kind = "error") =>
    once && !READ.open ? MiningCatUI.toast(message, kind) : readStatus(message);
  const source = readSource();
  if (!source) {
    fail("No voice reads this language: link the audio of a conversion in Settings › Audio.");
    return;
  }
  if (i < 0 || i >= READ.sentences.length) {
    // nothing to read in this chapter (a cover, a picture): the reading goes on with the next one
    if (going && !once) readNextChapter(source === "audio");
    return;
  }
  READ.playing = true;
  renderReadBar();
  try {
    if (source === "audio") {
      const spans = READ.spans || (await readSpans());
      if (token !== READ.token) return;
      // once: that sentence or none (not the next one found, nor the next chapter)
      const j = once ? (spans[i] ? i : -1) : readNextSpan(i);
      if (j < 0 && once) {
        readPause();
        fail("This sentence wasn't found in the book's audio.", "info");
        return;
      }
      if (j < 0) {
        // the chapter isn't in the audio (a table of contents...): the reading goes on with the next one
        if (going || i > 0) readNextChapter(true);
        else {
          readPause();
          readStatus("This chapter wasn't found in the book's audio.");
        }
        return;
      }
      readSetIndex(j);
      if (READ.track !== spans[j].track) {
        a.src = readAudioUrl(spans[j].track);
        READ.track = spans[j].track;
      }
      a.currentTime = spans[j].start;
    } else {
      readSetIndex(i);
      const voice = readVoice();
      if (!READ.speech.has(readSpeechKey(voice, READ.sentences[i].text))) readStatus("The voice is reading…");
      const url = await readSpeech(READ.sentences[i].text, voice);
      if (token !== READ.token) return;
      READ.message = "";
      a.src = url;
      READ.track = -1;
      readAhead(i);
    }
    READ.loaded = READ.index;
    a.defaultPlaybackRate = readRate();
    a.playbackRate = readRate();
    a.preservesPitch = true;
    await a.play();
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

// Follows the audio while it plays: the sentence whose time has come is highlighted (the book's audio), the page
// turned in the middle of a sentence, the next track or chapter opened.
function readTick() {
  cancelAnimationFrame(READ.frame);
  READ.frame = 0;
  if (!READ.playing || READ.audio.paused) return;
  const a = READ.audio,
    t = a.currentTime;
  if (READ.track >= 0 && READ.spans && READ.chapter === R.chapter && !READ.advancing) {
    let k = READ.index;
    for (let j = k + 1; j < READ.spans.length; j++) {
      const span = READ.spans[j];
      if (!span) continue;
      if (span.track !== READ.track || span.start > t + 0.02) break;
      k = j;
    }
    if (k !== READ.index && !READ.once) {
      readSetIndex(k);
      READ.loaded = k;
    }
    const current = READ.spans[READ.index];
    if (current && t >= current.end) {
      const next = readNextSpan(READ.index + 1);
      if (READ.once) return readPause();
      const gap = next < 0 ? 0 : READ.spans[next].start - current.end;
      if (next < 0) readNextChapter(true);
      else if (READ.spans[next].track !== READ.track || gap > READ_JUMP_S || gap < -0.5) return readAt(next);
    }
    if (current) readTurn((t - current.start) / Math.max(0.01, current.end - current.start));
  } else if (READ.track < 0 && a.duration) readTurn(t / a.duration);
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
  // the end of a track of the book's audio
  const next = readNextSpan(READ.index + 1);
  if (next >= 0) readAt(next);
  else readNextChapter(false);
}

// The reading goes on with the next chapter. keepAudio: the book's audio plays on meanwhile (the next chapter
// usually follows in the same track).
function readNextChapter(keepAudio) {
  if (READ.advancing) return;
  if (!R.book || R.chapter !== READ.chapter || R.chapter >= R.book.chapters.length - 1) {
    readPause();
    readStatus(R.book && R.chapter >= R.book.chapters.length - 1 ? "The end of the book." : "");
    return;
  }
  if (!keepAudio && READ.audio) READ.audio.pause();
  READ.advancing = true;
  goTo(R.chapter + 1, { page: 0 });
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
  const a = READ.audio;
  if (readSource() === "audio" && READ.track >= 0 && !a.paused) {
    // the book's audio still plays: on from where it is, when this chapter follows in the same track
    const token = READ.token;
    try {
      await readSpans();
    } catch {
      // read again from its first sentence below
    }
    READ.advancing = false;
    if (token !== READ.token) return;
    const first = readNextSpan(0);
    if (first >= 0 && READ.spans[first].track === READ.track && Math.abs(a.currentTime - READ.spans[first].start) < 3) {
      readSetIndex(first);
      READ.loaded = first;
      readTick();
      return;
    }
    await readAt(0, { going: true }); // a chapter not in the audio is passed over
    return;
  }
  READ.advancing = false;
  await readAt(0, { going: true });
}

function readTogglePlay() {
  if (!R.book) return;
  if (!READ.open) readOpen();
  if (READ.playing) return readPause();
  readEnsureSentences();
  if (!READ.sentences.length) return readStatus("Nothing to read on this page.");
  // the reader went to another page meanwhile: from the first sentence of the page shown
  if (!readOnPage(READ.index)) {
    READ.index = readFirstOnPage();
    READ.loaded = -1;
  }
  const a = READ.audio;
  if (READ.loaded === READ.index && a.src && !a.ended && readSource() === (READ.track >= 0 ? "audio" : "voice")) {
    READ.token++;
    READ.playing = true;
    READ.once = false;
    a.playbackRate = readRate();
    a.play()
      .then(readTick)
      .catch((err) => readStatus(err.message));
    renderReadBar();
    return;
  }
  readAt(READ.index);
}

// The previous (step -1) or next (+1) sentence: read at once while reading, else only highlighted.
function readStep(step) {
  if (!R.book) return;
  if (!READ.open) readOpen();
  readEnsureSentences();
  if (!READ.sentences.length) return;
  let i = READ.index < 0 || !readOnPage(READ.index) ? readFirstOnPage() : READ.index + step;
  if (readSource() === "audio" && READ.spans) {
    const found = readNextSpan(i, step);
    if (found >= 0) i = found;
  }
  if (i >= READ.sentences.length) {
    if (READ.playing) readNextChapter(false);
    return;
  }
  i = Math.max(0, i);
  if (READ.playing) {
    readAt(i);
    return;
  }
  READ.loaded = -1;
  readSetIndex(i);
  renderReadBar();
}

// The sentence of a word looked up (the popup's ▶ button), read: from there on while the bar is shown, else alone.
async function readFrom(node, text) {
  if (!R.book) return;
  readEnsureSentences();
  const hits = READ.sentences.map((s, i) => [s, i]).filter(([s]) => s.range.intersectsNode(node));
  const wanted = text.replace(/\s+/g, " ").trim();
  const hit = hits.find(([s]) => s.text.includes(wanted) || wanted.includes(s.text)) || hits[0];
  if (!hit) throw new Error("This sentence couldn't be found on the page.");
  await readAt(hit[1], { once: !READ.open });
}

async function readLoadVoices() {
  const book = R.book.id;
  try {
    const d = await api(`/reader/api/books/${book}/speech`);
    if (!R.book || R.book.id !== book) return;
    READ.voices = { voices: d.voices, default: d.default };
    READ.stored = d.stored;
    READ.generation = d.generation;
    if (d.generation && d.generation.state === "running") readPollGeneration();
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
  if (R.audio) options.push(new Option("Book audio", "audio"));
  if (READ.voices) {
    for (const v of READ.voices.voices) {
      options.push(new Option(v.paid ? `${v.label} (uses credits)` : v.label, `voice:${v.id}`));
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
  const g = READ.generation;
  const running = Boolean(g && g.state === "running");
  $("read-ahead-stop").hidden = !running;
  $("read-ahead-delete").disabled = !READ.stored || !READ.stored.sentences;
  for (const b of document.querySelectorAll("[data-ahead=chapter], [data-ahead=book]")) b.disabled = running;
  let status = READ.message;
  if (!status && running) status = `Reading ahead: ${g.done} / ${g.total || "…"} sentences`;
  else if (!status && g && g.state === "error") status = `Reading ahead stopped: ${g.error}`;
  else if (!status && !source && READ.voices) status = "No voice reads this language, and the book has no audio.";
  $("read-status").textContent = status;
  $("read-status").title = status;
  if ("mediaSession" in navigator && R.book && READ.open) {
    navigator.mediaSession.playbackState = READ.playing ? "playing" : "paused";
  }
}

function readPollGeneration() {
  clearTimeout(READ.genTimer);
  const book = R.book && R.book.id;
  if (!book) return;
  api(`/reader/api/books/${book}/speech/generate`)
    .then((d) => {
      if (!R.book || R.book.id !== book) return;
      READ.generation = d.generation;
      READ.stored = d.stored;
      renderReadBar();
      if (d.generation && d.generation.state === "running") READ.genTimer = setTimeout(readPollGeneration, 1500);
    })
    .catch(() => {});
}

// The chapter shown, or the whole book, read by the voice ahead of time (on the server, in the background).
async function readAheadOfTime(what) {
  const voice = readVoice();
  if (!voice) return;
  const chapters = what === "chapter" ? [R.chapter] : null;
  const info = readVoiceInfo(voice);
  if (info && info.paid) {
    const chars = what === "chapter" ? R.book.chapters[R.chapter].chars : R.book.total_chars;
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
    READ.generation = (await api(`/reader/api/books/${R.book.id}/speech/generate`, { voice, chapters })).generation;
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
    READ.stored = (await api(`/reader/api/books/${R.book.id}/speech/delete`, {})).stored;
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
    R.settings.read_rate = rate;
    READ.audio.playbackRate = readRate();
    READ.audio.defaultPlaybackRate = readRate();
    renderReadRate();
    if (save) saveSettings();
  };
  $("read-rate").addEventListener("input", (e) => setRate(Number(e.target.value), false));
  $("read-rate").addEventListener("change", (e) => setRate(Number(e.target.value), true));
  $("read-rate").addEventListener("dblclick", () => setRate(1, true));
  $("read-source").addEventListener("change", (e) => {
    const value = e.target.value;
    if (value === "audio") R.settings.read_source = "audio";
    else {
      R.settings.read_source = "voice";
      R.settings.read_voices = { ...(R.settings.read_voices || {}), [STUDY.id]: value.slice(6) };
    }
    saveSettings();
    readSourceChanged();
  });
  for (const b of document.querySelectorAll("[data-ahead]")) {
    b.addEventListener("click", () => {
      const what = b.dataset.ahead;
      if (what === "stop") {
        api(`/reader/api/books/${R.book.id}/speech/generate/cancel`, {}).then(readPollGeneration).catch(showError);
      } else if (what === "delete") readDeleteSpeech();
      else readAheadOfTime(what);
    });
  }
  $("set-read-pause").addEventListener("change", (e) => {
    R.settings.read_pause = e.target.checked;
    saveSettings();
  });
  // With the bar shown, a click on a sentence reads from there, when a click doesn't look words up.
  $("content").addEventListener("click", (e) => {
    // (Shift + click looks a word up when words are looked up with Shift)
    if (!READ.open || (R.settings.lookup || "click") === "click" || e.shiftKey || e.target.closest("a")) return;
    if (window.getSelection && String(window.getSelection())) return;
    const pos = document.caretPositionFromPoint
      ? document.caretPositionFromPoint(e.clientX, e.clientY)
      : document.caretRangeFromPoint?.(e.clientX, e.clientY);
    const node = pos && (pos.offsetNode || pos.startContainer);
    const offset = pos && (pos.offset ?? pos.startOffset);
    if (!node || node.nodeType !== Node.TEXT_NODE) return;
    readEnsureSentences();
    const i = READ.sentences.findIndex((s) => s.range.isPointInRange(node, offset));
    if (i >= 0) readAt(i);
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
        // an action the browser doesn't have
      }
    }
  }
}

// ---------------------------------------------------------------- input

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
  $("back").addEventListener("click", (e) => {
    e.preventDefault();
    saveNow();
    goToLibrary((R.book && R.places[`book:${R.book.id}`]) || null); // back to the folder the book is in
  });

  // Internal links (notes, cross references) jump inside the book.
  $("content").addEventListener("click", (e) => {
    const a = e.target.closest("a[data-chapter]");
    if (!a) return;
    e.preventDefault();
    goTo(Number(a.dataset.chapter), a.dataset.anchor ? { anchor: a.dataset.anchor } : { page: 0 });
  });

  document.addEventListener("keydown", (e) => {
    const slider = e.key === " " && e.target && e.target.matches && e.target.matches("input[type=range]");
    if (
      $("reading").hidden ||
      (isEditing(e.target) && !slider) ||
      e.ctrlKey ||
      e.metaKey ||
      e.altKey ||
      MiningCatUI.isModalOpen()
    )
      return;
    // Shift + arrows: the previous or next sentence read aloud (the next one is on the left in vertical books)
    if (e.shiftKey && ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) {
      e.preventDefault();
      const forward =
        e.key === "ArrowDown" || (e.key === "ArrowRight" && !R.vertical) || (e.key === "ArrowLeft" && R.vertical);
      readStep(forward ? 1 : -1);
      return;
    }
    // Space: play or pause the reading aloud while its bar is open (the speed slider focused too), else turn the page
    if (e.key === " " && !e.shiftKey && READ.open) {
      e.preventDefault();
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
      " ": e.shiftKey ? prev : next,
      Home: () => goTo(R.chapter, { page: 0 }),
      End: () => goTo(R.chapter, { end: true }),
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
    const action = keys[e.key];
    if (!action) return;
    e.preventDefault();
    action();
  });

  // One page per wheel gesture.
  let wheelLock = 0;
  $("stage").addEventListener(
    "wheel",
    (e) => {
      if (e.target.closest(".offcanvas")) return;
      e.preventDefault();
      const now = Date.now();
      const delta = Math.abs(e.deltaY) > Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
      if (now < wheelLock || Math.abs(delta) < 4) return;
      wheelLock = now + 280;
      if (delta > 0) next();
      else prev();
    },
    { passive: false },
  );

  // Swipes on touch screens.
  let touch = null;
  $("stage").addEventListener("pointerdown", (e) => {
    if (e.pointerType === "touch") touch = { x: e.clientX, y: e.clientY, t: Date.now() };
  });
  $("stage").addEventListener("pointerup", (e) => {
    if (!touch || e.pointerType !== "touch") return;
    const dx = e.clientX - touch.x,
      dy = e.clientY - touch.y;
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
  // files from outside the page only: a cover dragged in the library carries its picture as a file (Chrome), which
  // would be imported again
  const outsideFiles = (e) =>
    e.dataTransfer.types.includes("Files") && !R.dragging && !e.dataTransfer.types.includes(DRAG_TYPE);
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => e.preventDefault());

  // A book or a folder dragged onto a folder goes in it (onto "Library", out of its folders); a picture dragged onto a
  // picture makes an album.
  const targetOf = (e) => e.target.closest?.(".mc-folder-target, .mc-merge-target");
  const clearTargets = (except) => {
    for (const t of document.querySelectorAll(".mc-drop-over")) if (t !== except) t.classList.remove("mc-drop-over");
  };
  // Files from outside go into the folder they're dropped on (a folder of the path too), else into the folder shown.
  const folderOf = (e) => e.target.closest?.(".mc-folder-target");
  document.addEventListener("dragover", (e) => {
    if (outsideFiles(e)) {
      const target = folderOf(e);
      clearTargets(target);
      target?.classList.add("mc-drop-over");
      drop.classList.toggle(over[0], !target && drop.contains(e.target));
      drop.classList.toggle(over[1], !target && drop.contains(e.target));
      return;
    }
    const target = accepts(targetOf(e), R.dragging) ? targetOf(e) : null;
    clearTargets(target);
    if (!target) return;
    e.dataTransfer.dropEffect = "move";
    target.classList.add("mc-drop-over");
  });
  document.addEventListener("dragleave", (e) => {
    if (!e.relatedTarget) {
      clearTargets(null);
      drop.classList.remove(...over);
    }
  });
  document.addEventListener("dragend", () => clearTargets(null));
  document.addEventListener("drop", (e) => {
    clearTargets(null);
    drop.classList.remove(...over);
    if (outsideFiles(e)) {
      const target = folderOf(e);
      if (target) addDropped(e.dataTransfer, target.dataset.folder || null);
      else if (drop.contains(e.target)) addDropped(e.dataTransfer, R.folder);
      return;
    }
    const target = targetOf(e),
      drag = R.dragging;
    R.dragging = null;
    if (!accepts(target, drag)) return;
    if (target.dataset.folder !== undefined) moveItems([drag.key], target.dataset.folder || null);
    else addToAlbum(drag.key, target.dataset.merge);
  });

  // another order: from its natural direction (the last read first, A to Z)
  $("lib-sort").addEventListener("change", (e) => {
    Object.assign(R.settings, { library_sort: e.target.value, library_reversed: false });
    saveSettings();
    showLibrary();
  });
  $("lib-order").addEventListener("click", () => {
    R.settings.library_reversed = !R.settings.library_reversed;
    saveSettings();
    showLibrary();
  });

  $("new-folder").addEventListener("click", newFolder);
  $("folder-rename").addEventListener("click", renameFolder);
  $("folder-delete").addEventListener("click", deleteFolder);

  // Ctrl+V (⌘V): the images (or files) of the clipboard are imported, no need to save them first.
  document.addEventListener("paste", (e) => {
    if ($("library").hidden || isEditing(e.target) || MiningCatUI.isModalOpen()) return;
    const files = [...(e.clipboardData?.files || [])].map(pastedFile);
    if (!files.length) return;
    e.preventDefault();
    const imported = (f) =>
      !f.type.startsWith("image/") || R.imageExtensions.includes(f.name.split(".").pop().toLowerCase());
    const refused = files.filter((f) => !imported(f));
    if (refused.length) {
      showDialog(
        "Some pictures could not be imported",
        `${refused.map((f) => f.type).join(", ")}: not a supported image format ` +
          `(supported: ${R.imageExtensions.join(", ")}).`,
      );
    }
    addBooks(files.filter(imported));
  });
}

// ---------------------------------------------------------------- routing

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
  R.settings = await api("/reader/api/settings");
  applyTheme();
  syncSettingsForm();
  wireLibrary();
  wireReading();
  wireSettings();
  wireReadAloud();
  if (window.MiningCatMining) {
    MiningCatMining.attach($("content"), {
      getLanguage: effectiveLanguage,
      getSource: () => (R.book ? R.book.title : ""),
      getMode: () => R.settings.lookup || "click",
      isVertical: () => R.vertical,
      hasAudio: () => Boolean(R.audio) || readCardVoice(),
      sentenceAudio: (text) => sentenceAudio(text, "find"),
      sentenceClip: (text) =>
        readCardVoice()
          ? readClip(text)
          : sentenceAudio(text, "clip").then((d) => (d ? { data: d.data, name: d.name } : null)),
      // the popup's ▶ reads the sentence aloud (the book's audio or a voice): from there on while the bar is shown
      canPlaySentence: () => Boolean(R.book && readSource()),
      playSentence: (text, node) => readFrom(node, text),
      playSentenceLabel: () => (READ.open ? "Read from here" : "Sentence"),
      onLookup: () => {
        if (READ.playing && !READ.once && R.settings.read_pause !== false) readPause();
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

// exposed for debugging and tests
window.MiningCatReader = { state: R, read: READ, goTo, next, prev, pageOfOffset, offsetForPage, readSentences };
