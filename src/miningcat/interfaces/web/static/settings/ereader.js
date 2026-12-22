// Settings › E-reader holds the words sent by the KOReader plugin, and what to enter in it.
"use strict";

(() => {
  const { translate, $, api, el, showError, confirmBox } = MiningCatPage;
  const { EMPTY, plain } = MiningCatSettings;

  let token = "";
  let tokenShown = false; // The token is hidden at first, as it lets a device send words here.

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      MiningCatUI.toast(translate("settings_ereader.copied"), "success");
    } catch (err) {
      showError(err);
    }
  }

  function renderEreader(ereader) {
    $("ereader-enabled").checked = ereader.enabled;
    $("ereader-port").value = ereader.port;
    $("ereader-firewall").hidden = !ereader.listening;
    const state = $("ereader-state");
    state.className = `small mt-3 mb-0 ${ereader.error ? "text-danger" : ereader.listening ? "text-success" : "text-body-secondary"}`;
    state.textContent = ereader.error
      ? MiningCatI18n.message(ereader.error)
      : ereader.listening
        ? translate("settings_ereader.state_on", { port: ereader.port })
        : translate("settings_ereader.state_off");
    $("ereader-addresses").replaceChildren(
      ...(ereader.addresses.length
        ? ereader.addresses.map((address) =>
            el(
              "div",
              { class: "mc-copy" },
              el("code", { text: address }),
              plain("copy", translate("settings_ereader.copy_address", { address }), () => copyText(address)),
            ),
          )
        : [el("p", { class: EMPTY, text: translate("settings_ereader.no_local_network") })]),
    );
    token = ereader.token;
    showToken(tokenShown);
  }

  function showToken(shown) {
    tokenShown = shown;
    $("ereader-token").textContent = shown ? token : "•".repeat(token.length);
    const button = $("ereader-token-show");
    button.title = shown ? translate("settings_ereader.hide_token") : translate("settings_ereader.show_token");
    button.setAttribute("aria-label", button.title);
    button.setAttribute("aria-pressed", String(shown));
    button.querySelector("i").className = `bi bi-eye${shown ? "-slash" : ""}`;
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
        translate("settings_ereader.new_token"),
        translate("settings_ereader.new_token_message"),
        translate("settings_ereader.new_token"),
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
    $("ereader-token-show").addEventListener("click", () => showToken(!tokenShown));
    $("ereader-token-copy").addEventListener("click", () => copyText(token));
    $("ereader-port").addEventListener("change", () => saveEreader({ port: $("ereader-port").value }));
    $("ereader-token-new").addEventListener("click", renewEreaderToken);
  }

  MiningCatSettings.tab("ereader", { init, show: loadEreader });
})();
