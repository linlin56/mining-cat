// The local ports: whether a MiningCat answers on one, whether one is free.

const http = require("node:http");
const net = require("node:net");

const HOST = "127.0.0.1";
const ANSWER_TIMEOUT_MS = 2000;

// Whether a server answers on `port` (any HTTP answer: MiningCat's home page).
function answers(port) {
  return new Promise((resolve) => {
    const request = http.get(`http://${HOST}:${port}/`, (response) => {
      response.resume();
      resolve(true);
    });
    request.on("error", () => resolve(false));
    request.setTimeout(ANSWER_TIMEOUT_MS, () => request.destroy()); // destroy: an error, so false
  });
}

// Listens on `port` (0: any free one) and closes at once. Resolves with the port, or null when it's taken.
function listenOnce(port) {
  return new Promise((resolve) => {
    const probe = net.createServer();
    probe.once("error", () => resolve(null));
    probe.listen(port, HOST, () => {
      const bound = probe.address().port;
      probe.close(() => resolve(bound));
    });
  });
}

const portFree = async (port) => (await listenOnce(port)) !== null;

module.exports = { HOST, answers, listenOnce, portFree };
