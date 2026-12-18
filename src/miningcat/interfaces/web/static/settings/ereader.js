// Settings › E-reader holds the words sent by the KOReader plugin, and what to enter in it.
"use strict";

(() => {
  const { $, api, el, icon, showError, confirmBox } = MiningCatPage;
  const { EMPTY } = MiningCatSettings;

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      MiningCatUI.toast("Copied", "success");
    } catch (err) {
      showError(err);
    }
  }

  const copyButton = (text) =>
    el(
      "button",
      { type: "button", class: "btn btn-sm btn-outline-secondary", onclick: () => copyText(text) },
      icon("copy"),
      " Copy",
    );

  function renderEreader(ereader) {
    $("ereader-enabled").checked = ereader.enabled;
    $("ereader-port").value = ereader.port;
    $("ereader-firewall").hidden = !ereader.listening;
    const state = $("ereader-state");
    state.className = `small m-0 ${ereader.error ? "text-danger" : ereader.listening ? "text-success" : "text-body-secondary"}`;
    state.textContent = ereader.error
      ? ereader.error
      : ereader.listening
        ? `On: the e-reader can send words to port ${ereader.port}.`
        : "Off: the e-reader can't reach MiningCat.";
    $("ereader-addresses").replaceChildren(
      ...(ereader.addresses.length
        ? ereader.addresses.map((address) =>
            el(
              "div",
              { class: "d-flex flex-wrap align-items-center gap-2" },
              el("code", { class: "fs-5 user-select-all", text: address }),
              copyButton(address),
            ),
          )
        : [el("p", { class: EMPTY, text: "This computer isn't on a local network." })]),
    );
    $("ereader-token").textContent = ereader.token;
    $("ereader-token-copy").onclick = () => copyText(ereader.token);
  }

  async function loadEreader() {
    try {
      renderEreader(await api("/api/ereader/config"));
    } catch (err) {
      showError(err);
    }
  }

  async function saveEreader(values) {
    try {
      renderEreader(await api("/api/ereader/config", values));
    } catch (err) {
      showError(err);
      loadEreader();
    }
  }

  async function renewEreaderToken() {
    if (
      !(await confirmBox(
        "New token",
        "The e-reader can't send words with the old token anymore: you'll enter the new one in KOReader.",
        "New token",
      ))
    )
      return;
    try {
      renderEreader(await api("/api/ereader/token", {}));
    } catch (err) {
      showError(err);
    }
  }

  function init() {
    $("ereader-enabled").addEventListener("change", () => saveEreader({ enabled: $("ereader-enabled").checked }));
    $("ereader-port-save").addEventListener("click", () => saveEreader({ port: $("ereader-port").value }));
    $("ereader-token-new").addEventListener("click", renewEreaderToken);
  }

  MiningCatSettings.tab("ereader", { init, show: loadEreader });
})();
