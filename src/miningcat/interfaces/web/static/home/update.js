// This shows the banner of a newer MiningCat on the home page, and how its update goes (blueprints/updates.py).
"use strict";

window.MiningCatUpdate = (() => {
  const { $, api, showError } = MiningCatHome;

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
    button.querySelector("span:last-child").textContent = updating ? "Updating…" : "Update";
  }

  function showUpdate(update) {
    // The portable release tells its version (and its CHANGELOG's entries), while a clone tells its new commits.
    $("update-title").textContent = update.release
      ? `MiningCat ${update.target} is available`
      : "A new version of MiningCat is available";
    $("update-message").textContent = update.release
      ? `You have ${update.current}. What's new:`
      : update.commits === 1
        ? "1 change since your version."
        : `${update.commits} changes since your version.`;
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
    $("update-title").textContent = "Updating MiningCat…";
    $("update-message").textContent =
      "MiningCat then starts again (installing new packages can take a few minutes: see the terminal).";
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
      if (update.status === "failed") showError({ title: "Update failed", message: update.error });
      loadUpdate(); // The update failed, or it is over and another tab told the user.
      return;
    }
    showUpdateMessage(
      "MiningCat doesn't answer",
      "The update takes too long, or MiningCat didn't start again (installing its packages failed?): see its terminal.",
    );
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
      showError({ title: "Update failed", message: update.error });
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
