// This is the progress panel of a tool (templates/tools/job.html). The server runs one job at a time, followed with Server-Sent Events.
"use strict";

window.MiningCatJob = (() => {
  const { translate, $, el, showError } = MiningCatPage;
  const { toolState, clearOutput, openFolder, reloadOptions, setRunning } = MiningCatTool;

  const LOG_MAX_CHARS = 400_000;
  // Each kind of job has its screen, and goes on when its screen is left.
  const SCREENS = {
    audiobook: { name: translate("tools_job.audiobooks"), href: "/audiobooks/" },
    video: { name: translate("tools_job.subtitles"), href: "/subtitles/" },
    game: { name: translate("tools_job.games"), href: "/games/" },
  };

  let page = {};
  let replayUntil = 0; // Events up to this id are a replay after a page load, so they open no dialogs.
  let own = true; // This says the job is the page's, and not another screen's.

  function appendLog(text) {
    const log = $("log");
    const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 24;
    log.textContent += text;
    if (log.textContent.length > LOG_MAX_CHARS) log.textContent = log.textContent.slice(-LOG_MAX_CHARS * 0.8);
    if (atBottom) log.scrollTop = log.scrollHeight;
    $("job-details").hidden = false;
  }

  function clearLog() {
    $("log").textContent = "";
    $("job-details").hidden = true;
    $("job-details").open = false;
  }

  function setStatus(text, pct) {
    $("status").textContent = text ? MiningCatI18n.message(text) : translate("tools_job.nothing_running");
    $("job-bar").hidden = !text;
    $("progress-bar").style.width = `${Math.max(0, Math.min(100, pct))}%`;
    if (text.startsWith("Error")) $("job-details").open = true; // The log says what went wrong.
  }

  // The mascot works during the long jobs, but not during a game, which has its own page.
  function showDigging() {
    $("job-digging").hidden = !toolState.running || !["audiobook", "video", "install"].includes(toolState.jobKind);
  }

  function setTitle(kind) {
    const screen = own ? null : SCREENS[kind];
    $("job-title").replaceChildren(
      ...(screen
        ? [translate("tools_job.working_in") + " ", el("a", { href: screen.href, text: screen.name })]
        : [translate("tools_job.progress")]),
    );
  }

  function started(event) {
    const fromSettings = event.page === "settings";
    own = event.kind === page.kind || (event.kind === "install" && !fromSettings);
    clearLog();
    $("job-results").hidden = true;
    setTitle(event.kind);
    setRunning(true, event.kind);
    showDigging();
  }

  function done(event, replay) {
    if (event.kind === "install") {
      if (!replay) reloadOptions();
    } else if (own) {
      $("job-results").hidden = !$("job-results").children.length;
      page.done?.(event, replay);
    } else if (!replay) {
      MiningCatUI.toast(
        `${SCREENS[event.kind]?.name || translate("tools_job.the_job")}: ${translate("tools_job.done")}`,
        "success",
      );
    }
  }

  function finished(event) {
    setRunning(false);
    showDigging();
    if (!own) {
      own = true;
      setTitle();
      setStatus("", 0);
    }
    page.finished?.(event);
  }

  function handleEvent(id, event) {
    const replay = id <= replayUntil;
    if (event.type === "start") started(event);
    else if (event.type === "log" && own) appendLog(event.text);
    else if (event.type === "status") setStatus(event.text, event.pct);
    else if (event.type === "done") done(event, replay);
    else if (event.type === "cleared") $("job-results").hidden = true;
    else if (event.type === "finish") finished(event);
  }

  function follow(shown, job) {
    page = shown;
    replayUntil = job.last_event_id || 0;
    for (const button of document.querySelectorAll('[data-action="clear-output"]'))
      button.addEventListener("click", clearOutput);
    for (const button of document.querySelectorAll('[data-action="open-output"]'))
      button.addEventListener("click", () => openFolder("final"));
    setRunning(job.running, job.kind);
    showDigging();
    setStatus(job.running ? job.status || "" : "", job.pct || 0);
    const source = new EventSource("/api/events?last=0");
    source.onopen = () => {
      $("connection").textContent = "";
    };
    source.onerror = () => {
      $("connection").textContent = translate("tools_job.connection_lost");
    };
    source.onmessage = (message) => {
      let event;
      try {
        event = JSON.parse(message.data);
      } catch {
        return;
      }
      try {
        handleEvent(Number(message.lastEventId) || 0, event);
      } catch (err) {
        showError(err);
      }
    };
    window.addEventListener("pagehide", () => source.close());
  }

  // This says whether the job running is the page's.
  const isRunning = () => toolState.running && toolState.jobKind === page.kind;

  return { appendLog, clearLog, follow, isRunning, setStatus };
})();
