// This shows the banner of a newer MiningCat on the home page, and how its update goes (blueprints/updates.py).
"use strict";

window.MiningCatUpdate = (() => {
  const { $, translate, api, showError } = MiningCatHome;

  const UPDATE_POLL_MS = 2000;
  const UPDATE_WAIT_MS = 15 * 60 * 1000; // Pip can take minutes, but past this, something went wrong.

  function showUpdateMessage(title, message) {
    $("update").hidden = false;
    $("update-title").textContent = title;
    $("update-message").textContent = message;
    $("update-details").hidden = true;
    $("update-button").hidden = true;
  }

  function setUpdating(updating) {
    const button = $("update-button");
    button.disabled = updating;
    button.querySelector(".spinner-border").hidden = !updating;
    button.querySelector(".bi").hidden = updating;
    button.querySelector("span:last-child").textContent = updating
      ? translate("home_goal.updating")
      : translate("home_update.update");
  }

  function showUpdate(update) {
    // The portable release tells its version (and its CHANGELOG's entries), while a clone tells its new commits.
    $("update-title").textContent = update.release
      ? translate("home_update.release_available", { version: update.target })
      : translate("home_update.new_version_available");
    $("update-message").textContent = update.release
      ? translate("home_update.you_have_version", { version: update.current })
      : update.commits === 1
        ? translate("home_update.one_change")
        : translate("home_update.changes_since", { count: update.commits });
    $("update-changes").replaceChildren(
      ...update.changes.map((subject) => Object.assign(document.createElement("li"), { textContent: subject })),
    );
    if (!update.release && update.changes.length < update.commits) {
      $("update-changes").append(
        Object.assign(document.createElement("li"), { textContent: "…", className: "list-unstyled" }),
      );
    }
    $("update-details").hidden = false;
    $("update-button").hidden = false;
    setUpdating(false);
    $("update").hidden = false;
  }

  // This polls the update until it is over: the server stops, then a new one answers and the page reloads with its code.
  // The `server` argument is the id of the server being updated.
  async function followUpdate(server) {
    $("update").hidden = false;
    $("update-title").textContent = translate("home_update.updating");
    $("update-message").textContent = translate("home_update.restarts");
    setUpdating(true);
    const until = Date.now() + UPDATE_WAIT_MS;
    while (Date.now() < until) {
      await new Promise((resolve) => setTimeout(resolve, UPDATE_POLL_MS));
      let update;
      try {
        update = await api("/api/update");
      } catch {
        continue; // The server stopped and is starting again.
      }
      if (update.server !== server) {
        location.reload();
        return;
      }
      if (update.status === "updating" || update.status === "restarting") continue;
      if (update.status === "failed") showError({ title: translate("home_update.failed"), message: update.error });
      loadUpdate(); // The update failed, or it is over and another tab told the user.
      return;
    }
    showUpdateMessage(translate("home_update.no_answer"), translate("home_update.update_takes_too_long"));
  }

  async function loadUpdate() {
    let update;
    try {
      update = await api("/api/update");
    } catch {
      return; // Without an answer, no banner is shown.
    }
    if (update.status === "updating" || update.status === "restarting") followUpdate(update.server);
    else if (update.status === "failed") {
      showError({ title: translate("home_update.failed"), message: update.error });
      loadUpdate();
    } else if (update.available) showUpdate(update);
    else $("update").hidden = true;
  }

  async function runUpdate() {
    try {
      const answer = await api("/api/update", {});
      followUpdate(answer.server);
    } catch (err) {
      showError(err);
    }
  }

  function init() {
    $("update-button").addEventListener("click", runUpdate);
    loadUpdate();
  }

  return { init };
})();
