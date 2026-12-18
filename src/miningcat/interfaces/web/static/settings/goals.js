// Settings › Goals tells how many words to know, and by when (the home page shows the way to the nearest goal).
"use strict";

(() => {
  const { $, study, api, el, showError, confirmBox } = MiningCatPage;

  const goalDate = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(UI_LOCALE, { dateStyle: "long" });

  function goalOutcome(goal) {
    if (goal.status === "reached") {
      const early = Math.round((Date.parse(goal.by) - Date.parse(goal.reached_on)) / 86_400_000);
      return [
        "trophy",
        "text-success",
        `Reached on ${goalDate(goal.reached_on)}${early > 0 ? `, ${early} day${early > 1 ? "s" : ""} early` : ""}`,
      ];
    }
    if (goal.status === "missed")
      return [
        "x-circle",
        "text-body-secondary",
        `Missed: ${goal.missed_known.toLocaleString(UI_LOCALE)} words known that day`,
      ];
    return ["flag", "text-primary-emphasis", "In progress"];
  }

  function renderGoals(goals) {
    const list = $("goal-list");
    if (!goals.length) {
      list.replaceChildren(
        el("li", { class: "list-group-item small text-body-secondary", text: `No goal for ${study.name} yet.` }),
      );
      return;
    }
    // Goals in progress come first, then the past ones, latest first.
    const ordered = [
      ...goals.filter((goal) => goal.status === "active"),
      ...goals.filter((goal) => goal.status !== "active").reverse(),
    ];
    list.replaceChildren(
      ...ordered.map((goal) => {
        const [icon, color, outcome] = goalOutcome(goal);
        const remove = el(
          "button",
          {
            type: "button",
            class: "btn btn-sm btn-outline-secondary",
            title: "Delete the goal",
            "aria-label": "Delete the goal",
          },
          el("i", { class: "bi bi-trash", "aria-hidden": "true" }),
        );
        remove.addEventListener("click", async () => {
          if (
            !(await confirmBox(
              "Delete the goal",
              `Delete the goal of ${goal.words.toLocaleString(UI_LOCALE)} words by ${goalDate(goal.by)}?`,
              "Delete",
            ))
          )
            return;
          try {
            renderGoals((await api(`/api/goals/${goal.id}/delete`, { language: study.id })).goals);
          } catch (err) {
            showError(err);
          }
        });
        const iconNode = el("i", { class: `bi bi-${icon} ${color} fs-5`, "aria-hidden": "true" });
        const text = el(
          "div",
          { class: "flex-grow-1" },
          el("strong", {
            class: "d-block",
            text: `${goal.words.toLocaleString(UI_LOCALE)} words by ${goalDate(goal.by)}`,
          }),
          el("span", { class: "small text-body-secondary", text: outcome }),
        );
        return el("li", { class: "list-group-item d-flex align-items-center gap-3" }, iconNode, text, remove);
      }),
    );
  }

  function init() {
    // Tomorrow is in local time, since the server compares with the local day.
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    $("goal-by").min = [tomorrow.getFullYear(), tomorrow.getMonth() + 1, tomorrow.getDate()]
      .map((value) => String(value).padStart(2, "0"))
      .join("-");
    $("goal-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        const { goals } = await api("/api/goals", {
          language: study.id,
          words: $("goal-words").value,
          by: $("goal-by").value,
        });
        renderGoals(goals);
        $("goal-form").reset();
      } catch (err) {
        showError(err);
      }
    });
  }

  const show = async () => renderGoals((await api(`/api/goals?language=${study.id}`)).goals);

  MiningCatSettings.tab("goals", { init, show });
})();
