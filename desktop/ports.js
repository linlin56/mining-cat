// This module checks whether a MiningCat answers on a local port, and whether a port is free.

const http = require("node:http");
const net = require("node:net");

const HOST = "127.0.0.1";
const ANSWER_TIMEOUT_MS = 2000;

// This tells whether a server answers on `port`, where any HTTP answer counts as MiningCat's home page.
function answers(port) {
  return new Promise((resolve) => {
    const request = http.get(`http://${HOST}:${port}/`, (response) => {
      response.resume();
      resolve(true);
    });
    request.on("error", () => resolve(false));
    // Destroying the request raises an error, so a timeout resolves with false.
    request.setTimeout(ANSWER_TIMEOUT_MS, () => request.destroy());
  });
}

// This listens on `port`, or on any free port for 0, and closes at once.
// It resolves with the port, or with null when the port is taken.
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
