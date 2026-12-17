// The app shows its own pages while MiningCat starts or after it stopped, as data: URLs with no file to serve.

const fs = require("node:fs");

// The logo's data: URL and the loading page are built once after setLogo, and then shown many times.
let image = "";
let loadingPage = null;

function setLogo(logo) {
  image = fs.existsSync(logo) ? `data:image/png;base64,${fs.readFileSync(logo).toString("base64")}` : "";
  loadingPage = null;
}

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (character) => `&#${character.charCodeAt(0)};`);
}

function page(body) {
  const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>MiningCat</title>
<style>
  :root { color-scheme: light dark; }
  body { margin: 0; height: 100vh; display: flex; flex-direction: column; align-items: center; justify-content: center;
         font: 15px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; text-align: center; }
  img { width: 140px; height: 140px; }
  h1 { font-size: 20px; margin: 16px 0 8px; }
  p { margin: 4px 24px; opacity: 0.75; }
  pre { max-width: 90vw; max-height: 40vh; overflow: auto; text-align: left; font-size: 12px; padding: 12px;
        border-radius: 6px; background: rgba(127, 127, 127, 0.15); white-space: pre-wrap; }
</style>
</head>
<body>
${image ? `<img src="${image}" alt="">` : ""}
${body}
</body>
</html>`;
  return `data:text/html;charset=utf-8,${encodeURIComponent(html)}`;
}

function loading() {
  loadingPage ??= page(`<h1>MiningCat is starting…</h1><p id="status"></p>`);
  return loadingPage;
}

function stopped(reason, log) {
  return page(
    `<h1>MiningCat stopped</h1><p>${escapeHtml(reason)}</p><pre>${escapeHtml(log)}</pre>
<p>Quit the app and open it again. If it keeps stopping, send this text in an issue or on Discord.</p>`,
  );
}

module.exports = { setLogo, loading, stopped };
